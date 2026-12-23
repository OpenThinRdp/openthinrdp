"""The settings page, made from settings.schema: its sections and fields are the "#page" lines there."""

import asyncio
import ipaddress
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import client, connect, files, hardware, paths, shell
from ...events import event
from ...freerdp import Who
from ...session import tell
from ...session.person import Button, ok
from ...settings import central, schema
from ...settings.schema import Schema, Setting
from .. import diagnostics, keyboard
from . import bluetooth, pin, wifi
from .display import Page
from .fields import Field, field
from .style import dp
from .widgets import actions, button, label, restyle, row, scrolled

if TYPE_CHECKING:
    from ..state import Kiosk

TAILSCALE = paths.RUN / "openthinrdp-tailscale"  # the state as vpn.sh writes it: "kind data"
TERMINAL = ("xterm", "-fa", "Monospace", "-fs", "11")
BLUETOOTH = Path("/sys/class/bluetooth")
PASSWORDS = {"WIFI_PSK", "EAP_PASSWORD", "MGMT_PASSWORD"}  # not all in the schema, never shown


def _tailscale(kiosk: "Kiosk") -> str:
    kind, _, data = (files.read(TAILSCALE) or "").strip().partition(" ")
    say = kiosk.say
    if not kind:
        return ""
    if kind not in ("notinstalled", "installing", "up", "signin", "down"):
        return say.show("TS_OTHER", data)
    return say.show(f"TS_{kind.upper()}", data or say.show("TS_NOLINK"))


async def _values(kiosk: "Kiosk") -> dict[str, str]:
    """What the fields show: the settings, and where they say nothing what the device really has."""
    settings = kiosk.settings
    shown = {
        "HOSTNAME": kiosk.device,
        "SETUP": central.setup_kind(settings) or "workgroup",
        "KEYBOARD": keyboard.wanted(settings),
        "DOT1X_STATE": (await shell.answer(paths.HOME / "dot1x.sh", "status")).strip(),
        "TS_STATE": _tailscale(kiosk),
    }
    found, gateway = hardware.address(hardware.network().main), hardware.route()[0]
    if settings.get("NETMODE") != "static" and found:
        address = ipaddress.ip_interface(found)
        shown |= {"IPADDR": str(address.ip), "NETMASK": str(address.netmask)} | (
            {"GATEWAY": gateway} if gateway else {}
        )
    return shown


class Form:
    """The fields of the page, by section."""

    def __init__(
        self, kiosk: "Kiosk", pages: Schema, shown: dict[str, str], edits: dict[str, str], pin_typed: str
    ) -> None:
        self.kiosk, self.pin, self.before = kiosk, pin_typed, edits
        self.fields: dict[str, Field] = {}
        self.first: dict[str, str] = {}  # what each held when the page opened
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True)
        kind = shown["SETUP"]
        for section, items in pages.pages.items():
            wanted = [item.partition("@") for item in items]
            here = [name for name, _, only in wanted if only in ("", kind)]
            if here:
                grid = self._section(here, pages, shown)
                self.stack.add_titled(scrolled(grid), section, kiosk.say.show(section))

    def _section(self, items: list[str], pages: Schema, shown: dict[str, str]) -> Gtk.Grid:
        grid = Gtk.Grid(
            column_spacing=dp(22),
            row_spacing=dp(4),
            margin_start=dp(22),
            margin_end=dp(14),
            margin_top=dp(4),
            margin_bottom=dp(10),
        )
        for item in items:
            key, _, text = item.partition("=")
            self._add(grid, pages.settings.get(key) or Setting(key, "text"), text or key, shown)
        return grid

    def _add(self, grid: Gtk.Grid, setting: Setting, text: str, shown: dict[str, str]) -> None:
        say, key, at = self.kiosk.say, setting.key, len(grid.get_children())
        if key == "SHARE_TEST":
            self._share_test(grid, at)
            return
        widget = self._widget(setting, "" if key in PASSWORDS else shown.get(key, self.kiosk.settings.get(key)))
        name = say.show(f"F_{text}") or say.show(f"SEC_{text}") or say.show(f"Label_{key}")
        title = label(name, "field", chars=28, left=True)
        title.set_size_request(dp(230), -1)
        for part in (title, widget):
            part.set_margin_top(dp(10))
        widget.set_valign(Gtk.Align.CENTER)
        grid.attach(title, 0, at, 1, 1)
        grid.attach(widget, 1, at, 1, 1)
        kind = shown["SETUP"].upper()
        if hint := say.show(f"H_{text}_{kind}") or say.show(f"H_{text}") or say.show(f"Help_{key}"):
            grid.attach(label(hint, "hint", chars=72, left=True), 1, at + 1, 1, 1)

    def _widget(self, setting: Setting, value: str) -> Gtk.Widget:
        """A state to read, or the field to fill in, with what was typed before the page was drawn again."""
        key = setting.key
        if key.endswith("_STATE"):
            entry = Gtk.Entry(text=value, editable=False, can_focus=False, hexpand=True)
            entry.get_style_context().add_class("readonly")
            return entry
        made = field(self.kiosk, setting, value)
        self.first[key] = made[1]()
        self.fields[key] = field(self.kiosk, setting, self.before[key]) if key in self.before else made
        widget = self.fields[key][0]
        if key == "BROKER" and isinstance(widget, Gtk.ComboBoxText):
            self.kiosk.beside(self._found(widget))
        return widget

    async def _found(self, combo: Gtk.ComboBoxText) -> None:
        """The computers with Remote Desktop on this network, offered once they are found."""
        said = await asyncio.to_thread(shell.call, "common netif", "rdp_scan")
        for computer in said.stdout.decode().strip().split("|"):
            if computer:
                combo.append(computer, computer)
                combo.get_child().get_completion().get_model().append([computer])

    def _share_test(self, grid: Gtk.Grid, at: int) -> None:
        """The management folder tried with what is typed, before Save."""
        say, answer = self.kiosk.say, label("", "hint", chars=72, left=True)

        async def test(pressed: Gtk.Button) -> None:
            pressed.set_sensitive(False)
            answer.set_text(say.show("SHARE_TESTING"))
            typed = {
                name: self.fields[key][1]()
                for name, key in (
                    ("share", "MGMT_SHARE"),
                    ("user", "MGMT_USER"),
                    ("password", "MGMT_PASSWORD"),
                    ("domain", "DOMAIN"),
                )
                if key in self.fields
            }
            said = await client.request("folder.test", pin=self.pin, **typed)
            answer.set_text(said.lines[-1] if said.lines else "")
            pressed.set_sensitive(True)

        made = button(say.show("TestBtn"), "secondary", lambda: self.kiosk.beside(test(made)))
        made.set_halign(Gtk.Align.START)
        made.set_margin_top(dp(10))
        grid.attach(made, 1, at, 1, 1)
        grid.attach(answer, 1, at + 1, 1, 1)

    def edits(self) -> dict[str, str]:
        """The fields the person touched: they are put back when the page is drawn again."""
        return {key: now for key, (_, get) in self.fields.items() if (now := get()) != self.first[key]}

    def changes(self) -> dict[str, str]:
        """What the person changed, or what the field shows and the settings do not say."""
        settings = self.kiosk.settings
        now = {key: get() for key, (_, get) in self.fields.items()}
        stored = {key: self.kiosk.device if key == "HOSTNAME" else settings.get(key) for key in now}
        changed = {
            key: value
            for key, value in now.items()
            if key not in PASSWORDS and key != "KEYBOARD" and value != stored[key]
        }
        changed |= {key: now[key] for key in PASSWORDS if now.get(key)}
        # the keyboard only when it, or the language, was changed here: empty when it is the language's own, so it goes
        # on following the language; else the one the field shows, so changing the language never changes the keys under
        # the fingers
        if "KEYBOARD" in now and (
            now["KEYBOARD"] != self.first["KEYBOARD"] or now["LANGUAGE"] != self.first["LANGUAGE"]
        ):
            changed["KEYBOARD"] = "" if now["KEYBOARD"] == keyboard.of_language(now["LANGUAGE"]) else now["KEYBOARD"]
        return changed


async def open(kiosk: "Kiosk") -> None:
    """Drawn again, with what was typed, after the terminal and the pages of the Wi-Fi and of Bluetooth; and when the
    kind of setup changes."""
    typed = await pin.ask(kiosk)
    edits: dict[str, str] | None = {}
    while typed is not None and edits is not None:
        edits = await _page(kiosk, typed, edits)


async def _laid_out(kiosk: "Kiosk", page: Page, form: Form) -> Gtk.Label:
    """The sections beside their fields, the status on top, the buttons below; the label where a refusal is said."""
    say = kiosk.say
    bar = [Button("terminal", say.show("TERMINAL"))]
    if hardware.network().wifi:
        bar.append(Button("wifi", say.show("WIFI_PAGE")))
    if any(BLUETOOTH.glob("hci*")):
        bar.append(Button("bluetooth", say.show("BT_PAGE")))
    sidebar = Gtk.StackSidebar(stack=form.stack)
    sidebar.set_size_request(dp(210), -1)
    body = row(sidebar, form.stack, vexpand=True)
    said = label("", "text", chars=100, left=True)
    buttons = row(actions(page, bar), gap=10)
    closing = [Button("close", say.show("CLOSE")), Button("save", say.show("SAVE"), main=True)]
    buttons.pack_end(actions(page, closing), False, False, 0)
    page.card.set_spacing(dp(14))
    status = await diagnostics.status(kiosk)
    for widget in (
        label(say.show("SETTINGS"), "heading", left=True),
        label(status, "small", chars=140, left=True),
        body,
        said,
        buttons,
    ):
        page.card.add(widget)
    page.escape("close")
    page.body.show_all()
    return said


async def _other_page(kiosk: "Kiosk", what: str, typed: str) -> None:
    match what:
        case "wifi":
            await wifi.page(kiosk, typed)
        case "bluetooth":
            await bluetooth.page(kiosk, typed)
        case "terminal":
            event("settings: the terminal is opened")
            await (await asyncio.create_subprocess_exec(*TERMINAL)).wait()
            event("settings: the terminal is closed")


async def _stored(kiosk: "Kiosk", page: Page, changes: dict[str, str], typed: str) -> client.Answer:
    page.card.set_sensitive(False)
    pin_too = {"SETTINGS_PIN": typed} if typed else {}
    answer = await kiosk.save(**changes, **pin_too) if changes else client.Answer()  # otrd takes no empty save
    page.card.set_sensitive(True)
    return answer


async def _page(kiosk: "Kiosk", typed: str, edits: dict[str, str]) -> dict[str, str] | None:
    """The edits not saved, for the page to be drawn again with them; None = done."""
    say = kiosk.say
    with Page(kiosk.display, 1060, 720) as page:
        form = Form(kiosk, schema.load(), await _values(kiosk), edits, typed)
        said = await _laid_out(kiosk, page, form)
        while True:
            match what := await page.wait():
                case "close":
                    return None
                case "wifi" | "bluetooth" | "terminal":
                    await _other_page(kiosk, what, typed)
                    return form.edits()
            broker, kind = kiosk.settings.get("BROKER"), central.setup_kind(kiosk.settings)
            changes = form.changes()
            answer = await _stored(kiosk, page, changes, typed)
            if not answer.code:
                break
            event(f"settings rejected: {' '.join(answer.lines)}")
            restyle(said, "\n".join([say.show("INVALID"), *answer.lines]), "result-err")
    return {} if await _saved(kiosk, changes, answer, broker, kind) else None


async def _saved(kiosk: "Kiosk", changes: dict[str, str], answer: client.Answer, broker: str, kind: str) -> bool:
    """What follows a save that was done. True = the settings page again."""
    say = kiosk.say
    event(f"settings saved from the dialog: {' '.join(changes)}")
    await kiosk.screens.ask("ok", say.show("SAVED"), "", seconds=2)
    # saved, with something to know: values back to their default, the Wi-Fi key no longer readable
    if notes := [line.removeprefix("NOTE: ") for line in answer.lines if line.startswith("NOTE: ")]:
        await kiosk.screens.ask("warn", say.show("SAVED"), "\n".join(notes), ok(say))
    now = central.setup_kind(kiosk.settings)
    if "SETUP" in changes and now != (kind or "workgroup"):
        event(f"kind of setup: {kind or 'workgroup'} -> {now}")
        return True  # the fields of the other kind
    if changes.get("REMEMBER_PASSWORD") == "off":
        await client.request("password.forget")
    # one PC: a new address is checked at once, so a wrong one or Remote Desktop off is said now and not at the first
    # sign-in
    address = kiosk.settings.get("BROKER")
    return now == "workgroup" and address not in ("", broker) and await _check(kiosk, address)


async def _check(kiosk: "Kiosk", address: str) -> bool:
    """True = back to the settings, to change the address."""
    say = kiosk.say
    while True:
        found = await connect.diagnose(address)
        event(f"connection check after saving: {found}")
        if found == "rdp-answers":
            await kiosk.screens.ask("ok", say.show("HX_OK_T"), say.show("HX_OK", address), ok(say), seconds=5)
            return False
        match await tell.help_screen(kiosk.screens, kiosk.desk(), Who("", "", address), found):
            case "address":
                return True
            case "retry":
                continue
        return False
