"""The rules between settings: what one asks of another, and the secrets that go with them. They run after every value
was checked by itself (kinds.py) and find it in check.values in its stored form."""

import re
from typing import TYPE_CHECKING

from .. import files
from . import pin, values

if TYPE_CHECKING:
    from .check import Check


def broker(c: "Check") -> None:
    """The computer of a workgroup is no broker: the message says what the person typed."""
    if (c.values["SETUP"] or c.setup_kind) == "workgroup":
        c.reword("BROKER", "BAD_PC")


def address(c: "Check") -> None:
    v = c.values
    if v["NETMODE"] != "static":
        for key, good in (("IPADDR", values.is_ip), ("NETMASK", values.is_mask), ("GATEWAY", values.is_ip)):
            v[key] = v[key] if good(v[key]) else ""  # left there by a static address of before: not in use
        c.need(not v["DNS1"] or values.is_ip(v["DNS1"]), "DNS1", "BAD_DNS1")
    else:
        c.need(values.is_ip(v["IPADDR"]), "NETMODE IPADDR", "BAD_IP")
        c.need(values.is_mask(v["NETMASK"]), "NETMODE NETMASK", "BAD_NETMASK")
        c.need(values.is_ip(v["GATEWAY"]), "NETMODE GATEWAY", "BAD_GATEWAY")
        c.need(values.is_ip(v["DNS1"]), "NETMODE DNS1", "BAD_DNS_STATIC")
        if values.is_ip(v["IPADDR"]) and values.is_mask(v["NETMASK"]) and values.is_ip(v["GATEWAY"]):
            ip, mask, gateway = (values.ip_number(v[k]) for k in ("IPADDR", "NETMASK", "GATEWAY"))
            c.need(ip & mask == gateway & mask, "NETMODE IPADDR NETMASK GATEWAY", "BAD_SUBNET")
    c.need(not v["DNS2"] or values.is_ip(v["DNS2"]), "DNS2", "BAD_DNS2")


def _wifi_key(c: "Check", number: str) -> str:
    """The key typed for a network, as the 64 hex digits wpa_supplicant takes ("" = none typed, or not one)."""
    key, network = f"WIFI_PSK{number}", f"WIFI_SSID{number}"
    typed, ssid = c.given.get(key, ""), c.values[network]
    if not typed:
        return ""
    c.need(bool(ssid), f"{key} {network}", "BAD_WIFINOSSID")
    found = values.wifi_key(ssid, typed)
    c.need(found is not None, key, "BAD_WIFIPSK")
    return found or ""


def wifi(c: "Check") -> None:
    """The keys live only in the TPM or in a root-only file; none typed keeps the saved one, for the same network only.
    Wi-Fi on without an adapter is no error: a common configuration may turn it on for every device."""
    v = c.values
    c.wifi_keys = {n: key for n in values.WIFI_NETWORKS if (key := _wifi_key(c, n))}
    if v["WIFI"] == "on":
        c.need(bool(v["WIFI_SSID"]), "WIFI WIFI_SSID", "BAD_SSID")
        c.need(c.device.has_wpa, "WIFI", "BAD_NOWPA")
        if (
            v["WIFI_SECURITY"] == "psk"
            and values.WIFI_MAIN not in c.wifi_keys
            and not c.device.wifi_key(v["WIFI_SSID"])
        ):
            # set now without a key: it could never be joined. On already, its key lost with the TPM: the rest is saved
            if c.lenient and not any(c.changed(k) for k in ("WIFI", "WIFI_SSID", "WIFI_SECURITY")):
                c.lost_wifi_key = True
            else:
                c.refuse("BAD_WIFIMISSING", v["WIFI_SSID"])
    for n in values.WIFI_OTHERS:
        network = f"WIFI_SSID{n}"
        if v[network] and n not in c.wifi_keys and c.changed(network):
            c.need(bool(c.device.wifi_key(v[network])), network, "BAD_WIFIMISSING", v[network])


def enterprise(c: "Check") -> None:
    """802.1X. A missing password, certificate or CA is no error: the manager sends them later, the device says what
    lacks."""
    v = c.values
    c.need(len(files.to_bytes(c.given.get("EAP_PASSWORD", ""))) <= 256, "EAP_PASSWORD", "BAD_EAP_PASSWORD")
    used = v["DOT1X"] != "off" or (v["WIFI"] == "on" and v["WIFI_SECURITY"] != "psk")
    c.need(not used or c.device.has_wpa, "DOT1X WIFI WIFI_SECURITY", "BAD_NOWPA_8021X")


def management(c: "Check") -> None:
    v, typed = c.values, c.given.get("MGMT_PASSWORD", "")
    saved = c.device.folder_password
    c.need(len(files.to_bytes(typed)) <= 256, "MGMT_PASSWORD", "BAD_MGMT_PASSWORD")
    c.need(not typed or bool(v["MGMT_USER"]), "MGMT_PASSWORD MGMT_USER", "BAD_MGMT_NOUSER")
    if c.device.from_kiosk and saved and not typed and v["MGMT_SHARE"]:
        # the saved password never goes to a server somebody typed at the device
        same = values.share_server(v["MGMT_SHARE"]) == values.share_server(c.settings.get("MGMT_SHARE"))
        c.need(same, "MGMT_SHARE MGMT_PASSWORD", "BAD_MGMT_SHARE_NOPASSWORD")
    c.need(not v["MGMT_USER"] or bool(typed or saved), "MGMT_USER", "BAD_MGMT_NOPASSWORD")
    c.need(v["UPDATE_FROM"] != "share" or bool(v["MGMT_SHARE"]), "UPDATE_FROM MGMT_SHARE", "BAD_UPDATE_SHARE")


def web(c: "Check") -> None:
    v = c.values
    c.need(v["WEB_BUTTON"] not in ("app", "browser") or bool(v["WEB_URL"]), "WEB_BUTTON WEB_URL", "BAD_WEBURL_NEEDED")
    c.need(v["WEB_BUTTON"] != "kiosk" or bool(v["KIOSK_URL"]), "WEB_BUTTON KIOSK_URL", "BAD_KIOSKURL_NEEDED")
    c.need(v["BROWSER"] in c.device.browsers, "BROWSER", "BAD_BROWSER_ARCH")


def pin_hash(c: "Check") -> None:
    """The first format (plain SHA-256: a short PIN is found from it in seconds) only where it is already, until the
    right PIN upgrades it."""
    v = c.values[pin.KEY]
    if re.fullmatch("[0-9a-f]{64}", v) and not c.changed(pin.KEY):
        c.accept(pin.KEY)


def anonymous(c: "Check") -> None:
    """A word nobody knows must not turn the anonymous data on."""
    typed = values.lower(c.new("ANON_STATS"))
    c.need(not typed or typed in c.schema.settings["ANON_STATS"].words(), "ANON_STATS", "BAD_ANON_STATS")


RULES = (broker, address, wifi, enterprise, management, web, anonymous, pin_hash)
