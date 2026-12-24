"""The network of the device: systemd-networkd and resolved, wpa_supplicant, the VPN."""

import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from .. import files, paths
from ..secret import Secret

SYS = Path("/sys/class/net")
# who is in charge: "new VERSION", "trying VERSION", "failed VERSION why"; no file = the old network (ifupdown)
RECORD = paths.STATE / "network"

RESOLV, RESOLVED = Path("/etc/resolv.conf"), Path("/run/systemd/resolve/resolv.conf")


def switched() -> bool:
    return (files.read(RECORD) or "").startswith(("new", "trying"))


def run(*command: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """A program that may fail or be missing: its code says so."""
    try:
        return subprocess.run(command, input=stdin, capture_output=True, text=True, errors=files.ERRORS, check=False)
    except FileNotFoundError:
        return subprocess.CompletedProcess(command, 127, "", "")


class Refused(Exception):
    """What is wrong with what the manager sent."""


def keep(secret: Secret, text: str) -> None:
    """A secret from the manager: OK= is answered only for what is written."""
    if not secret.keep(text):
        raise Refused("could not be written")


def receive(take: Callable[[str], str], limit: int) -> int:
    """What the manager sends over SSH, on stdin: a .NET program may start it with a UTF-8 mark, Windows ends the lines
    with CR."""
    sent = sys.stdin.buffer.read(limit).decode(errors="replace")
    try:
        print(f"OK={take(sent.removeprefix('\ufeff').replace('\r', ''))}")
    except Refused as why:
        print(f"ERROR={why}")
        return 1
    return 0


def wired() -> list[str]:
    return sorted(p.name for p in SYS.glob("*") if p.name.startswith(("en", "eth")))


def wireless() -> list[str]:
    return sorted(p.name for p in SYS.glob("wl*"))


def carrier(nic: str) -> bool:
    return files.value(SYS / nic / "carrier") == "1"


def address(nic: str | None = None) -> str:
    """The first global IPv4 address with its prefix, of an adapter or (None) of the device; "" without one."""
    if nic == "":
        return ""
    of = ["dev", nic] if nic else []
    found = json.loads(run("ip", "-j", "-4", "addr", "show", *of, "scope", "global").stdout or "[]")
    return next((f"{a['local']}/{a['prefixlen']}" for link in found for a in link.get("addr_info", [])), "")


def ip(nic: str | None = None) -> str:
    """That address without its prefix."""
    return address(nic).partition("/")[0]


def nameservers() -> list[str]:
    """Those asked, not the address of resolved itself."""
    return re.findall(r"^nameserver\s+(\S+)", files.read(RESOLVED) or files.read(RESOLV) or "", re.MULTILINE)


def renew(nic: str) -> None:
    """The address asked again: the switch or the access point may have put the device in another network."""
    if switched():
        run("networkctl", "reconfigure", nic)
    elif run("pgrep", "-f", f"^dhcpcd: {nic} ").returncode == 0:
        run("dhcpcd", "-n", nic)
