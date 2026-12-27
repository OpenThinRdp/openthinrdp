"""The network of the device: systemd-networkd and resolved, wpa_supplicant, the VPN."""

import json
import re
from pathlib import Path

from .. import files, paths
from ..secret import Secret
from ..sent import Refused as Refused
from ..sent import receive as receive
from ..shell import run as run

SYS = Path("/sys/class/net")
# who is in charge: "new VERSION", "trying VERSION", "failed VERSION why"; no file = the old network (ifupdown)
RECORD = paths.STATE / "network"

RESOLV, RESOLVED = Path("/etc/resolv.conf"), Path("/run/systemd/resolve/resolv.conf")


def switched() -> bool:
    return files.old(RECORD).startswith(("new", "trying"))  # not read: nobody moves files around


def keep(secret: Secret, text: str) -> None:
    """A secret from the manager: OK= is answered only for what is written."""
    if not secret.keep(text):
        raise Refused("could not be written")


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
