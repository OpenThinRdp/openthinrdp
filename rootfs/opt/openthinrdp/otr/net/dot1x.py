"""802.1X on the cable (DOT1X=peap|tls): the switch opens the port only to a device that authenticates. wpa_supplicant
with its wired driver on each wired adapter; networkd asks the address again once the port is open. Runs as root (status
also as the kiosk, for the diagnostics).

    dot1x run IF         openthinrdp-dot1x@IF.service: the supplicant, what it says into the state and the event log,
                         the cable watched (plugged in again = authenticated again), see dot1x_port.py
    dot1x apply          the supplicants started again when their settings or secrets changed, stopped with DOT1X=off
    dot1x status         one line for the report and the diagnostics
    dot1x password       the PEAP password on stdin, one line (the manager, over SSH)
    dot1x client         the certificate of the device and its key on stdin (the manager, over SSH), see client()
    dot1x wait|stop IF   pre-up and post-down of the old network (/etc/network/interfaces, until the switch)
"""

import base64
import binascii
import contextlib
import re
import sys
import tempfile
import time
from pathlib import Path

from .. import conf, events, files, paths, shell
from ..secret import EAP_PASSWORD
from ..shell import run
from . import Refused, carrier, eap, keep, receive, wifi, wired
from .dot1x_port import PRIVATE, PUB, make_rooms, signature, state, supervise, unit, wanted


def _new_certificate() -> Path:
    """Where client() writes it first: it takes its place once the key that goes with it is kept."""
    return eap.CERT.with_name(f"{eap.CERT.name}.new")


def _belongs(certificates: Path, key: str) -> bool:
    public = run("openssl", "x509", "-in", str(certificates), "-noout", "-pubkey").stdout
    return bool(public) and public == run("openssl", "pkey", "-pubout", stdin=key).stdout


def _finish_client() -> None:
    """A cut between the new key and its certificate: finished when the certificate is there, else said."""
    new, said = _new_certificate(), ""
    key = eap.CLIENT_KEY.read()
    if key is not None and (eap.CERT.is_file() or new.is_file()) and not _belongs(eap.CERT, key):
        if _belongs(new, key):
            files.replace(new, eap.CERT)
            events.event("802.1X: the certificate received before the last stop is in place")
        else:
            said = "802.1X: the client certificate and its key do not belong together: send them again"
    events.once(paths.STATE / "dot1x-client", said)


def apply_all(settings: conf.Layers) -> None:
    make_rooms()
    _finish_client()
    if settings.get("DOT1X") == "off":
        if any(PUB.glob("*")):  # nothing to ask of systemd at every start of a device without it
            shell.checked(run("systemctl", "stop", "--no-block", "openthinrdp-dot1x@*.service"))
        for file in [*PUB.glob("*"), *PRIVATE.glob("*.hold")]:
            file.unlink()
        return
    now = signature(wanted(settings))
    for nic in wired():
        running = shell.active(unit(nic)) or state(nic).startswith("incomplete")
        if files.read(PRIVATE / f"{nic}.sig") != now or not running:
            (PRIVATE / f"{nic}.hold").unlink(missing_ok=True)
            shell.checked(run("systemctl", "restart", "--no-block", unit(nic)))


def status(settings: conf.Layers) -> str:
    if settings.get("DOT1X") == "off":
        return "off"
    states = "; ".join(f"{f.name}: {state(f.name)}" for f in sorted(PUB.glob("*")) if not f.name.startswith("."))
    states = states or f"{settings.get('DOT1X')}, not started (no wired adapter configured yet)"
    warning = eap.warning(settings)
    return f"{states} - {warning}" if warning else states


def wait(nic: str, seconds: int = 40) -> None:
    """The old network sets the address only once the port is open: authenticated, refused or nobody to ask."""
    make_rooms()
    if not shell.active(unit(nic)):
        (PUB / nic).unlink(missing_ok=True)
        shell.checked(run("systemctl", "start", "--no-block", unit(nic)))
    run("ip", "link", "set", nic, "up")
    for attempt in range(seconds * 2):
        if attempt >= 10 and not carrier(nic):
            return
        if state(nic).startswith(("authenticated", "failed", "no authenticator", "incomplete")):
            return
        time.sleep(0.5)


def _changed() -> None:
    """A new password or certificate: the Wi-Fi configuration and the supplicants with it."""
    for hold in PRIVATE.glob("*.hold"):
        hold.unlink()
    settings = conf.Layers()
    if settings.get("WIFI_SECURITY") in ("peap", "tls"):
        if not wifi.update({}):
            events.event("802.1X: the Wi-Fi configuration could not be written")
    apply_all(settings)


def password(sent: str) -> str:
    make_rooms()
    line = sent.split("\n")[0]
    if not 1 <= len(line) <= 256:
        raise Refused("one line of 1 to 256 characters is needed")
    keep(EAP_PASSWORD, line + "\n")
    events.event("802.1X: password received from the manager")
    _changed()
    return "password"


def _openssl(secret: str, *arguments: str) -> str:
    """openssl with its password on stdin, never on the command line (ps shows it to every account)."""
    done = run("openssl", *arguments, stdin=secret + "\n")
    return done.stdout if done.returncode == 0 else ""


def _pem(text: str, kind: str) -> str:
    # a block does not go past the dashes of another: many beginnings without end cost no more than one
    whole = rf"-----BEGIN {kind}-----\n(?:(?!-----).)*\n-----END {kind}-----"
    return "".join(m[0] + "\n" for m in re.finditer(whole, text, re.DOTALL))


def _unpack(room: Path, sent: str) -> tuple[str, str]:
    """The certificates (the device's own first) and the key, as PEM, the key perhaps still encrypted."""
    given = conf.parse(sent)
    secret = given.get("PASSWORD", "")
    if "PKCS12" not in given:
        return _pem(sent, "CERTIFICATE"), _pem(sent, "[A-Z ]*PRIVATE KEY")
    try:
        (room / "p12").write_bytes(base64.b64decode(given["PKCS12"], validate=True))
    except binascii.Error:
        raise Refused("the PKCS#12 file is not valid base64") from None

    def part(*arguments: str) -> str:
        command = ("pkcs12", "-in", str(room / "p12"), "-passin", "stdin", *arguments)
        return _openssl(secret, *command) or _openssl(secret, command[0], "-legacy", *command[1:])

    if not (own := part("-nokeys", "-clcerts")):
        raise Refused("the PKCS#12 file cannot be opened (wrong password?)")
    if not (key := part("-nocerts", "-nodes")):
        raise Refused("the PKCS#12 file has no private key")
    return _pem(own, "CERTIFICATE") + _pem(part("-nokeys", "-cacerts"), "CERTIFICATE"), key


def _checked(room: Path, sent: str) -> tuple[str, str, str, str]:
    """The certificates, the key decrypted (its password is not kept anywhere), the subject and the end of validity."""
    certificates, key = _unpack(room, sent)
    (room / "certs").write_text(certificates)
    crt, crt_args = str(room / "certs"), ("x509", "-in", str(room / "certs"), "-noout")
    if run("openssl", *crt_args).returncode:
        raise Refused("no certificate")
    if not key:
        raise Refused("no private key")
    (room / "key").write_text(key)
    plain = _openssl(conf.parse(sent).get("PASSWORD", ""), "pkey", "-in", str(room / "key"), "-passin", "stdin")
    if not plain:
        raise Refused("the private key cannot be read (a wrong or missing password?)")
    public = run("openssl", "x509", "-in", crt, "-noout", "-pubkey").stdout
    if public != run("openssl", "pkey", "-pubout", stdin=plain).stdout:
        raise Refused("the private key does not belong to the certificate")
    until = run("openssl", *crt_args, "-enddate").stdout.strip().removeprefix("notAfter=")
    if run("openssl", *crt_args, "-checkend", "0").returncode:
        raise Refused(f"the certificate expired on {until}")
    subject = run("openssl", *crt_args, "-subject", "-nameopt", "RFC2253").stdout.strip().removeprefix("subject=")
    return certificates, plain, subject, until


def client(sent: str) -> str:
    """Stdin: PASSWORD=<of the key or of the PKCS#12> (optional), then PKCS12=<the .pfx file in base64, one line>, or
    PEM blocks: the certificate of the device first (then its chain) and the private key."""
    make_rooms()
    with tempfile.TemporaryDirectory(dir=PRIVATE) as room:  # the decrypted key: in memory, gone at every way out
        certificates, key, subject, until = _checked(Path(room), sent)
    eap.DIR.mkdir(parents=True, exist_ok=True)
    new = _new_certificate()
    files.write(new, certificates)
    keep(eap.CLIENT_KEY, key)  # before its certificate takes the place of the old one (_finish_client)
    with contextlib.suppress(FileNotFoundError):  # a start in between has put it there
        files.replace(new, eap.CERT)
    events.event(f"802.1X: client certificate received from the manager ({subject}, valid until {until})")
    _changed()
    return f"client {subject}, valid until {until}"


def main(arguments: list[str]) -> int:
    match arguments:
        case ["run", nic]:
            supervise(nic)
        case ["wait", nic]:
            if (settings := conf.for_a_program()) is None:
                return 1
            if settings.get("DOT1X") != "off":
                wait(nic)
        case ["stop", nic]:
            shell.checked(run("systemctl", "stop", "--no-block", unit(nic)))
            (PUB / nic).unlink(missing_ok=True)
        case ["apply"]:
            apply_all(conf.Layers())
        case ["status"]:
            print(status(conf.Layers()))
        case ["password"]:
            return receive(password, 4096)
        case ["client"]:
            return receive(client, 262144)
        case _:
            print("usage: dot1x.sh run IF | apply | status | password | client | wait IF | stop IF", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
