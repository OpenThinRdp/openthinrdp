"""What a check of a value gives (settings.schema), and the text it says when the value is wrong."""

from collections.abc import Callable

from .device import Device
from .schema import Schema, Setting

Problem = tuple[str, str]  # the key of a text, what is added to it

Checked = tuple[str, list[Problem]]  # the stored form, the problems

Kind = Callable[[Schema, Device, Setting, str], Checked]

# the text of a kind; of a key where its kind has more than one use
MESSAGE = {
    "host": "BAD_HOSTNAME",
    "cidr": "BAD_VPN_ADDRESS",
    "cidrs": "BAD_VPN_ROUTE",
    "ips": "BAD_VPN_DNS",
    "wgkey": "BAD_VPN_KEY",
    "mac": "BAD_WAKE_MAC",
    "dnsnames": "BAD_EAP_SERVER",
    "urls": "BAD_WEBALLOW",
    "usb": "BAD_USBLIST",
    "color": "BAD_COLOR",
    "SIGNIN_KDCS": "BAD_SIGNIN_KDCS",
    "NTP": "BAD_NTP",
    "BROKER_FALLBACK": "BAD_FALLBACK",
    "CONNECTIONS": "BAD_CONNECTIONS",
    "BROKER": "BAD_BROKER",
    "VPN_SERVER": "BAD_VPN_SERVER",
    "RDP_GATEWAY": "BAD_RDP_GATEWAY",
}


def message(s: Setting) -> str:
    return MESSAGE.get(s.key) or MESSAGE.get(s.kind) or s.args[0]


def result(good: bool, value: str, text: str, detail: str = "") -> Checked:
    return value, [] if good else [(text, detail)]
