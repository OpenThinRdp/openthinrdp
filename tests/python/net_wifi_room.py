"""What the tests of test_net_wifi*.py share."""

from typing import ClassVar

from otr.settings import device as settings_device
from otr.settings.device import Device

SCAN = """BSS 00:11:22:33:44:55(on wlan0)
\tsignal: -70.00 dBm
\tSSID: Office
\tRSN:\t * Version: 1
BSS 00:11:22:33:44:56(on wlan0)
\tsignal: -52.00 dBm
\tSSID: Office
\tRSN:\t * Version: 1
BSS 00:11:22:33:44:57(on wlan0)
\tsignal: -60.00 dBm
\tSSID: Corp
\tRSN:\t * Version: 1
\t\t * Authentication suites: IEEE 802.1X
BSS 00:11:22:33:44:58(on wlan0)
\tsignal: -80.00 dBm
\tcapability: ESS Privacy
\tSSID: Old
BSS 00:11:22:33:44:59(on wlan0)
\tsignal: -40.00 dBm
\tSSID: \\x00\\x00
"""


K = "ab" * 32


class WifiKeys(Device):
    def __init__(self, **keys: str) -> None:
        super().__init__()
        self.keys = keys

    def wifi_key(self, network: str) -> str:
        return self.keys.get(network.replace(" ", "_"), "")


class Kiosk(settings_device.Device):
    """The real device of the settings, with the programs a test computer may lack."""

    has_wpa = True
    browsers: ClassVar[list[str]] = ["chromium"]

    def wifi_key(self, network: str) -> str:
        return ""
