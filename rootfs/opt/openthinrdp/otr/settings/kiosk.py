"""What the kiosk account may save. Its screens ask for the PIN too, but the kiosk can ask otrd for the save without
them."""

import re

from .. import conf, events
from . import central, pin
from .check import Check

WIFI_KEYS = {"WIFI_PSK", "WIFI_PSK_2", "WIFI_PSK_3", "WIFI_PSK_4"}


class Refused(Exception):
    """The key of the text that says why, and what goes into it."""


def _without_pin(key: str, settings: conf.Layers) -> bool:
    """The questions of the first start, only while the kiosk really asks them, and the Screens button when it is on."""
    new = not settings.get("BROKER")
    unset = new and not central.setup_kind(settings)
    if key in ("LANGUAGE", "KEYBOARD"):
        return unset and not central.managed() and not settings.decided("LANGUAGE")
    if key in ("DISPLAY_PRIMARY", "DISPLAY_ORDER"):
        return settings.get("SCREENS_BUTTON") == "on"
    return (key == "SETUP" and unset) or (key == "ANON_STATS" and new and not settings.decided(key))


def pin_given(given: dict[str, str], settings: conf.Layers) -> bool:
    """False = nothing in it needs the PIN. Refused without the right one."""
    keys = {k for k in given if re.fullmatch("[A-Z][A-Z0-9_]*", k)} - {"SETTINGS_PIN"}
    if keys and all(_without_pin(k, settings) for k in keys):
        return False
    match pin.check(given.get("SETTINGS_PIN", "")):
        case pin.WRONG:
            raise Refused("BAD_PIN_NEEDED")
        case pin.LOCKED:
            raise Refused("BAD_PIN_LOCKED")
    return True


def pending(check: Check, *, with_pin: bool) -> list[str]:
    """With a management folder: the keys it sets, changed here by who has the PIN. They are in use at once and kept for
    the file of this device: the manager takes them over SSH, the device never writes the folder. Refused: the keys that
    decide who controls the device, always; the others without a PIN."""
    folder = central.keys()
    if folder is None:
        return []
    fixed = check.schema.lists["fixed"]
    changed = [k for k in dict.fromkeys([*fixed, *sorted(folder)]) if _changed(check, k)]
    allowed = with_pin and bool(pin.saved(check.settings))
    locked = [k for k in changed if not allowed or k in fixed or k in WIFI_KEYS]
    if locked:
        events.event(
            f"settings from the kiosk refused: set by the management folder or kept for it ({' '.join(locked)})"
        )
        raise Refused("BAD_CENTRAL_LOCKED", " ".join(locked))
    return changed


def _changed(check: Check, key: str) -> bool:
    if key == "HOSTNAME":  # not in a settings file
        return key in check.given and check.new(key) != check.device.hostname
    return check.changed(key)
