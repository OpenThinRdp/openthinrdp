"""The network of the device: systemd-networkd and resolved, wpa_supplicant, the VPN."""
import json
import os
import re
import subprocess
from pathlib import Path

from .. import files, paths, shell
from ..settings.apply import keep_secret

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


def wired() -> list[str]:
    return sorted(p.name for p in SYS.glob("*") if p.name.startswith(("en", "eth")))


def wireless() -> list[str]:
    return sorted(p.name for p in SYS.glob("wl*"))


def carrier(nic: str) -> bool:
    return (files.read(SYS / nic / "carrier") or "").strip() == "1"


def address(nic: str) -> str:
    """Its first global IPv4 address with the prefix, "" without one."""
    found = json.loads(run("ip", "-j", "-4", "addr", "show", "dev", nic, "scope", "global").stdout or "[]")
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
    """A "name[:port]" setting, read as the shell reads it (lib/common.sh)."""
    host, _, found = shell.call("common", 'host_port "$1" "$2"', value, str(port)).stdout.decode().strip().rpartition(" ")
    return host, int(found) if found.isdigit() else port


def secret_path(name: str) -> Path:
    return Path(shell.call("common secrets", 'secret_path "$1"', name).stdout.decode().strip())


def store_secret(name: str, text: str) -> bool:
    secret_path(name).parent.mkdir(parents=True, exist_ok=True)
    return keep_secret(name, text)


def forget_secret(name: str) -> None:
    shell.call("common secrets", 'secret_forget "$1"', name)
