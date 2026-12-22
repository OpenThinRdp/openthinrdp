"""The network the device is on, as the screens show it. Read without root."""
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

NICS = Path("/sys/class/net")


@dataclass(frozen=True)
class Link:
    kind: str = "none"          # wired, wifi or none
    name: str = ""              # of the Wi-Fi
    bars: int = 0               # 1-4
    address: str = ""           # IPv4


def _said(*command: str) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=3, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _address(nic: str) -> str:
    found = re.search(r" inet ([0-9.]+)", _said("ip", "-4", "-o", "addr", "show", "dev", nic, "scope", "global"))
    return found[1] if found else ""


def _has_cable(nic: str) -> bool:
    try:
        return (NICS / nic / "carrier").read_text().strip() == "1"
    except OSError:                 # the card is off
        return False


def bars(dbm: float) -> int:
    return 1 + sum(dbm >= least for least in (-75, -65, -55))


def link() -> Link:
    """The cable first, else the Wi-Fi it is joined to."""
    nics = sorted(nic.name for nic in NICS.iterdir())
    for nic in nics:
        if nic.startswith(("en", "eth")) and _has_cable(nic):
            return Link("wired", address=_address(nic))
    for nic in nics:
        if nic.startswith("wl") and "Connected" in (said := _said("/usr/sbin/iw", "dev", nic, "link")):
            name, signal = re.search(r"SSID: (.*)", said), re.search(r"signal: (-?[0-9.]+)", said)
            return Link("wifi", name[1] if name else "", bars(float(signal[1]) if signal else -90), _address(nic))
    return Link()
