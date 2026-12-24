"""Wi-Fi: the configuration of wpa_supplicant and the networks the device keeps by itself (the page of the kiosk that
joins one: wifi_page.py)."""

import re

from .. import conf, files
from ..settings.device import Device
from ..settings import values
from . import eap, forget_secret, run, secret_path, store_secret, wireless
from .render import Get, hexed, psk_block, wpa
from .wifi_adapter import WPA_CLI

# The networks the device keeps by itself, joined from the page while another one is the main network of the settings:
# a secret, "name in hex<TAB>key" per line, the last joined first. They are the user's: the folder never touches them
KNOWN_MAX = 10
KNOWN = re.compile(r"^([0-9a-f]+)\t([0-9a-f]{64})$", re.MULTILINE)


def known() -> list[tuple[str, str]]:
    return KNOWN.findall(files.read(secret_path("wifi-known")) or "")


def known_names() -> list[str]:
    return [bytes.fromhex(name).decode(files.ENCODING, files.ERRORS) for name, _ in known()]


def _keep_known(networks: list[tuple[str, str]]) -> None:
    if networks:
        store_secret("wifi-known", "".join(f"{name}\t{key}\n" for name, key in networks[:KNOWN_MAX]))
    else:
        forget_secret("wifi-known")


def add(ssid: str, key: str) -> None:
    _keep_known([(hexed(ssid), key), *(n for n in known() if n[0] != hexed(ssid))])


def forget_known(ssid: str) -> None:
    _keep_known([n for n in known() if n[0] != hexed(ssid)])


def configuration(
    get: Get, keys: dict[str, str], device: Device, own: list[tuple[str, str]]
) -> tuple[list[list[str]], bool]:
    """The network blocks, and whether the main network set cannot be used (enterprise settings incomplete, no key).
    KEYS: those typed now, by the end of the key of their network (values.WIFI_NETWORKS). wpa_supplicant joins whichever
    of them is around, the strongest when more are."""
    ssid, security = get("WIFI_SSID"), get("WIFI_SECURITY")
    blocks, names, missing = [], {hexed(ssid)}, False
    if ssid and security in ("peap", "tls"):
        if not (missing := bool(eap.missing(get, security))):
            blocks.append(
                [f'ssid="{ssid}"', "key_mgmt=WPA-EAP WPA-EAP-SHA256", "ieee80211w=1", *eap.block(get, security)]
            )
    elif ssid:
        if key := keys.get(values.WIFI_MAIN) or device.wifi_key(ssid):
            blocks.append(psk_block(f'"{ssid}"', key))
        missing = not key
    others = [
        (hexed(name), keys.get(n) or device.wifi_key(name))
        for n in values.WIFI_OTHERS
        if (name := get(f"WIFI_SSID{n}"))
    ]
    for name, key in [*others, *own]:
        if key and name not in names:
            names.add(name)
            blocks.append(psk_block(name, key))
    return blocks, missing


def update(keys: dict[str, str], *, force: bool = False) -> bool:
    """The file written when it changes, and wpa_supplicant told. FORCE: also when the main network is not usable or no
    network is left (the device's own just changed). False: not written."""
    get = conf.Layers().get
    blocks, missing = configuration(get, keys, Device(), known())
    if not force and (missing or not blocks):
        return True
    country = [f"country={get('WIFI_COUNTRY')}"] if get("WIFI_COUNTRY") else []
    text = wpa(blocks, "ctrl_interface=/run/wpa_supplicant", *country)
    if text == files.read(secret_path("wifi.conf")):
        return True
    if not store_secret("wifi.conf", text):
        return False
    for nic in wireless():
        run(*WPA_CLI, nic, "reconfigure")
    return True
