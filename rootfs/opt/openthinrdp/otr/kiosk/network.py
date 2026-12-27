"""The network the device is on, as the screens show it."""

import re
from dataclasses import dataclass

from .. import hardware, net, shell
from ..net import wifi_adapter


@dataclass(frozen=True)
class Link:
    kind: str = "none"  # wired, wifi or none
    name: str = ""  # of the Wi-Fi
    bars: int = 0  # 1-4
    address: str = ""  # IPv4


def bars(dbm: float) -> int:
    return 1 + sum(dbm >= least for least in (-75, -65, -55))


def link() -> Link:
    """The cable first, else the Wi-Fi it is joined to."""
    network = hardware.network()
    for nic in network.wired:
        if network.attribute(nic, "carrier") == "1":
            return Link("wired", address=net.ip(nic))
    for nic in network.wifi:
        if "Connected" in (said := shell.output("/usr/sbin/iw", "dev", nic, "link", timeout=3)):
            name, signal = re.search(r"SSID: (.*)", said), re.search(r"signal: (-?[0-9.]+)", said)
            strength = bars(float(signal[1]) if signal else -90)
            return Link("wifi", wifi_adapter.shown_name(name[1]) if name else "", strength, net.ip(nic))
    return Link()
