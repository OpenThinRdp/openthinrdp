"""What the kiosk account may save. Its screens ask for the PIN too, but the kiosk can ask otrd for the save without
them."""

import re

from .. import conf, events
from . import central, pin, values
from .check import Check
from .schema import Schema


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
    if why := pin.check(given.get("SETTINGS_PIN", ""), "settings page").value:
        raise Refused(why)
    return True


def scripts_locked(check: Check) -> None:
    """The scripts may run as root: which one runs is never the kiosk's to choose, with the PIN or without."""
    if changed := [k for k in ("SCRIPT_START", "SCRIPT_SESSION", "SCRIPT_END") if check.changed(k)]:
        events.event(f"settings from the kiosk refused: the scripts are the administrator's ({' '.join(changed)})")
        raise Refused("BAD_SCRIPT_LOCKED", " ".join(changed))


def forbidden(schema: Schema) -> set[str]:
    """Never changed at the device over a management folder, PIN or not: who controls the device, and the Wi-Fi keys."""
    return {*schema.lists["fixed"], *values.WIFI_KEYS}


def pending(check: Check, *, with_pin: bool) -> list[str]:
    """With a management folder: the keys it sets, changed here by who has the PIN. They are in use at once and kept for
    the file of this device: the manager takes them over SSH, the device never writes the folder. Refused: the keys that
    decide who controls the device, always; the others without a PIN."""
    if unread := central.unread():  # which keys the folder sets is not known now: nothing changes from the kiosk
        events.event(f"settings from the kiosk refused: {unread} of the management folder cannot be read now")
        raise Refused("BAD_CENTRAL_LOCKED", unread)
    folder = central.keys()
    if folder is None:
        return []
    fixed = check.schema.lists["fixed"]
    changed = [k for k in dict.fromkeys([*fixed, *sorted(folder)]) if check.changed(k)]
    allowed = with_pin and bool(pin.saved(check.settings))
    locked = [k for k in changed if not allowed or k in forbidden(check.schema)]
    if locked:
        events.event(
            f"settings from the kiosk refused: set by the management folder or kept for it ({' '.join(locked)})"
        )
        raise Refused("BAD_CENTRAL_LOCKED", " ".join(locked))
    return changed
