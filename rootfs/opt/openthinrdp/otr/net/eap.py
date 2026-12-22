"""802.1X (EAP), for the cable (DOT1X=peap|tls, dot1x.py) and the Wi-Fi (WIFI_SECURITY=peap|tls, wifi.py): ONE account
(PEAP) or one certificate (EAP-TLS) for both, as a Windows PC does with its credentials.
- PEAP-MSCHAPv2: EAP_IDENTITY and its password, a secret (eap-password), never in the settings.
- EAP-TLS: the client certificate (public) and its key, a secret whose path stays the same when it is in the TPM (the
  Wi-Fi configuration points to it), both sent by the manager over SSH.
- The server is checked against EAP_CA (system = the system trust store, or a .crt of /etc/openthinrdp/ca) and
  EAP_SERVER_NAME (domain_suffix_match).
    eap missing peap|tls | warning     (lib/eap.sh)
"""
import re
import sys
from pathlib import Path

from .. import conf, files, paths
from . import run, secret_path
from .render import Get, hexed

DIR = paths.ETC / "dot1x"
CERT, KEY = DIR / "client.crt", DIR / "client.key"
SYSTEM_CA = "/etc/ssl/certs/ca-certificates.crt"
# what an identity may hold (also settings.schema and the manager): EXAMPLE\user, user@example.com, host/pc1.example.com
IDENTITY = re.compile(r"[A-Za-z0-9._@\\/$ +-]{1,253}")


def ca_file(get: Get) -> str:
    name = get("EAP_CA")
    return SYSTEM_CA if name in ("", "system") else str(paths.ETC / "ca" / name)


def identity(get: Get, mode: str) -> str:
    """EAP-TLS without EAP_IDENTITY: the common name of the certificate, as AD CS issues them."""
    if found := get("EAP_IDENTITY"):
        return found
    if mode != "tls" or not CERT.is_file():
        return ""
    subject = run("openssl", "x509", "-in", str(CERT), "-noout", "-subject", "-nameopt", "utf8,sep_multiline").stdout
    name = re.search(r"^\s*CN=(.*)$", subject, re.MULTILINE)
    return name[1] if name else ""


def _password() -> str:
    return (files.read(secret_path("eap-password")) or "").split("\n")[0]


def missing(get: Get, mode: str) -> str:
    """What MODE still lacks, one line; "" = complete. No error of the settings: the password and the certificate come
    later, from the manager."""
    ca = ca_file(get)
    if not files.read(Path(ca)):
        return f"CA {get('EAP_CA')} not found in {paths.ETC}/ca"
    if mode == "peap":
        if not get("EAP_IDENTITY"):
            return "no identity (EAP_IDENTITY)"
        return "" if _password() else "no password (set EAP_PASSWORD, or send one with the 802.1X button of the manager)"
    if not (files.read(CERT) and files.read(KEY)):
        return "no client certificate (send one with the 802.1X button of the manager)"
    return "" if identity(get, mode) else "no identity (EAP_IDENTITY, or a certificate with a common name)"


def warning(get: Get) -> str:
    """The server not checked by name: any server with a certificate of EAP_CA would be trusted."""
    if get("EAP_SERVER_NAME"):
        return ""
    return f"WARNING: EAP_SERVER_NAME empty, any server with a certificate signed by EAP_CA ({get('EAP_CA')}) is trusted"


def block(get: Get, mode: str) -> list[str]:
    """The EAP lines of a wpa_supplicant network block."""
    who = identity(get, mode)
    # in hex when it holds what the file could take otherwise (the common name of a certificate may have anything)
    lines = [f"eap={'TLS' if mode == 'tls' else 'PEAP'}",
             f'identity="{who}"' if IDENTITY.fullmatch(who) else f"identity={hexed(who)}"]
    if anonymous := get("EAP_ANONYMOUS"):
        lines.append(f'anonymous_identity="{anonymous}"')
    lines.append(f'ca_cert="{ca_file(get)}"')
    if names := get("EAP_SERVER_NAME"):
        lines.append(f'domain_suffix_match="{names.replace(" ", ";")}"')
    if mode == "tls":
        return lines + [f'client_cert="{CERT}"', f'private_key="{KEY}"']
    return lines + [f"password={hexed(_password())}", 'phase2="auth=MSCHAPV2"']


def main(arguments: list[str]) -> None:
    get = conf.Layers().get
    match arguments:
        case ["missing", mode]:
            print(missing(get, mode), end="")
        case ["warning"]:
            print(warning(get), end="")


if __name__ == "__main__":
    main(sys.argv[1:])
