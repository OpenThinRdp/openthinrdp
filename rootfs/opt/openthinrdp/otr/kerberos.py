"""The Kerberos configuration of the one FreeRDP that needs its own: a sign-in with a certificate (a PIN or a badge), or
the protected sign-in. The name to connect to is in connect.krb_host: a sign-in with a password asks for it too."""

from pathlib import Path

from . import conf, events, files, paths
from .connect import addresses, name_of
from .settings import values


def _krb_conf(realm: str, netbios: str, kdcs: list[str], anchors: Path) -> str:
    lines = [
        "[libdefaults]",
        f" default_realm = {realm}",
        " dns_lookup_kdc = true",
        " canonicalize = true",
        " forwardable = true",  # the protected sign-in hands the ticket on (RDP_REMOTE_GUARD)
        f" pkinit_anchors = FILE:{anchors}",
    ]
    lines += [f" pkinit_kdc_hostname = {kdc}" for kdc in kdcs]
    if netbios != realm:
        lines += ["[realms]", f" {netbios} = {{", *(f"  kdc = {kdc}" for kdc in kdcs), " }"]
    return "".join(f"{line}\n" for line in lines)


async def _controllers(settings: conf.Layers, domain: str) -> list[str]:
    """MIT Kerberos accepts the certificate of a domain controller by its DNS name; every one registers an address of
    the domain name."""
    return values.words(settings.get("SIGNIN_KDCS")) or sorted(
        {n for ip in await addresses(domain) if (n := await name_of(ip))}
    )


async def card_kerberos(settings: conf.Layers, run: Path) -> bool:
    """The Kerberos configuration of a sign-in with a certificate, in the kiosk's folder RUN. False = not possible, said
    in the events. The reply may name the user's realm in its own way (canonicalize), and the broker sends the user of
    the virtual machine with the NetBIOS name, for which FreeRDP asks a ticket: that realm is the same domain."""
    domain = settings.get("DOMAIN")
    authorities = "".join(files.read(f) or "" for f in sorted((paths.ETC / "ca").glob("*.crt")))
    if "." not in domain:
        return _impossible("no domain (DOMAIN) set")
    if "BEGIN CERTIFICATE" not in authorities:
        return _impossible(
            "no authority certificate on the device (ca\\ of the management folder): the domain controller "
            "cannot be checked"
        )
    if not (kdcs := await _controllers(settings, domain)):
        return _impossible(f"no domain controller found for {domain} (SIGNIN_KDCS)")
    netbios = (settings.get("SIGNIN_NETBIOS") or domain.partition(".")[0]).upper()
    anchors = run / paths.SIGNIN_CA
    files.write(anchors, authorities, 0o600)
    files.write(run / paths.SIGNIN_KRB5, _krb_conf(domain.upper(), netbios, kdcs, anchors), 0o600)
    return True


def forwardable(run: Path) -> dict[str, str]:
    """For a password with the protected sign-in: the Kerberos of the system, its ticket forwardable. Written in the
    kiosk's folder RUN and read before /etc/krb5.conf."""
    first = run / paths.GUARD_KRB5
    files.write(first, "[libdefaults]\n forwardable = true\n", 0o600)
    return {"KRB5_CONFIG": f"{first}:/etc/krb5.conf"}


def _impossible(why: str) -> bool:
    events.event(f"sign-in with a certificate: {why}")
    return False
