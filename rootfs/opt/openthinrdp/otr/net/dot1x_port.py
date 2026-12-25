"""802.1X on one wired adapter: what it has to do, its wpa_supplicant and what that says, the cable.
The state of each adapter: /run/openthinrdp-dot1x/IF, readable by all, no secret in it. A password the server refuses is
not tried again for an hour (or until a new one arrives): switches ask every minute, a domain account would be
locked."""

import hashlib
import os
import re
import selectors
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

from .. import conf, events, files
from ..shell import run
from . import SYS, carrier, eap, renew
from .render import wpa

PUB = Path("/run/openthinrdp-dot1x")
PRIVATE = Path("/run/openthinrdp/dot1x")  # the configuration (with the password), the control socket: root only
NOAUTH = 15  # no answer to EAPOL in this time: a port without 802.1X
HOLD = 3600  # a refused PEAP password: the next try after this
SOON = 15  # refused before the password went: the next try after this, twice as long each time, at most HOLD
NAMES = {"peap": "PEAP", "tls": "EAP-TLS"}


def make_rooms() -> None:
    PUB.mkdir(mode=0o755, exist_ok=True)
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)


def state(nic: str) -> str:
    return files.value(PUB / nic)


def keep_state(nic: str, text: str) -> None:
    files.write(PUB / nic, text + "\n")


def unit(nic: str) -> str:
    return f"openthinrdp-dot1x@{nic}.service"


def wanted(settings: conf.Layers) -> tuple[str, str]:
    """("off", "") | ("incomplete", why) | ("run", the configuration of the supplicant)."""
    mode = settings.get("DOT1X")
    if mode == "off":
        return "off", ""
    if not shutil.which("wpa_supplicant"):
        return "incomplete", "wpasupplicant missing"
    if lacks := eap.missing(settings, mode):
        return "incomplete", lacks
    block = ["key_mgmt=IEEE8021X", "eapol_flags=0", *eap.block(settings, mode)]
    return "run", wpa([block], f"ctrl_interface={PRIVATE}/ctrl", "ap_scan=0")


def signature(what: tuple[str, str]) -> str:
    return hashlib.sha256(files.to_bytes(":".join(what))).hexdigest()


def _quoted(name: str, line: str) -> str:
    found = re.search(rf"{name}='([^']*)'", line)
    return "".join(c for c in found[1] if c.isprintable())[:120] if found else ""


class Port:
    """What the supplicant of one adapter says (wpa_supplicant 2.10/2.11, level info), and what the cable does."""

    def __init__(self, nic: str, mode: str, early: int = 0) -> None:
        self.nic, self.mode = nic, mode
        self.early = early  # failures in a row before the password went
        self.authed = self.heard = self.held = self.trusted = False
        self.kind = self.why = self.server = ""
        self.plugged: bool | None = None
        self.since, self.asked = 0.0, 0

    def said(self, line: str) -> None:
        if "CTRL-EVENT-EAP-STARTED" in line:
            self.heard, self.why, self.kind, self.trusted = True, "", "", False
        elif "CTRL-EVENT-EAP-PEER-CERT" in line and "depth=0" in line:
            # the name of the server comes from the network: host name characters only
            name = re.sub(r"/.*", "", _quoted("subject", line).rpartition("CN=")[2])
            self.server = re.sub(r"[^A-Za-z0-9.-]", "", name)[:64]
            self.trusted = True  # from here on the tunnel is made and the password may go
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
        self.heard, self.early = True, 0
        if self.authed:
            return
        self.authed = True
        how = f"{NAMES[self.mode]}{f', server {self.server}' if self.server else ''}"
        keep_state(self.nic, f"authenticated ({how})")
        events.event(f"802.1X: authenticated on {self.nic} ({how})")
        renew(self.nic)

    def _refused(self) -> None:
        if self.authed:  # the switch may move the port to another network (a guest VLAN)
            self.authed = False
            renew(self.nic)
        what = "certificate, account or network policy" if self.mode == "tls" else "user, password or network policy"
        why = self.why or f"refused by the server ({what})"
        if self.mode == "peap" and self.kind != "cert":
            why = self._hold(why)
        if state(self.nic) != f"failed: {why}":
            events.event(f"802.1X: failed on {self.nic}: {why}")
        keep_state(self.nic, f"failed: {why}")
        self.why = self.kind = ""

    def _hold(self, why: str) -> str:
        """No try before a time: an hour once the password has gone, as the account counts the failure; soon when it
        has not (a RADIUS server that does not answer). WHY with the time said."""
        sent = self.trusted or self.kind == "password"
        wait = HOLD if sent else min(SOON << min(self.early, 8), HOLD)
        self.early = 0 if sent else self.early + 1
        when = time.strftime("%H:%M", time.localtime(time.time() + wait))
        why += f": next try at {when}" + (", or as soon as a new password arrives" if sent else "")
        # waited for on the clock that never jumps (the file is in /run: it ends with the start of the device)
        files.write(PRIVATE / f"{self.nic}.hold", f"{int(time.monotonic()) + wait}\nfailed: {why}\n", 0o600)
        self.held = True
        return why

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
            events.event(
                f"802.1X: no authenticator on {self.nic} (no answer in {NOAUTH} s: a port without 802.1X), "
                "the network without it"
            )
        if self.asked < 2 and waited >= (2, 8)[self.asked]:
            self.asked += 1
            return True
        return False


def _heard(output: int) -> Iterator[list[bytes]]:
    """The whole lines of the supplicant as they come, and none every second without; ends with its output."""
    rest = b""
    os.set_blocking(output, False)
    with selectors.DefaultSelector() as ready:
        ready.register(output, selectors.EVENT_READ)
        while True:
            if not ready.select(1.0):
                yield []
                continue
            if not (chunk := os.read(output, 65536)):
                return
            *lines, rest = (rest + chunk).split(b"\n")
            yield lines


def _follow(port: Port, supplicant: subprocess.Popen[bytes]) -> None:
    """Until it ends: its lines into the journal of the unit (no secret at this level) and the port; the cable
    watched."""
    assert supplicant.stdout
    ask = ("wpa_cli", "-p", f"{PRIVATE}/ctrl", "-i", port.nic)
    for lines in _heard(supplicant.stdout.fileno()):
        for line in lines:
            print(text := line.decode(errors="replace"), flush=True)
            port.said(text)
            if port.held:
                run(*ask, "terminate")
        if not (SYS / port.nic).exists():
            run(*ask, "terminate")  # a USB adapter unplugged: its supplicant too
        elif port.cable(carrier(port.nic), time.monotonic()):
            run(*ask, "reassociate")  # a new EAPOL-Start, without the Logoff that would close an open port


def _held(nic: str) -> None:
    """A refused password: nothing sent before its time (also after a restart of the adapter)."""
    hold = PRIVATE / f"{nic}.hold"
    lines = (files.read(hold) or "").split("\n")
    if files.digits(lines[0]):
        keep_state(nic, lines[1])
    while files.digits(lines[0]) and hold.exists() and time.monotonic() < int(lines[0]):
        time.sleep(5)
    hold.unlink(missing_ok=True)


def supervise(nic: str) -> None:
    make_rooms()
    early = 0
    while (SYS / nic).exists():
        if (settings := conf.for_a_program()) is None:
            time.sleep(5)  # the port stays as it is
            continue
        kind, text = what = wanted(settings)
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
        port = Port(nic, settings.get("DOT1X"), early)
        command = ["wpa_supplicant", "-D", "wired", "-i", nic, "-c", str(PRIVATE / f"{nic}.conf")]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as supplicant:
            _follow(port, supplicant)
        early = port.early
        if not port.held and (SYS / nic).exists():
            time.sleep(5)  # ended by itself: again in a few seconds
    (PUB / nic).unlink(missing_ok=True)
