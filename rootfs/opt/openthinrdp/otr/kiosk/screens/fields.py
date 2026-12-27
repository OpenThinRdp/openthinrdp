"""A field of the settings page: what it can hold (its choices) and the widget to set it."""

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import files, paths, texts
from ...browser import available
from ...settings import central
from ...settings.schema import Setting
from .. import keyboard
from .password import secret
from .style import SCALES, WIDE

if TYPE_CHECKING:
    from ..state import Kiosk

Choices = dict[str, str]  # value -> what the person reads, in the order shown

# the text of each value of settings.schema (a value without one is shown as it is), in the order shown
TEXTS = {
    "SETUP": {"domain": "SETUP_DOMAIN", "workgroup": "SETUP_WORKGROUP"},
    "TRANSPORT": {"auto": "TR_AUTO", "udp": "TR_UDP", "tcp": "TR_TCP"},
    "ANON_STATS": {"full": "STATS_FULL", "errors": "STATS_ERRORS", "off": "STATS_OFF"},
    "NETMODE": {"dhcp": "DHCP", "static": "STATIC"},
    "USB_MODE": {"auto": "USB_AUTO", "all": "USB_ALL", "disks": "USB_DISKS", "list": "USB_LIST"},
    "WEB_BUTTON": {"none": "WEB_NONE", "app": "WEB_APP", "browser": "F_BROWSER", "kiosk": "KIOSK"},
    "WIFI_SECURITY": {"psk": "WSEC_PSK", "peap": "WSEC_PEAP", "tls": "WSEC_TLS"},
    "DOT1X": {"off": "OFF", "peap": "D1X_PEAP", "tls": "D1X_TLS"},
    "MULTIMON": {"auto": "MM_ALL", "off": "MM_MAIN"},
    "DISPLAY_MAX_BPC": {"auto": "BPC_AUTO", "8": "BPC_8"},
    "VPN": {"off": "OFF", "tailscale": "ON"},
}
ONOFF = {"on": "ON", "off": "OFF"}
MANAGER_ONLY = {"VPN": ("wireguard", "openvpn")}  # set up by the manager, not at the device
PASSWORDS = {"WIFI_PSK", "EAP_PASSWORD", "MGMT_PASSWORD"}  # typed hidden, never put back; not all are in the schema
ZONES = paths.ZONES / "zone1970.tab"
MOST_SCREENS = 8  # that DISPLAY_PRIMARY can name
MOST_IN_ORDER = 4  # screens: every order of them is offered, and those of five are 120
NARROWEST = 1024  # pixels: no resolution below is offered


def _zones() -> Choices:
    """UTC and every zone of tzdata, the list timedatectl shows."""
    found = {
        line.split("\t")[2].strip()
        for line in files.lines(files.read(ZONES))
        if line.count("\t") > 1 and line[0] != "#"
    }
    return {zone: zone for zone in sorted(found | {"UTC"})}


def _numbers(kiosk: "Kiosk", most: int) -> list[str]:
    """Of the screens connected now, as each shows its own."""
    return [str(n) for n in range(1, min(len(kiosk.connected), most) + 1)]


def primaries(kiosk: "Kiosk") -> Choices:
    """The main screen, by its number."""
    return {"auto": kiosk.say.show("AUTOMATIC")} | {n: n for n in _numbers(kiosk, MOST_SCREENS)}


def _orders(kiosk: "Kiosk") -> Choices:
    """The screens from left to right."""
    numbers = _numbers(kiosk, MOST_IN_ORDER)
    orders = itertools.permutations(numbers) if len(numbers) > 1 else []
    return {"": kiosk.say.show("AUTOMATIC")} | {",".join(order): " → ".join(order) for order in orders}


def _wide(mode: str) -> bool:
    return int(mode.partition("x")[0]) >= NARROWEST


def _resolutions(kiosk: "Kiosk") -> Choices:
    """Native and the modes of the main monitor."""
    say, main = kiosk.say, next((m for m in kiosk.connected if m.primary), next(iter(kiosk.connected), None))
    native = say.show("RES_NATIVE", main.preferred) if main and main.preferred else say.show("RES_NATIVE_PLAIN")
    return {"native": native} | {mode: mode for mode in (main.modes if main else []) if _wide(mode)}


def _browsers() -> Choices:
    return {name: browser.label for name, browser in available().items()}


def _scales(kiosk: "Kiosk") -> Choices:
    widest = max((m.width for m in kiosk.connected), default=0)
    auto = kiosk.say.show("SCALE_AUTO", "200" if widest >= WIDE else "100")
    return {"auto": auto} | {scale: f"{scale}%" for scale in SCALES}


# the settings whose choices come from the device or the program, not from a list of words
MADE: dict[str, Callable[["Kiosk"], Choices]] = {
    "DISPLAY_SCALE": _scales,
    "DISPLAY_PRIMARY": primaries,
    "DISPLAY_ORDER": _orders,
    "DISPLAY_RESOLUTION": _resolutions,
    "LANGUAGE": lambda _: {code: texts.name_of(code) for code in texts.languages()},
    "KEYBOARD": lambda _: keyboard.NAMES,
    "BROWSER": lambda _: _browsers(),
}
AS_WRITTEN = ("CLOCK",)  # their values shown as the schema writes them


def _listed(setting: Setting) -> Choices:
    """The values of the schema and the key of the text of each; none = the setting has no list."""
    onoff = "off" in setting.args and any(a.startswith("on=") for a in setting.args)
    if not (texts_of := TEXTS.get(setting.key) or (ONOFF if onoff else {})):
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


def _opens_on(listed: Choices, value: str) -> str:
    """A value the list does not know (of a newer version, a monitor not connected) stays as it is and selected: the
    first entry instead would be written back by Save, and the setting changed without anybody touching it."""
    return value if value or "" in listed else next(iter(listed), "")


def chooser(listed: Choices, value: str) -> Gtk.ComboBoxText:
    made, start = Gtk.ComboBoxText(hexpand=True), _opens_on(listed, value)
    for key, text in (listed if start in listed else {**listed, start: start}).items():
        made.append(key, text)
    made.set_active_id(start)
    return made


class Suggestions(Gtk.ComboBoxText):  # type: ignore[misc]  # GTK comes without types
    """Free text, with a list that is searched while typing ("rome" finds Europe/Rome)."""

    def __init__(self, listed: Choices, value: str) -> None:
        super().__init__(has_entry=True, hexpand=True)
        self.searched = Gtk.ListStore(str)
        for text in listed:
            self.offer(text)
        completion = Gtk.EntryCompletion(model=self.searched, text_column=0, minimum_key_length=2)
        completion.set_match_func(lambda c, typed, at, _: typed.lower() in c.get_model()[at][0].lower(), None)
        self.get_child().set_completion(completion)
        self.get_child().set_text(value)

    def offer(self, text: str) -> None:
        """One more in the list."""
        self.append(text, text)
        self.searched.append([text])


@dataclass(frozen=True)
class Field:
    widget: Gtk.Widget
    now: Callable[[], str]
    first: str  # what it holds when it opens on the value of the settings


def edits(fields: Mapping[str, Field]) -> dict[str, str]:
    """The fields the person touched: they are put back when the page is drawn again."""
    return {key: now for key, made in fields.items() if (now := made.now()) != made.first}


def field(kiosk: "Kiosk", setting: Setting, value: str, typed: str | None = None) -> Field:
    """TYPED: put back in it, when the page is drawn again."""
    shown = value if typed is None else typed
    if setting.key == "TIMEZONE" or (setting.key == "BROKER" and central.setup_kind(kiosk.settings) != "domain"):
        free = Suggestions(_zones() if setting.key == "TIMEZONE" else {}, shown)
        return Field(free, free.get_child().get_text, value)
    if (listed := choices(kiosk, setting)) is not None:
        chosen = chooser(listed, shown)
        return Field(chosen, lambda: chosen.get_active_id() or "", _opens_on(listed, value))
    entry = Gtk.Entry(text=shown, hexpand=True)
    if setting.key in PASSWORDS:  # it starts empty: the password saved is never put back in it
        entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        secret(entry)
    return Field(entry, entry.get_text, value)
