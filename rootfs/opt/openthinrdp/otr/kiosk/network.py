"""The network the device is on, as the screens show it."""
import re
from dataclasses import dataclass

from .. import hardware, shell


@dataclass(frozen=True)
class Link:
    kind: str = "none"          # wired, wifi or none
    name: str = ""              # of the Wi-Fi
    bars: int = 0               # 1-4
    address: str = ""           # IPv4


def bars(dbm: float) -> int:
    return 1 + sum(dbm >= least for least in (-75, -65, -55))


def _address(nic: str) -> str:
    return hardware.address(nic).partition("/")[0]


def link() -> Link:
    """The cable first, else the Wi-Fi it is joined to."""
    network = hardware.network()
    for nic in network.wired:
        if network.attribute(nic, "carrier") == "1":
            return Link("wired", address=_address(nic))
    for nic in network.wifi:
        if "Connected" in (said := shell.output("/usr/sbin/iw", "dev", nic, "link", timeout=3)):
            name, signal = re.search(r"SSID: (.*)", said), re.search(r"signal: (-?[0-9.]+)", said)
            return Link("wifi", name[1] if name else "", bars(float(signal[1]) if signal else -90), _address(nic))
    return Link()
