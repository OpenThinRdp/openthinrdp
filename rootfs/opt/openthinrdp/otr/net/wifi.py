"""Wi-Fi: the configuration of wpa_supplicant and the networks the device keeps by itself (the page of the kiosk that
joins one: wifi_page.py)."""

import re

from .. import conf, files, paths
from ..secret import WIFI, Secret
from ..settings import values
from ..settings.device import Device
from ..shell import run
from . import eap, wireless
from .render import hexed, psk_block, wpa
from .wifi_adapter import WPA_CLI

# The networks the device keeps by itself, joined from the page while another one is the main network of the settings:
# a secret, "name in hex<TAB>key" per line, the last joined first. They are the user's: the folder never touches them
OWN = Secret("wifi-known")
KNOWN_MAX = 10
LOCK = paths.RUN / "openthinrdp-wifi.lock"
LOCK_WAIT = 180  # seconds: the TPM may be slow
KNOWN = re.compile(r"^([0-9a-f]+)\t([0-9a-f]{64})$", re.MULTILINE)


def known() -> list[tuple[str, str]]:
    return KNOWN.findall(OWN.read() or "")


def known_names() -> list[str]:
    return [bytes.fromhex(name).decode(files.ENCODING, files.ERRORS) for name, _ in known()]


def _keep_known(networks: list[tuple[str, str]]) -> bool:
    if networks:
        return OWN.keep("".join(f"{name}\t{key}\n" for name, key in networks[:KNOWN_MAX]))
    OWN.forget()
    return True


def add(ssid: str, key: str) -> bool:
    """False: not written. A list the TPM does not give back now is not written over with this one alone."""
    return not OWN.unreadable() and _keep_known([(hexed(ssid), key), *(n for n in known() if n[0] != hexed(ssid))])


def forget_known(ssid: str) -> bool:
    return not OWN.unreadable() and _keep_known([n for n in known() if n[0] != hexed(ssid)])


def configuration(
    settings: conf.Layers, keys: dict[str, str], device: Device, own: list[tuple[str, str]]
) -> tuple[list[list[str]], bool]:
    """The network blocks, and whether the main network set cannot be used (enterprise settings incomplete, no key).
    KEYS: those typed now, by the end of the key of their network (values.WIFI_NETWORKS). wpa_supplicant joins whichever
    of them is around, the strongest when more are."""
    ssid, security = settings.get("WIFI_SSID"), settings.get("WIFI_SECURITY")
    blocks, names, missing = [], {hexed(ssid)}, False
    if ssid and security in ("peap", "tls"):
        if not (missing := bool(eap.missing(settings, security))):
            head = [f"ssid={hexed(ssid)}", "key_mgmt=WPA-EAP WPA-EAP-SHA256", "ieee80211w=1"]
            blocks.append([*head, *eap.block(settings, security)])
    elif ssid:
        if key := keys.get(values.WIFI_MAIN) or device.wifi_key(ssid):
            blocks.append(psk_block(hexed(ssid), key))
        missing = not key
    others = [
        (hexed(name), keys.get(n) or device.wifi_key(name))
        for n in values.WIFI_OTHERS
        if (name := settings.get(f"WIFI_SSID{n}"))
    ]
    for name, key in [*others, *own]:
        if key and name not in names:
            names.add(name)
            blocks.append(psk_block(name, key))
    return blocks, missing


def update(keys: dict[str, str], *, force: bool = False) -> bool:
    """_update() one at a time: a slower one, made with what was there before, would end up on top."""
    with files.locked(LOCK, LOCK_WAIT) as mine:
        return mine and _update(keys, force=force)


def _update(keys: dict[str, str], *, force: bool) -> bool:
    """The file written when it changes, and wpa_supplicant told. FORCE: also when the main network is not usable or no
    network is left (the device's own just changed). False: not written."""
    settings = conf.Layers()
    blocks, missing = configuration(settings, keys, Device(), known())
    # a main network not usable yet keeps the file there is; with none the others go in: they may bring what lacks
    if not force and (not blocks or (missing and WIFI.read() is not None)):
        return True
    own_key = values.WIFI_OTHERS if settings.get("WIFI_SECURITY") in ("peap", "tls") else values.WIFI_NETWORKS
    typed = all(keys.get(n) for n in own_key if settings.get(f"WIFI_SSID{n}"))
    # written now it would lose the keys it holds, or the networks added at the device
    if OWN.unreadable() or (WIFI.unreadable() and not typed):
        return False
    country = [f"country={settings.get('WIFI_COUNTRY')}"] if settings.get("WIFI_COUNTRY") else []
    text = wpa(blocks, "ctrl_interface=/run/wpa_supplicant", *country)
    if text == WIFI.read():
        return True
    if not WIFI.keep(text):
        return False
    for nic in wireless():
        run(*WPA_CLI, nic, "reconfigure")
    return True
