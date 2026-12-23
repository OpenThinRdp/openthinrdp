"""A field of the settings page: what it can hold (its choices) and the widget to set it."""

import itertools
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import files, shell, texts
from ...settings import central
from ...settings.schema import Setting
from .. import keyboard
from .style import SCALES, WIDE
from .widgets import row

if TYPE_CHECKING:
    from ..state import Kiosk

Choices = dict[str, str]  # value -> what the person reads, in the order shown
Field = tuple[Gtk.Widget, Callable[[], str]]  # the widget, and what it holds now

# the text of a value of settings.schema (a value without one is shown as it is), in the order shown. One line each.
TEXTS = {
    "SETUP": "domain:SETUP_DOMAIN workgroup:SETUP_WORKGROUP",
    "TRANSPORT": "auto:TR_AUTO udp:TR_UDP tcp:TR_TCP",
    "ANON_STATS": "full:STATS_FULL errors:STATS_ERRORS off:STATS_OFF",
    "NETMODE": "dhcp:DHCP static:STATIC",
    "USB_MODE": "auto:USB_AUTO all:USB_ALL disks:USB_DISKS list:USB_LIST",
    "WEB_BUTTON": "none:WEB_NONE app:WEB_APP browser:F_BROWSER kiosk:KIOSK",
    "WIFI_SECURITY": "psk:WSEC_PSK peap:WSEC_PEAP tls:WSEC_TLS",
    "DOT1X": "off:OFF peap:D1X_PEAP tls:D1X_TLS",
    "MULTIMON": "auto:MM_ALL off:MM_MAIN",
    "DISPLAY_MAX_BPC": "auto:BPC_AUTO 8:BPC_8",
    "VPN": "off:OFF tailscale:ON",
}
ONOFF = "on:ON off:OFF"
MANAGER_ONLY = {"VPN": ("wireguard", "openvpn")}  # set up by the manager, not at the device
PASSWORDS = {"WIFI_PSK", "EAP_PASSWORD", "MGMT_PASSWORD"}  # typed hidden, never put back; not all are in the schema
ZONES = Path("/usr/share/zoneinfo/zone1970.tab")


def _zones() -> Choices:
    """UTC and every zone of tzdata, the list timedatectl shows."""
    found = {
        line.split("\t")[2].strip()
        for line in (files.read(ZONES) or "").splitlines()
        if line.count("\t") > 1 and line[0] != "#"
    }
    return {zone: zone for zone in sorted(found | {"UTC"})}


def screens(kiosk: "Kiosk", key: str) -> Choices:
    """The main screen by its number, or the order of the screens from left to right: of those connected now."""
    say, numbers = kiosk.say, [str(n) for n in range(1, min(len(kiosk.connected), 4) + 1)]
    if key == "DISPLAY_PRIMARY":
        return {"auto": say.show("AUTOMATIC")} | {n: n for n in numbers}
    orders = itertools.permutations(numbers) if len(numbers) > 1 else []
    return {"": say.show("AUTOMATIC")} | {",".join(order): " → ".join(order) for order in orders}


def _resolutions(kiosk: "Kiosk") -> Choices:
    """Native and the modes of the main monitor, 1024 pixels wide and more."""
    main = next(iter(sorted(kiosk.connected, key=lambda m: not m.primary)), None)
    native = (
        kiosk.say.show("RES_NATIVE", main.preferred) if main and main.preferred else kiosk.say.show("RES_NATIVE_PLAIN")
    )
    modes = [
        m for m in (main.modes if main else []) if m.partition("x")[0].isdigit() and int(m.partition("x")[0]) >= 1024
    ]
    return {"native": native} | {mode: mode for mode in modes if "i" not in mode}


def _browsers() -> Choices:
    said = shell.fields(
        "browsers",
        r'for n in $(bro_names "$(otr_arch 2>/dev/null)"); do printf "%s\0%s\0" "$n" "$(bro "$n" label)"; done',
    )
    return dict(zip(said[::2], said[1::2]))


def _scales(kiosk: "Kiosk") -> Choices:
    widest = max((m.width for m in kiosk.connected), default=0)
    auto = kiosk.say.show("SCALE_AUTO", "200" if widest >= WIDE else "100")
    return {"auto": auto} | {scale: f"{scale}%" for scale in SCALES}


# the settings whose choices come from the device or the program, not from a list of words
MADE: dict[str, Callable[["Kiosk"], Choices]] = {
    "DISPLAY_SCALE": _scales,
    "DISPLAY_PRIMARY": lambda kiosk: screens(kiosk, "DISPLAY_PRIMARY"),
    "DISPLAY_ORDER": lambda kiosk: screens(kiosk, "DISPLAY_ORDER"),
    "DISPLAY_RESOLUTION": _resolutions,
    "LANGUAGE": lambda _: {code: texts.name_of(code) for code in texts.languages()},
    "KEYBOARD": lambda _: keyboard.NAMES,
    "BROWSER": lambda _: _browsers(),
}
AS_WRITTEN = ("CLOCK",)  # their values shown as the schema writes them


def _said(setting: Setting) -> str:
    """ "value:text key" of the values a setting shows with words of their own; empty = none."""
    onoff = "off" in setting.args and any(a.startswith("on=") for a in setting.args)
    return TEXTS.get(setting.key) or (ONOFF if onoff else "")


def _listed(setting: Setting) -> Choices:
    """The values of the schema and the key of the text of each; none = the setting has no list."""
    if not (texts_of := dict(pair.split(":") for pair in _said(setting).split())):
        return {}
    hidden = ("-", *MANAGER_ONLY.get(setting.key, ()))
    values = [name for a in setting.args if (name := a.partition("=")[0]) not in hidden]
    ordered = [v for v in texts_of if v in values] + [v for v in values if v not in texts_of]
    return {value: texts_of.get(value, value) for value in ordered}


def choices(kiosk: "Kiosk", setting: Setting) -> Choices | None:
    """None = the setting is typed freely."""
    if made := MADE.get(setting.key):
        return made(kiosk)
    if setting.key in AS_WRITTEN:
        return {value: value for value in setting.args}
    if not (listed := _listed(setting)):
        return None
    return {value: kiosk.say.show(text) or text for value, text in listed.items()}


def chooser(listed: Choices, value: str) -> Gtk.ComboBoxText:
    """A value the list does not know (of a newer version, a monitor not connected) stays as it is and selected: the
    first entry instead would be written back by Save, and the setting changed without anybody touching it."""
    made = Gtk.ComboBoxText(hexpand=True)
    for key, text in listed.items():
        made.append(key, text)
    if not made.set_active_id(value):
        if value:
            made.append(value, value)
            made.set_active_id(value)
        else:
            made.set_active(0)
    return made


def suggesting(listed: Choices, value: str) -> Gtk.ComboBoxText:
    """Free text, with a list that is searched while typing ("rome" finds Europe/Rome)."""
    made, store = Gtk.ComboBoxText.new_with_entry(), Gtk.ListStore(str)
    made.set_hexpand(True)
    for text in listed:
        made.append(text, text)
        store.append([text])
    completion = Gtk.EntryCompletion(model=store, text_column=0, minimum_key_length=2)
    completion.set_match_func(lambda c, typed, at, _: typed.lower() in c.get_model()[at][0].lower(), None)
    made.get_child().set_completion(completion)
    made.get_child().set_text(value)
    return made


def field(kiosk: "Kiosk", setting: Setting, value: str) -> Field:
    if setting.key == "TIMEZONE" or (setting.key == "BROKER" and central.setup_kind(kiosk.settings) != "domain"):
        combo = suggesting(_zones() if setting.key == "TIMEZONE" else {}, value)
        return combo, combo.get_child().get_text
    listed = choices(kiosk, setting)
    if listed is not None:
        chosen = chooser(listed, value)
        return chosen, lambda: chosen.get_active_id() or ""
    entry = Gtk.Entry(text=value, hexpand=True)
    if setting.key not in PASSWORDS:
        return entry, entry.get_text
    # what is typed can be read before Save; the field starts empty, the password saved is never put back in it
    entry.set_visibility(False)
    entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    shown = Gtk.CheckButton(label=kiosk.say.show("WP_SHOW"))
    shown.connect("toggled", lambda c: entry.set_visibility(c.get_active()))
    return row(entry, shown, gap=10, hexpand=True), entry.get_text
