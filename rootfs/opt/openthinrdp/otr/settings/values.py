"""What a value is: an address, a name with a port, a key. Each answers a question about one text, nothing else."""

import hashlib
import ipaddress
import re

from .. import files

MAC = r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}"  # capitals or not: who uses it decides
WG_KEY = r"[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]="  # 32 bytes in base64
USB_ID = r"[0-9a-f]{4}:[0-9a-f]{4}"  # vendor:product
RDP_PORT = 3389
HOST = r"[A-Za-z0-9][A-Za-z0-9.:-]{0,252}"  # the name or the address of a computer, as learnt and asked for
# the Wi-Fi networks of the settings, by the end of their keys (WIFI_SSID, WIFI_SSID_2...): the main one, the others
WIFI_MAIN, *WIFI_OTHERS = WIFI_NETWORKS = ("", "_2", "_3", "_4")
WIFI_KEYS = tuple(f"WIFI_PSK{n}" for n in WIFI_NETWORKS)
# what nothing typed at the device holds: control characters and the separators of lines (inside a character class)
CONTROL = r"\x00-\x1f\x7f-\x9f\u2028\u2029"
LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def lower(value: str) -> str:
    """Lower case of the English letters alone, as every program of the project compares."""
    return value.translate(LOWER)


def words(value: str) -> list[str]:
    """A list as people write it: separated by spaces, commas or semicolons."""
    return re.sub(r"[ ,;]+", " ", value).strip(" ").split(" ") if value.strip(" ,;") else []


def share_server(share: str) -> str:
    """The server of a shared folder, written //server/folder or with backslashes."""
    return lower(share).replace("\\", "/").removeprefix("//").split("/")[0]


def plain(value: str) -> str:
    """IPv4 addresses, masks and networks without the zeros in front of a number (192.168.000.010): they count as
    decimal, as versions before 0.5.0 read them; ipaddress and networkd refuse them."""
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", value)


def routes(value: str) -> list[ipaddress.IPv4Network]:
    """VPN_ROUTES as networks: the bits of the host written in one do not count."""
    return [ipaddress.IPv4Network(route, strict=False) for route in words(plain(value))]


def is_ip(value: str) -> bool:
    """As ipaddress takes it: the one rule of the screen, of the folder and of the network."""
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return True


def ip_number(value: str) -> int:
    a, b, c, d = (int(n) for n in value.split("."))
    return a << 24 | b << 16 | c << 8 | d


def is_mask(value: str) -> bool:
    if not is_ip(value) or not ip_number(value):
        return False
    hosts = ~ip_number(value) & 0xFFFFFFFF
    return hosts & (hosts + 1) == 0


def is_cidr(value: str) -> bool:
    address, slash, bits = value.partition("/")
    return bool(slash) and is_ip(address) and re.fullmatch(r"[0-9]{1,2}", bits) is not None and int(bits) <= 32


def is_ipv6(value: str) -> bool:
    try:
        return re.fullmatch(r"[0-9A-Fa-f:]+", value) is not None and bool(ipaddress.IPv6Address(value))
    except ValueError:
        return False


def split_port(value: str) -> tuple[str, str | None]:
    """The host and what is written as its port. More than one colon and no brackets: an IPv6 address alone."""
    if m := re.fullmatch(r"\[(.*)\](?::(.*))?", value):
        return m[1], m[2]
    host, colon, port = value.partition(":")
    return (value, None) if not colon or ":" in port else (host, port)


def is_port(value: str) -> bool:
    return re.fullmatch(r"[0-9]{1,5}", value) is not None and 1 <= int(value) <= 65535


def host_port(value: str, default: int = RDP_PORT) -> tuple[str, int]:
    """The host and the port of "name[:port]"; DEFAULT for a port not written, or that is none."""
    host, port = split_port(value)
    return host, int(port) if port and is_port(port) else default


def wifi_key(ssid: str, typed: str) -> str | None:
    """The 64 hex digits wpa_supplicant takes for the network SSID, from its password or from the digits themselves;
    None = TYPED is neither."""
    if re.fullmatch(r"[0-9a-fA-F]{64}", typed):
        return typed.lower()
    password = files.to_bytes(typed)
    if not 8 <= len(password) <= 63:
        return None
    return hashlib.pbkdf2_hmac("sha1", password, files.to_bytes(ssid), 4096, 32).hex()


# the names X gives its keys (FreeRDP refuses the command line, the whole session, for any other)
KEY = re.compile(
    "[a-z0-9]|f([1-9]|[12][0-9]|3[0-5])|escape|tab|return|space|backspace|delete|insert|home|end|prior|next|"
    "left|right|up|down|print|pause|menu|minus|equal|comma|period|slash|backslash|semicolon|apostrophe|grave|"
    "bracketleft|bracketright|"
    "scroll_lock|num_lock|kp_[0-9]|kp_add|kp_subtract|kp_multiply|kp_divide|kp_enter"
)


def close_key(value: str) -> str | None:
    """ctrl+alt+q: Ctrl, Alt or Win (and Shift) with one key, in one order; "" stays empty, None = not one."""
    names = {"control": "ctrl", "win": "super", "windows": "super", "meta": "super"}
    order = ["shift", "ctrl", "alt", "super"]
    value = lower(value).replace(" ", "")
    if not value:
        return ""
    *held, key = (names.get(k, k) for k in value.split("+"))
    if not KEY.fullmatch(key) or not set(held) <= set(order) or not set(held) - {"shift"}:
        return None
    return "+".join([*(m for m in order if m in held), key])
