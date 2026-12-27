"""The kinds of a value (settings.schema): each gives the value in its stored form and what is wrong with it.

A check never changes anything and never reads another setting: what depends on two of them is in rules.py.
"""

import re
from collections.abc import Callable

from .. import conf, paths, texts
from . import values
from .checked import Checked, Kind, message, result
from .netkinds import cidr, each, eap_ca, host, host_port, is_host_port, is_name, mac, network_name, wg_key
from .schema import Schema, Setting


def choice(_schema: Schema, s: Setting, value: str) -> Checked:
    """The first value when nothing matches; "-" stands for the empty one."""
    names = s.words()
    return names.get(values.lower(value), next(iter(names.values()))), []


def _camera_size(value: str) -> str:
    return next((size + "p" for size in ("720", "1080") if value.startswith(size)), value)


# how people also write them, more ways than a list of words can say
WRITTEN: dict[str, Callable[[str], str]] = {
    "CAMERA_MAX": _camera_size,
    "DISPLAY_SCALE": lambda value: re.sub("[ %]", "", value),
}


def loose_choice(schema: Schema, s: Setting, value: str) -> Checked:
    """choice!: a choice written loosely."""
    v = values.lower(value)
    return choice(schema, s, WRITTEN.get(s.key, str)(v))


def number(_schema: Schema, s: Setting, value: str) -> Checked:
    text, low, high = s.args
    good = re.fullmatch(f"[0-9]{{1,{len(high)}}}", value) is not None and int(low) <= int(value) <= int(high)
    return result(good, str(int(value)) if good else value, text)


def interval(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = value.replace(" ", "") or str(conf.REPORT_USUAL)
    good = re.fullmatch("[0-9]{1,2}", v) is not None and conf.REPORT_LEAST <= int(v) <= conf.REPORT_MOST
    return result(good, str(int(v)) if good else v, "BAD_INTERVAL")


def text(schema: Schema, s: Setting, value: str) -> Checked:
    return result(len(value) <= 200 and not schema.matches("badtext", value), value, s.args[0])


def pattern(schema: Schema, s: Setting, value: str) -> Checked:
    return result((s.optional and not value) or schema.matches(s.kind, value), value, message(s))


def color(schema: Schema, s: Setting, value: str) -> Checked:
    return result(schema.matches("color", value), value, message(s), s.key)


def usb(_schema: Schema, s: Setting, value: str) -> Checked:
    ids = values.words(values.lower(value))
    return result(all(re.fullmatch(values.USB_ID, i) for i in ids), " ".join(ids), message(s))


def resolution(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = values.lower(value).replace(" ", "").replace("*", "x")
    v = "native" if v in ("", "nativa", "auto") else v
    return result(v == "native" or re.fullmatch("[1-9][0-9]{2,4}x[1-9][0-9]{2,4}", v) is not None, v, "BAD_RESOLUTION")


def close_key(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = values.close_key(value)
    return result(v is not None, v or "", "BAD_CLOSEKEY")


def known_zone(name: str) -> bool:
    """A time zone by its name: never another file of the folder of the zones, nor a path of the disk."""
    shape = re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+){0,2}", name)
    return shape is not None and (paths.ZONES / name).is_file()


def time_zone(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = value.replace(" ", "")
    return result(not v or known_zone(v), v, "BAD_TZ", v)


def language(_schema: Schema, _s: Setting, value: str) -> Checked:
    """A language without a file here is English, and Check.lost_language says which one it was."""
    v = values.lower(value)
    if not re.fullmatch("[a-z]{2}", v):
        return v, [("BAD_LANGUAGE", "")]
    return (v if texts.file_of(v) else "en"), []


def country(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = value.upper()
    return result(re.fullmatch("([A-Z]{2})?", v) is not None, v, "BAD_COUNTRY")


def version(_schema: Schema, s: Setting, value: str) -> Checked:
    v = values.lower(value)
    if s.kind == "updateto" and v in ("", "ultima", "ultimo"):
        v = "latest"
    return result(re.fullmatch("[0-9a-z._-]*", v) is not None, v, "BAD_UPDATE_TO")


def hours(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = value.replace(" ", "")
    m = re.fullmatch("([01]?[0-9]|2[0-3])-([01]?[0-9]|2[0-4])", v)
    return result(not v or (m is not None and int(m[1]) != int(m[2])), v, "BAD_UPDATE_HOURS")


def days(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = "".join(sorted(set(re.sub("[^1-7]", "", value)))) or "1234567"
    return result(re.fullmatch("[1-7 ,;]*", value) is not None, v, "BAD_DAYS")


def pin_hash(_schema: Schema, _s: Setting, value: str) -> Checked:
    v = values.lower(value)
    return result(re.fullmatch("(pbkdf2-sha256:[0-9]{4,7}:[0-9a-f]{32}:[0-9a-f]{64})?", v) is not None, v, "BAD_PIN")


def address(_schema: Schema, _s: Setting, value: str) -> Checked:
    """An address or a mask; whether it is a good one depends on NETMODE (rules.py)."""
    return values.plain(value), []


def numbers(good: Callable[[str], bool]) -> Kind:
    """A list of addresses or networks."""
    listed = each(lambda _schema, v: good(v))
    return lambda schema, s, value: listed(schema, s, values.plain(value))


def as_written(_schema: Schema, _s: Setting, value: str) -> Checked:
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
    "cidrs": numbers(values.is_cidr),
    "ips": numbers(values.is_ip),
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
    "ip": address,
    "mask": address,
    "psk": as_written,
}
