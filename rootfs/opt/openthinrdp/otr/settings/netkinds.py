"""The kinds of the values of a network: names, addresses, keys, the Wi-Fi and 802.1X."""

import re
from collections.abc import Callable

from .. import files
from . import values
from .checked import Checked, Kind, message, result
from .schema import Schema, Setting


def is_name(schema: Schema, value: str) -> bool:
    return schema.matches("name", value)


def is_host_port(schema: Schema, value: str) -> bool:
    host, port = values.split_port(value)
    known = values.is_ip(host) or values.is_ipv6(host) or is_name(schema, host)
    return known and (port is None or values.is_port(port))


def host(schema: Schema, s: Setting, value: str) -> Checked:
    return result(schema.matches("host", value) and not value.isdigit(), value, message(s))


def host_port(schema: Schema, s: Setting, value: str) -> Checked:
    v = value.strip()
    return result(not v or is_host_port(schema, v), v, message(s), v)


def each(good: Callable[[Schema, str], bool]) -> Kind:
    """A list, each of its items checked by GOOD."""

    def check(schema: Schema, s: Setting, value: str) -> Checked:
        items = values.words(value)
        return " ".join(items), [(message(s), item) for item in items if not good(schema, item)]

    return check


def cidr(_schema: Schema, s: Setting, value: str) -> Checked:
    v = values.plain("".join(value.split()))
    return result(not v or values.is_cidr(v), v, message(s))


def wg_key(_schema: Schema, s: Setting, value: str) -> Checked:
    v = "".join(value.split())
    return result(not v or re.fullmatch(r"[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=", v) is not None, v, message(s))


def mac(_schema: Schema, s: Setting, value: str) -> Checked:
    v = values.lower(value).replace("-", ":")
    return result(not v or re.fullmatch(values.MAC, v) is not None, v, message(s))


def eap_ca(_schema: Schema, _s: Setting, value: str) -> Checked:
    if values.lower(value) in ("", "system"):
        return "system", []
    return result(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.crt", value) is not None, value, "BAD_EAP_CA")


def network_name(_schema: Schema, s: Setting, value: str) -> Checked:
    """At most 32 bytes (the standard counts bytes), nothing the file of wpa_supplicant could take otherwise."""
    good = len(files.to_bytes(value)) <= 32 and not re.search(r'["|\\]', value)
    return result(good, value, "BAD_SSID", "" if s.key == "WIFI_SSID" else value)
