"""The network of the device: systemd-networkd and resolved, wpa_supplicant, the VPN."""

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from .. import vault, files, paths, shell
from ..settings import values

SYS = Path(os.environ.get("NETSYS", "/sys/class/net"))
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


def receive(take: Callable[[str], str], limit: int) -> int:
    """What the manager sends over SSH, on stdin: a .NET program may start it with a UTF-8 mark, Windows ends the lines
    with CR."""
    sent = sys.stdin.buffer.read(limit).decode(errors="replace")
    try:
        print(f"OK={take(sent.removeprefix(chr(0xFEFF)).replace(chr(13), ''))}")
    except Refused as why:
        print(f"ERROR={why}")
        return 1
    return 0


def wired() -> list[str]:
    return sorted(p.name for p in SYS.glob("*") if p.name.startswith(("en", "eth")))


def wireless() -> list[str]:
    return sorted(p.name for p in SYS.glob("wl*"))


def carrier(nic: str) -> bool:
    return (files.read(SYS / nic / "carrier") or "").strip() == "1"


def address(nic: str | None = None) -> str:
    """The first global IPv4 address with its prefix, of an adapter or (None) of the device; "" without one."""
    if nic == "":
        return ""
    of = ["dev", nic] if nic else []
    found = json.loads(run("ip", "-j", "-4", "addr", "show", *of, "scope", "global").stdout or "[]")
    return next((f"{a['local']}/{a['prefixlen']}" for link in found for a in link.get("addr_info", [])), "")


def nameservers() -> list[str]:
    """Those asked, not the address of resolved itself."""
    return re.findall(r"^nameserver\s+(\S+)", files.read(RESOLVED) or files.read(RESOLV) or "", re.MULTILINE)


def renew(nic: str) -> None:
    """The address asked again: the switch or the access point may have put the device in another network."""
    if switched():
        run("networkctl", "reconfigure", nic)
    elif run("pgrep", "-f", f"^dhcpcd: {nic} ").returncode == 0:
        run("dhcpcd", "-n", nic)


def host_port(value: str, port: int) -> tuple[str, int]:
    """A "name[:port]" setting."""
    host, found = values.split_port(value)
    return host, int(found) if found and found.isdigit() else port


def secret_path(name: str) -> Path:
    return vault.Secret(name).path()


def store_secret(name: str, text: str) -> bool:
    return vault.Secret(name).keep(text)


def forget_secret(name: str) -> None:
    vault.Secret(name).forget()
