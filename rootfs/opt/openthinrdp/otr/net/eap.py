"""802.1X (EAP), for the cable (DOT1X=peap|tls, dot1x.py) and the Wi-Fi (WIFI_SECURITY=peap|tls, wifi.py): ONE account
(PEAP) or one certificate (EAP-TLS) for both, as a Windows PC does with its credentials.
- PEAP-MSCHAPv2: EAP_IDENTITY and its password, a secret (eap-password), never in the settings.
- EAP-TLS: the client certificate (public) and its key, a secret whose path stays the same when it is in the TPM (the
  Wi-Fi configuration points to it), both sent by the manager over SSH.
- The server is checked against EAP_CA (system = the system trust store, or a .crt of /etc/openthinrdp/ca) and
  EAP_SERVER_NAME (domain_suffix_match).
"""

import re
from pathlib import Path

from .. import conf, files, paths
from ..secret import EAP_PASSWORD, Secret
from ..shell import run
from .render import hexed

DIR = paths.ETC / "dot1x"
CERT, KEY = DIR / "client.crt", DIR / "client.key"
CLIENT_KEY = Secret("eap-client.key")  # that of the certificate, linked at KEY
SYSTEM_CA = "/etc/ssl/certs/ca-certificates.crt"
# what an identity may hold (also settings.schema and the manager): EXAMPLE\user, user@example.com, host/pc1.example.com
IDENTITY = re.compile(r"[A-Za-z0-9._@\\/$ +-]{1,253}")


def ca_file(settings: conf.Layers) -> str:
    name = settings.get("EAP_CA")
    return SYSTEM_CA if name in ("", "system") else str(paths.ETC / "ca" / name)


def identity(settings: conf.Layers, mode: str) -> str:
    """EAP-TLS without EAP_IDENTITY: the common name of the certificate, as AD CS issues them."""
    if found := settings.get("EAP_IDENTITY"):
        return found
    if mode != "tls" or not CERT.is_file():
        return ""
    subject = run("openssl", "x509", "-in", str(CERT), "-noout", "-subject", "-nameopt", "utf8,sep_multiline").stdout
    name = re.search(r"^\s*CN=(.*)$", subject, re.MULTILINE)
    return name[1] if name else ""


def _password() -> str:
    return (EAP_PASSWORD.read() or "").split("\n")[0]


def missing(settings: conf.Layers, mode: str) -> str:
    """What MODE still lacks, one line; "" = complete. No error of the settings: the password and the certificate come
    later, from the manager."""
    ca = ca_file(settings)
    if not files.read(Path(ca)):
        return f"CA {settings.get('EAP_CA')} not found or not readable in {paths.ETC}/ca"
    if mode == "peap":
        if not settings.get("EAP_IDENTITY"):
            return "no identity (EAP_IDENTITY)"
        if EAP_PASSWORD.unreadable():
            return "password not readable from the TPM"
        return (
            "" if _password() else "no password (set EAP_PASSWORD, or send one with the 802.1X button of the manager)"
        )
    if not (files.read(CERT) and files.read(KEY)):
        return "no client certificate (send one with the 802.1X button of the manager)"
    return "" if identity(settings, mode) else "no identity (EAP_IDENTITY, or a certificate with a common name)"


def warning(settings: conf.Layers) -> str:
    """The server not checked by name: any server with a certificate of EAP_CA would be trusted."""
    if settings.get("EAP_SERVER_NAME"):
        return ""
    return (
        "WARNING: EAP_SERVER_NAME empty, any server with a certificate signed by EAP_CA "
        f"({settings.get('EAP_CA')}) is trusted"
    )


def block(settings: conf.Layers, mode: str) -> list[str]:
    """The EAP lines of a wpa_supplicant network block."""
    who = identity(settings, mode)
    # in hex when it holds what the file could take otherwise (the common name of a certificate may have anything)
    lines = [
        f"eap={'TLS' if mode == 'tls' else 'PEAP'}",
        f'identity="{who}"' if IDENTITY.fullmatch(who) else f"identity={hexed(who)}",
    ]
    if anonymous := settings.get("EAP_ANONYMOUS"):
        lines.append(f'anonymous_identity="{anonymous}"')
    lines.append(f'ca_cert="{ca_file(settings)}"')
    if names := settings.get("EAP_SERVER_NAME"):
        lines.append(f'domain_suffix_match="{names.replace(" ", ";")}"')
    if mode == "tls":
        return lines + [f'client_cert="{CERT}"', f'private_key="{KEY}"']
    return lines + [f"password={hexed(_password())}", 'phase2="auth=MSCHAPV2"']
