"""The settings page, made from settings.schema: its sections and fields are the "#page" lines there."""

import asyncio
import ipaddress
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import client, connect, events, files, hardware, net, paths, shell, tasks, x11
from ...net import ports
from ...session import tell
from ...session.person import Button, Message, ok
from ...settings import central, schema
from ...settings.schema import Schema, Setting
from .. import diagnostics, keyboard
from . import bluetooth, pin, wifi
from .display import Page
from .fields import Field, field, PASSWORDS, Suggestions
from .style import dp
from .widgets import actions, button, label, restyle, row, scrolled, styled, titled

if TYPE_CHECKING:
    from ..state import Kiosk

TERMINAL = ("xterm", "-fa", "Monospace", "-fs", "11")
TERMINAL_MOST = 900  # seconds without keyboard and mouse: a shell behind the PIN is not left to who passes by
BLUETOOTH = Path("/sys/class/bluetooth")


def _tailscale(kiosk: "Kiosk") -> str:
    kind, _, data = files.value(paths.TAILSCALE).partition(" ")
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
        "DOT1X_STATE": await diagnostics.dot1x(),
        "TS_STATE": _tailscale(kiosk),
    }
    found, gateway = net.address(hardware.network().main), hardware.route()[0]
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
        titled(grid, at, title, widget)
        kind = shown["SETUP"].upper()
        if hint := say.show(f"H_{text}_{kind}") or say.show(f"H_{text}") or say.show(f"Help_{key}"):
            grid.attach(label(hint, "hint", chars=72, left=True), 1, at + 1, 1, 1)

    def _widget(self, setting: Setting, value: str) -> Gtk.Widget:
        """A state to read, or the field to fill in, with what was typed before the page was drawn again."""
        key = setting.key
        if key.endswith("_STATE"):
            return styled(Gtk.Entry(text=value, editable=False, can_focus=False, hexpand=True), "readonly")
        made = self.fields[key] = field(self.kiosk, setting, value, self.before.get(key))
        if key == "BROKER" and isinstance(made.widget, Suggestions):
            tasks.alone(self._found(made.widget))
        return made.widget

    async def _found(self, broker: Suggestions) -> None:
        """The computers with Remote Desktop on this network, offered once they are found."""
        own = net.address().partition("/")[0]
        for computer in await asyncio.to_thread(ports.scan, own) if own else []:
            broker.offer(computer)

    def _share_test(self, grid: Gtk.Grid, at: int) -> None:
        """The management folder tried with what is typed, before Save."""
        say, answer = self.kiosk.say, label("", "hint", chars=72, left=True)

        async def test(pressed: Gtk.Button) -> None:
            pressed.set_sensitive(False)
            answer.set_text(say.show("SHARE_TESTING"))
            typed = {
                name: self.fields[key].now()
                for name, key in (
                    ("share", "MGMT_SHARE"),
                    ("user", "MGMT_USER"),
                    ("password", "MGMT_PASSWORD"),
                    ("domain", "DOMAIN"),
                )
                if key in self.fields
            }
            with self.kiosk.display.held_open():
                said = await client.request("folder.test", pin=self.pin, **typed)
            answer.set_text(said.lines[-1] if said.lines else say.show("SHARE_TEST_FAIL"))
            pressed.set_sensitive(True)

        made = button(say.show("TestBtn"), "secondary", lambda: tasks.alone(test(made)))
        made.set_halign(Gtk.Align.START)
        made.set_margin_top(dp(10))
        grid.attach(made, 1, at, 1, 1)
        grid.attach(answer, 1, at + 1, 1, 1)

    def edits(self) -> dict[str, str]:
        """The fields the person touched: they are put back when the page is drawn again."""
        return {key: now for key, made in self.fields.items() if (now := made.now()) != made.first}

    def changes(self) -> dict[str, str]:
        """What the person changed, or what the field shows and the settings do not say."""
        settings = self.kiosk.settings
        now = {key: made.now() for key, made in self.fields.items()}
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
            now["KEYBOARD"] != self.fields["KEYBOARD"].first or now["LANGUAGE"] != self.fields["LANGUAGE"].first
        ):
            changed["KEYBOARD"] = "" if now["KEYBOARD"] == keyboard.of_language(now["LANGUAGE"]) else now["KEYBOARD"]
        return changed


async def show(kiosk: "Kiosk") -> None:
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
    page.show(
        label(say.show("SETTINGS"), "heading", left=True),
        label(status, "small", chars=140, left=True),
        body,
        said,
        buttons,
        escape="close",
    )
    return said


async def _other_page(kiosk: "Kiosk", what: str, typed: str) -> None:
    match what:
        case "wifi":
            await wifi.page(kiosk, typed)
        case "bluetooth":
            await bluetooth.page(kiosk, typed)
        case "terminal":
            await _terminal()


async def _terminal() -> None:
    """Until it is closed, or left alone."""
    events.event("settings: the terminal is opened")
    process = await asyncio.create_subprocess_exec(*TERMINAL, start_new_session=True)
    try:
        ended = await tasks.first(process.wait(), x11.untouched(TERMINAL_MOST, 1))
    finally:
        await shell.end(process)
    why = f", nobody at it for {TERMINAL_MOST // 60} min" if ended is None else ""
    events.event(f"settings: the terminal is closed{why}")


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
            what = await page.wait()
            if what == "close":
                return None
            if what != "save":
                await _other_page(kiosk, what, typed)
                return form.edits()
            broker, kind = kiosk.settings.get("BROKER"), central.setup_kind(kiosk.settings)
            changes = form.changes()
            answer = await _stored(kiosk, page, changes, typed)
            if not answer.code:
                break
            events.event(f"settings rejected: {' '.join(answer.lines)}")
            restyle(said, "\n".join([say.show("INVALID"), *answer.lines]), "result-err")
    return {} if await _saved(kiosk, changes, answer, broker, kind) else None


async def _saved(kiosk: "Kiosk", changes: dict[str, str], answer: client.Answer, broker: str, kind: str) -> bool:
    """What follows a save that was done. True = the settings page again."""
    say = kiosk.say
    events.event(f"settings saved from the dialog: {' '.join(changes)}")
    await kiosk.screens.ask(Message("ok", say.show("SAVED"), ""), seconds=2)
    # saved, with something to know: values back to their default, the Wi-Fi key no longer readable
    if notes := [line.removeprefix("NOTE: ") for line in answer.lines if line.startswith("NOTE: ")]:
        await kiosk.screens.ask(Message("warn", say.show("SAVED"), "\n".join(notes)), ok(say))
    now = central.setup_kind(kiosk.settings)
    if "SETUP" in changes and now != (kind or "workgroup"):
        events.event(f"kind of setup: {kind or 'workgroup'} -> {now}")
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
        with kiosk.screens.busy(say.show("HX_CHECK_T"), say.show("HX_CHECKING", address)):
            found = await connect.diagnose(address)
        events.event(f"connection check after saving: {found}")
        if found == "rdp-answers":
            message = Message("ok", say.show("HX_OK_T"), say.show("HX_OK", address))
            await kiosk.screens.ask(message, ok(say), seconds=5)
            return False
        match await tell.help_screen(kiosk.screens, kiosk.desk(), address, found):
            case "address":
                return True
            case "retry":
                continue
        return False
