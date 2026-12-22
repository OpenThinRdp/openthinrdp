"""802.1X on the cable (DOT1X=peap|tls): the switch opens the port only to a device that authenticates. wpa_supplicant
with its wired driver on each wired adapter; networkd asks the address again once the port is open. Runs as root (status
also as the kiosk, for the diagnostics).
    dot1x run IF         openthinrdp-dot1x@IF.service: the supplicant, what it says into the state and the event log, the
                         cable watched (plugged in again = authenticated again)
    dot1x apply          the supplicants started again when their settings or secrets changed, stopped with DOT1X=off
    dot1x status         one line for the report and the diagnostics
    dot1x password       the PEAP password on stdin, one line (the manager, over SSH)
    dot1x client         the certificate of the device and its key on stdin (the manager, over SSH), see client()
    dot1x wait|stop IF   pre-up and post-down of the old network (/etc/network/interfaces, until the switch)
The state of each adapter: /run/openthinrdp-dot1x/IF, readable by all, no secret in it. A password the server refuses is
not tried again for an hour (or until a new one arrives): switches ask every minute, a domain account would be locked.
"""
import base64
import binascii
import hashlib
import os
import re
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .. import conf, events, files, paths
from . import SYS, carrier, eap, renew, run, store_secret, wired, wifi
from .render import Get, wpa

PUB = Path("/run/openthinrdp-dot1x")
PRIVATE = Path("/run/openthinrdp/dot1x")       # the configuration (with the password), the control socket: root only
NOAUTH = int(os.environ.get("OTR_DOT1X_NOAUTH", "15"))       # no answer to EAPOL in this time: a port without 802.1X
HOLD = int(os.environ.get("OTR_DOT1X_HOLD", "3600"))         # a refused PEAP password: the next try after this
NAMES = {"peap": "PEAP", "tls": "EAP-TLS"}


def _rooms() -> None:
    PUB.mkdir(mode=0o755, exist_ok=True)
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)


def state(nic: str) -> str:
    return (files.read(PUB / nic) or "").strip()


def keep_state(nic: str, text: str) -> None:
    files.write(PUB / nic, text + "\n")


def unit(nic: str) -> str:
    return f"openthinrdp-dot1x@{nic}.service"


def wanted(get: Get) -> tuple[str, str]:
    """("off", "") | ("incomplete", why) | ("run", the configuration of the supplicant)."""
    mode = get("DOT1X")
    if mode == "off":
        return "off", ""
    if not shutil.which("wpa_supplicant"):
        return "incomplete", "wpasupplicant missing"
    if lacks := eap.missing(get, mode):
        return "incomplete", lacks
    block = ["key_mgmt=IEEE8021X", "eapol_flags=0", *eap.block(get, mode)]
    return "run", wpa([block], f"ctrl_interface={PRIVATE}/ctrl", "ap_scan=0")


def signature(what: tuple[str, str]) -> str:
    return hashlib.sha256(files.to_bytes(":".join(what))).hexdigest()


def _quoted(name: str, line: str) -> str:
    found = re.search(rf"{name}='([^']*)'", line)
    return "".join(c for c in found[1] if c.isprintable())[:120] if found else ""


class Port:
    """What the supplicant of one adapter says (wpa_supplicant 2.10/2.11, level info), and what the cable does."""

    def __init__(self, nic: str, mode: str) -> None:
        self.nic, self.mode = nic, mode
        self.authed = self.heard = self.held = False
        self.kind = self.why = self.server = ""
        self.plugged: bool | None = None
        self.since, self.asked = 0.0, 0

    def said(self, line: str) -> None:
        if "CTRL-EVENT-EAP-STARTED" in line:
            self.heard, self.why, self.kind = True, "", ""
        elif "CTRL-EVENT-EAP-PEER-CERT" in line and "depth=0" in line:
            # the name of the server comes from the network: host name characters only
            name = re.sub(r"/.*", "", _quoted("subject", line).rpartition("CN=")[2])
            self.server = re.sub(r"[^A-Za-z0-9.-]", "", name)[:64]
        elif "CTRL-EVENT-EAP-TLS-CERT-ERROR" in line:
            self.kind = "cert"
            self.why = f"certificate of the server not accepted: {_quoted('err', line)} ({_quoted('subject', line)})"
        # refused inside PEAP: an MSCHAPv2 failure (Windows NPS), or a failure result of the tunnel (FreeRADIUS)
        elif not self.kind and re.search(r"MSCHAPV2.*(ailure|E=691)", line):
            self.kind, self.why = "password", "password refused by the server"
        elif not self.kind and re.search(r"EAP-TLV:.*Result.*Failure", line):
            self.kind, self.why = "password", "user or password refused by the server"
        elif "CTRL-EVENT-EAP-SUCCESS" in line:
            self._opened()
        elif "CTRL-EVENT-EAP-FAILURE" in line:
            self._refused()

    def _opened(self) -> None:
        self.heard = True
        if self.authed:
            return
        self.authed = True
        how = f"{NAMES[self.mode]}{f', server {self.server}' if self.server else ''}"
        keep_state(self.nic, f"authenticated ({how})")
        events.event(f"802.1X: authenticated on {self.nic} ({how})")
        renew(self.nic)

    def _refused(self) -> None:
        if self.authed:                    # the switch may move the port to another network (a guest VLAN)
            self.authed = False
            renew(self.nic)
        what = "certificate, account or network policy" if self.mode == "tls" else "user, password or network policy"
        why = self.why or f"refused by the server ({what})"
        # PEAP refused after the server was trusted: the credentials went, the account counts the failure
        if self.mode == "peap" and self.kind != "cert":
            end = int(time.time()) + HOLD
            why += f": next try at {time.strftime('%H:%M', time.localtime(end))}, or as soon as a new password arrives"
            files.write(PRIVATE / f"{self.nic}.hold", f"{end}\nfailed: {why}\n", 0o600)
            self.held = True
        if state(self.nic) != f"failed: {why}":
            events.event(f"802.1X: failed on {self.nic}: {why}")
        keep_state(self.nic, f"failed: {why}")
        self.why = self.kind = ""

    def cable(self, plugged: bool, now: float) -> bool:
        """True: the switch has to be asked to start (the supplicant does not follow the link)."""
        if plugged != self.plugged:
            if plugged:
                self.since, self.asked = now, 0
                if not self.authed and not state(self.nic).startswith("failed"):
                    keep_state(self.nic, "authenticating")
            else:
                self.authed = self.heard = False
                if self.plugged is not None:
                    events.event(f"802.1X: link down on {self.nic}")
                keep_state(self.nic, "no link")
            self.plugged = plugged
        if not plugged or self.heard:
            return False
        waited = now - self.since
        if waited >= NOAUTH and state(self.nic) == "authenticating":
            keep_state(self.nic, "no authenticator: DHCP without 802.1X")
            events.event(f"802.1X: no authenticator on {self.nic} (no answer in {NOAUTH} s: a port without 802.1X), "
                         "the network without it")
        if self.asked < 2 and waited >= (2, 8)[self.asked]:
            self.asked += 1
            return True
        return False


def _follow(port: Port, supplicant: subprocess.Popen[bytes]) -> None:
    """Until it ends: its lines into the journal of the unit (no secret at this level) and the port; the cable watched."""
    assert supplicant.stdout
    output, rest = supplicant.stdout.fileno(), b""
    os.set_blocking(output, False)
    ask = ("wpa_cli", "-p", f"{PRIVATE}/ctrl", "-i", port.nic)
    with selectors.DefaultSelector() as ready:
        ready.register(output, selectors.EVENT_READ)
        while True:
            if ready.select(1.0):
                if not (chunk := os.read(output, 65536)):
                    return
                *lines, rest = (rest + chunk).split(b"\n")
                for line in lines:
                    print(text := line.decode(errors="replace"), flush=True)
                    port.said(text)
                    if port.held:
                        run(*ask, "terminate")
            if not (SYS / port.nic).exists():
                run(*ask, "terminate")             # a USB adapter unplugged: its supplicant too
            elif port.cable(carrier(port.nic), time.monotonic()):
                run(*ask, "reassociate")           # a new EAPOL-Start, without the Logoff that would close an open port


def _held(nic: str) -> None:
    """A refused password: nothing sent before its time (also after a restart of the adapter)."""
    hold = PRIVATE / f"{nic}.hold"
    if lines := (files.read(hold) or "").split("\n"):
        if lines[0].isdigit():
            keep_state(nic, lines[1])
        while lines[0].isdigit() and hold.exists() and time.time() < int(lines[0]):
            time.sleep(5)
    hold.unlink(missing_ok=True)


def supervise(nic: str) -> None:
    _rooms()
    while (SYS / nic).exists():
        get = conf.Layers().get
        kind, text = what = wanted(get)
        if kind == "off":
            break
        files.write(PRIVATE / f"{nic}.sig", signature(what), 0o600)
        if kind == "incomplete":
            if state(nic) != f"incomplete: {text}":
                events.event(f"802.1X: settings incomplete on {nic}: {text} (the network without 802.1X)")
            keep_state(nic, f"incomplete: {text}")
            return
        _held(nic)
        files.write(PRIVATE / f"{nic}.conf", text, 0o600)
        keep_state(nic, "authenticating" if carrier(nic) else "no link")
        port = Port(nic, get("DOT1X"))
        command = ["wpa_supplicant", "-D", "wired", "-i", nic, "-c", str(PRIVATE / f"{nic}.conf")]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as supplicant:
            _follow(port, supplicant)
        if not port.held and (SYS / nic).exists():
            time.sleep(5)                          # ended by itself: again in a few seconds
    (PUB / nic).unlink(missing_ok=True)


def apply_all(settings: conf.Layers) -> None:
    _rooms()
    if settings.get("DOT1X") == "off":
        if any(PUB.glob("*")):                # nothing to ask of systemd at every start of a device without it
            run("systemctl", "stop", "--no-block", "openthinrdp-dot1x@*.service")
        for file in [*PUB.glob("*"), *PRIVATE.glob("*.hold")]:
            file.unlink()
        return
    now = signature(wanted(settings.get))
    for nic in wired():
        running = run("systemctl", "is-active", "-q", unit(nic)).returncode == 0 or state(nic).startswith("incomplete")
        if files.read(PRIVATE / f"{nic}.sig") != now or not running:
            (PRIVATE / f"{nic}.hold").unlink(missing_ok=True)
            run("systemctl", "restart", "--no-block", unit(nic))


def status(get: Get) -> str:
    if get("DOT1X") == "off":
        return "off"
    states = "; ".join(f"{f.name}: {state(f.name)}" for f in sorted(PUB.glob("*")) if not f.name.startswith("."))
    states = states or f"{get('DOT1X')}, not started (no wired adapter configured yet)"
    return f"{states} - {eap.warning(get)}" if eap.warning(get) else states


def wait(nic: str, seconds: int = 40) -> None:
    """The old network sets the address only once the port is open: authenticated, refused or nobody to ask."""
    _rooms()
    if run("systemctl", "is-active", "-q", unit(nic)).returncode:
        (PUB / nic).unlink(missing_ok=True)
        run("systemctl", "start", "--no-block", unit(nic))
    run("ip", "link", "set", nic, "up")
    for attempt in range(seconds * 2):
        if attempt >= 10 and not carrier(nic):
            return
        if state(nic).startswith(("authenticated", "failed", "no authenticator", "incomplete")):
            return
        time.sleep(0.5)


class Refused(Exception):
    """What is wrong with what the manager sent."""


def _changed() -> None:
    """A new password or certificate: the Wi-Fi configuration and the supplicants with it."""
    for hold in PRIVATE.glob("*.hold"):
        hold.unlink()
    settings = conf.Layers()
    if settings.get("WIFI_SECURITY") in ("peap", "tls"):
        wifi.update({})
    apply_all(settings)


def _sent(limit: int) -> str:
    """The manager's input: a .NET program may start it with a UTF-8 mark, Windows ends the lines with CR."""
    return sys.stdin.buffer.read(limit).decode(errors="replace").removeprefix("\ufeff").replace("\r", "")


def password() -> str:
    _rooms()
    line = _sent(4096).split("\n")[0]
    if not 1 <= len(line) <= 256:
        raise Refused("one line of 1 to 256 characters is needed")
    store_secret("eap-password", line + "\n")
    events.event("802.1X: password received from the manager")
    _changed()
    return "password"


def _openssl(secret: str, *arguments: str) -> str:
    """openssl with its password on stdin, never on the command line (ps shows it to every account)."""
    done = run("openssl", *arguments, stdin=secret + "\n")
    return done.stdout if done.returncode == 0 else ""


def _pem(text: str, kind: str) -> str:
    return "".join(m[0] + "\n" for m in re.finditer(rf"-----BEGIN {kind}-----\n.*?\n-----END {kind}-----", text, re.DOTALL))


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
    if not run("openssl", *crt_args).returncode == 0:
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


def client() -> str:
    """Stdin: PASSWORD=<of the key or of the PKCS#12> (optional), then PKCS12=<the .pfx file in base64, one line>, or PEM
    blocks: the certificate of the device first (then its chain) and the private key."""
    _rooms()
    with tempfile.TemporaryDirectory(dir=PRIVATE) as room:        # the decrypted key: in memory, gone at every way out
        certificates, key, subject, until = _checked(Path(room), _sent(262144))
    eap.DIR.mkdir(parents=True, exist_ok=True)
    files.write(eap.CERT, certificates)
    store_secret("eap-client.key", key)
    events.event(f"802.1X: client certificate received from the manager ({subject}, valid until {until})")
    _changed()
    return f"client {subject}, valid until {until}"


def main(arguments: list[str]) -> int:
    match arguments:
        case ["run", nic]:
            supervise(nic)
        case ["wait", nic]:
            if conf.Layers().get("DOT1X") != "off":
                wait(nic)
        case ["stop", nic]:
            run("systemctl", "stop", "--no-block", unit(nic))
            (PUB / nic).unlink(missing_ok=True)
        case ["apply"]:
            apply_all(conf.Layers())
        case ["status"]:
            print(status(conf.Layers().get))
        case ["password" | "client" as what]:
            try:
                print(f"OK={password() if what == 'password' else client()}")
            except Refused as why:
                print(f"ERROR={why}")
                return 1
        case _:
            print("usage: dot1x.sh run IF | apply | status | password | client | wait IF | stop IF")
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
