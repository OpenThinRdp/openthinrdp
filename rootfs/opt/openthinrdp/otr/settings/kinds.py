"""The kinds of a value (settings.schema): each gives the value in its stored form and what is wrong with it.

A check never changes anything and never reads another setting: what depends on two of them is in rules.py.
"""

import re
from collections.abc import Callable
from pathlib import Path

from .. import texts
from . import values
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


def is_name(schema: Schema, value: str) -> bool:
    return schema.matches("name", value)


def is_host_port(schema: Schema, value: str) -> bool:
    host, port = values.split_port(value)
    known = values.is_ip(host) or values.is_ipv6(host) or is_name(schema, host)
    return known and (port is None or values.is_port(port))


def choice(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    """The first value when nothing matches; "-" stands for the empty one."""
    names: dict[str, str] = {}
    for option in s.args:
        name, _, aliases = option.partition("=")
        stored = "" if name == "-" else name
        names.update(dict.fromkeys([stored, *filter(None, aliases.split(","))], stored))
    return names.get(values.lower(value), next(iter(names.values()))), []


def loose_choice(schema: Schema, device: Device, s: Setting, value: str) -> Checked:
    """choice!: people write these in more ways than a list can say."""
    v = values.lower(value)
    if s.key == "CAMERA_MAX":
        v = next((size + "p" for size in ("720", "1080") if v.startswith(size)), v)
    elif s.key == "DISPLAY_SCALE":
        v = re.sub("[ %]", "", v)
    stored, _ = choice(schema, device, s, v)
    if s.key != "ANON_STATS":
        return stored, []
    # a word nobody knows must not turn the anonymous data on
    known = {"", "on", "yes", "1", "true", "all", "completo", "tutto", "volledig"} | {
        a for o in s.args for a in re.split("[=,]", o)
    }
    return result(v in known, stored, "BAD_ANON_STATS")


def number(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    text, low, high = s.args
    good = re.fullmatch(f"[0-9]{{1,{len(high)}}}", value) is not None and int(low) <= int(value) <= int(high)
    return result(good, str(int(value)) if good else value, text)


def interval(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = value.replace(" ", "") or "5"
    good = re.fullmatch("[0-9]{1,2}", v) is not None and 2 <= int(v) <= 30
    return result(good, str(int(v)) if good else v, "BAD_INTERVAL")


def text(schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    return result(len(value) <= 200 and not schema.matches("badtext", value), value, s.args[0])


def pattern(schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    return result((s.optional and not value) or schema.matches(s.kind, value), value, message(s))


def color(schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    return result(schema.matches("color", value), value, message(s), s.key)


def host(schema: Schema, device: Device, s: Setting, value: str) -> Checked:
    v = value or device.hostname
    return result(schema.matches("host", v) and not v.isdigit(), v, message(s))


def host_port(schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    v = value.strip()
    return result(not v or is_host_port(schema, v), v, message(s), v)


def each(good: Callable[[Schema, str], bool]) -> Kind:
    """A list, each of its items checked by GOOD."""

    def check(schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
        items = values.words(value)
        return " ".join(items), [(message(s), item) for item in items if not good(schema, item)]

    return check


def usb(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    ids = values.words(re.sub("[A-F]", lambda m: m[0].lower(), value))
    return result(all(re.fullmatch("[0-9a-f]{4}:[0-9a-f]{4}", i) for i in ids), " ".join(ids), message(s))


def cidr(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    v = "".join(value.split())
    return result(not v or values.is_cidr(v), v, message(s))


def wg_key(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    v = "".join(value.split())
    return result(not v or re.fullmatch(r"[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=", v) is not None, v, message(s))


def mac(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    v = re.sub("[A-F]", lambda m: m[0].lower(), value).replace("-", ":")
    return result(re.fullmatch("(([0-9a-f]{2}:){5}[0-9a-f]{2})?", v) is not None, v, message(s))


def resolution(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = values.lower(value).replace(" ", "").replace("*", "x")
    v = "native" if v in ("", "nativa", "auto") else v
    return result(v == "native" or re.fullmatch("[1-9][0-9]{2,4}x[1-9][0-9]{2,4}", v) is not None, v, "BAD_RESOLUTION")


def close_key(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = values.close_key(value)
    return result(v is not None, v or "", "BAD_CLOSEKEY")


def time_zone(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = value.replace(" ", "")
    shape = re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+){0,2}", v)
    return result(not v or (shape is not None and Path("/usr/share/zoneinfo", v).is_file()), v, "BAD_TZ", v)


def language(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    """A language without a file here is English, and Check.lost_language says which one it was."""
    v = values.lower(value)
    if not re.fullmatch("[a-z]{2}", v):
        return v, [("BAD_LANGUAGE", "")]
    return (v if texts.file_of(v) else "en"), []


def country(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = value.upper()
    return result(re.fullmatch("([A-Z]{2})?", v) is not None, v, "BAD_COUNTRY")


def eap_ca(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    if values.lower(value) in ("", "system"):
        return "system", []
    return result(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.crt", value) is not None, value, "BAD_EAP_CA")


def version(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    v = values.lower(value)
    if s.kind == "updateto" and v in ("", "ultima", "ultimo"):
        v = "latest"
    return result(re.fullmatch("[0-9a-z._-]*", v) is not None, v, "BAD_UPDATE_TO")


def hours(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = value.replace(" ", "")
    m = re.fullmatch("([01]?[0-9]|2[0-3])-([01]?[0-9]|2[0-4])", v)
    return result(not v or (m is not None and int(m[1]) != int(m[2])), v, "BAD_UPDATE_HOURS")


def days(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = "".join(sorted(set(re.sub("[^1-7]", "", value)))) or "1234567"
    return result(re.fullmatch("[1-7 ,;]*", value) is not None, v, "BAD_DAYS")


def pin_hash(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    v = values.lower(value)
    return result(re.fullmatch("(pbkdf2-sha256:[0-9]{4,7}:[0-9a-f]{32}:[0-9a-f]{64})?", v) is not None, v, "BAD_PIN")


def network_name(_schema: Schema, _device: Device, s: Setting, value: str) -> Checked:
    """At most 32 bytes (the standard counts bytes), nothing the file of wpa_supplicant could take otherwise."""
    good = len(value.encode("utf-8", "surrogateescape")) <= 32 and not re.search(r'["|\\]', value)
    return result(good, value, "BAD_SSID", "" if s.key == "WIFI_SSID" else value)


def as_written(_schema: Schema, _device: Device, _s: Setting, value: str) -> Checked:
    """Checked by a rule with other settings (rules.py)."""
    return value, []


KINDS: dict[str, Kind] = {
    "choice": choice,
    "choice!": loose_choice,
    "int": number,
    "interval": interval,
    "text": text,
    "color": color,
    "host": host,
    "hostport": host_port,
    "hostports": each(is_host_port),
    "names": each(is_name),
    "dnsnames": each(is_name),
    "cidrs": each(lambda _schema, v: values.is_cidr(v)),
    "ips": each(lambda _schema, v: values.is_ip(v)),
    "urls": each(lambda schema, v: schema.matches("url", v)),
    "usb": usb,
    "cidr": cidr,
    "wgkey": wg_key,
    "mac": mac,
    "resolution": resolution,
    "closekey": close_key,
    "tz": time_zone,
    "lang": language,
    "country": country,
    "eapca": eap_ca,
    "updateto": version,
    "major": version,
    "hours": hours,
    "days": days,
    "pin": pin_hash,
    "ssid": network_name,
    "ip": as_written,
    "mask": as_written,
    "psk": as_written,
}
