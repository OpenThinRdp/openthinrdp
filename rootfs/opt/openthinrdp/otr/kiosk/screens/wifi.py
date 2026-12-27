"""The Wi-Fi: the networks around, one chosen, its password, the result here. wifi.sh (root, through otrd) scans and
joins: a network is tried first and saved only when it joins, a wrong password leaves the Wi-Fi of before."""

import asyncio
import contextlib
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import client, hardware
from ...session.person import Button, Message, ok
from .. import network
from . import pin
from .display import Page
from .icons import Icon
from .icons import network as drawing
from .lists import refill
from .password import secret
from .style import ACCENT, dp
from .widgets import actions, button, column, label, restyle, row, scrolled, styled

if TYPE_CHECKING:
    from ..state import Kiosk

STATE_EVERY = 4  # seconds: where the device is now
NO_ADAPTER = 2  # exit code of wifi.sh scan; any other is a search that failed


def _result(lines: list[str]) -> tuple[str, list[str]]:
    """The word of the last "result" line of wifi.sh and what follows it."""
    said = (words for line in reversed(lines) if line.startswith("result ") and (words := line.split()[1:]))
    word, *more = next(said, ["error"])
    return word, more


class Wifi:
    def __init__(self, kiosk: "Kiosk", page: Page, typed: str) -> None:
        self.kiosk, self.page, self.pin, say = kiosk, page, typed, kiosk.say
        self.networks: dict[str, tuple[str, int]] = {}  # name -> security, strength in bars (0 = saved and not around)
        self.known: dict[str, str] = {}  # name -> main or extra (of the settings), personal (added here)
        self.current = ""  # the one the device is joined to
        self.chosen = ""
        self.icon, self.state = Icon(22), label("", "text", chars=80, left=True)
        self.list = Gtk.ListBox()
        self.picked = label(say.show("WP_CHOOSE"), "text", chars=80, left=True)
        self.password = secret(
            Gtk.Entry(placeholder_text=say.show("PASSWORD"), input_purpose=Gtk.InputPurpose.PASSWORD, sensitive=False)
        )
        # asks for no width of its own: it wraps at that of the card
        self.result = label("", "text", chars=1, left=True)
        self.forget = button(say.show("WP_FORGET"), "secondary", lambda: page.answer("forget"))
        self.forget.set_no_show_all(True)
        self.buttons = actions(
            page, [Button("close", say.show("CLOSE")), Button("connect", say.show("CONNECT"), main=True)]
        )
        self.connect_button = self.buttons.get_children()[1]
        head = row(label(say.show("WP_LIST"), "field", left=True), gap=10)
        head.pack_end(button(say.show("WP_REFRESH"), "secondary", lambda: page.answer("scan")), False, False, 0)
        bottom = row(self.forget)
        bottom.pack_end(self.buttons, False, False, 0)
        page.show(
            label(say.show("F_WIFI"), "heading", left=True),
            row(self.icon, self.state, gap=10),
            head,
            scrolled(self.list, min_content_height=dp(200)),
            self.picked,
            self.password,
            self.result,
            bottom,
            escape="close",
        )
        self.list.connect("row-selected", self._selected)
        self.password.connect("activate", lambda _: page.answer("connect"))

    def _selected(self, _: Gtk.ListBox, chosen: Gtk.ListBoxRow | None) -> None:
        if chosen:
            self.pick(chosen.get_name())

    async def look(self) -> None:
        """Where the device is now, on the line at the top."""
        say = self.kiosk.say
        link = await asyncio.to_thread(network.link)
        self.icon.change(*drawing(link.kind, link.bars, ACCENT))
        words = {"wifi": ("WP_ST_WIFI", link.name, link.address or "-"), "wired": ("WP_ST_WIRED", link.address or "-")}
        self.state.set_text(say.show(*words.get(link.kind, ("WP_ST_NONE",))))
        self.current = link.name

    async def watch(self) -> None:
        while True:
            await self.look()
            await asyncio.sleep(STATE_EVERY)

    def pick(self, name: str) -> None:
        """What can be done with it: join with a password, only forget it, nothing."""
        say = self.kiosk.say
        security, strength = self.networks[name]
        if name != self.chosen:  # a password typed is for the network it was typed for
            self.password.set_text("")
        self.chosen = name
        self.forget.set_visible(self.known.get(name) == "personal")
        why = self._why_not(security, strength)
        self.picked.set_text(say.show("WP_CHOSEN", name) + (f"  —  {why}" if why else ""))
        for widget in (self.password, self.connect_button):
            widget.set_sensitive(not why)
        if not why:
            self.password.grab_focus()

    def _why_not(self, security: str, strength: int) -> str:
        """Why the network cannot be joined from here; "" when it can."""
        if not strength:
            return self.kiosk.say.show("WP_AWAY")
        return "" if security == "psk" else self.kiosk.say.show(f"WP_SEC_{security.upper()}")

    def _row(self, name: str) -> Gtk.Widget:
        say, (security, strength) = self.kiosk.say, self.networks[name]
        meta = [say.show(f"WP_SEC_{security.upper()}") if strength else say.show("WP_AWAY")]
        if kind := self.known.get(name):
            meta.append(say.show(f"WP_KNOWN_{kind.upper()}"))
        if name == self.current:
            meta.append(say.show("WP_CURRENT"))
        text = column(label(name, "wifiname", left=True), label("  ·  ".join(meta), "wifimeta", left=True))
        return styled(row(Icon(22, *drawing("wifi", strength, ACCENT)), text, gap=12), "wifirow")

    def draw(self) -> None:
        """The networks found, then the saved ones not around (they can be forgotten from anywhere)."""
        for name in self.known:
            self.networks.setdefault(name, ("psk", 0))
        if self.chosen not in self.networks:
            self.chosen = ""
            self.picked.set_text(self.kiosk.say.show("WP_CHOOSE"))
            self.forget.hide()
            self.password.set_text("")
            for widget in (self.password, self.connect_button):
                widget.set_sensitive(False)
        refill(self.list, [(name, self._row(name)) for name in self.networks], self.chosen or self.current)

    async def scan(self) -> str:
        """The key of the text that says why there is no list, "" when there is one."""
        found = await client.request("wifi.scan")
        if found.code:
            return "WP_NOWIFI" if found.code == NO_ADAPTER else "WP_SCANFAIL"
        saved = await client.request("wifi.known")
        if saved.code:  # not an empty list: the saved ones would be gone from the screen, with Forget
            return "WP_SCANFAIL"
        self.known = {}
        for kind, _, name in (line.partition("\t") for line in saved.lines):
            if name:
                self.known.setdefault(name, kind)
        lines = (line.split("\t", 2) for line in found.lines)
        self.networks = {
            name: (security, network.bars(int(dbm))) for dbm, security, name in (f for f in lines if len(f) == 3)
        }
        await self.look()
        self.draw()
        return "" if self.networks else "WP_NONEFOUND"

    async def join(self) -> tuple[str, str]:
        """The text and the style of the result."""
        say, name = self.kiosk.say, self.chosen
        if not name or not self.password.get_sensitive():
            return say.show("WP_CHOOSE"), "result-err"
        word, more = await self._connected(name, self.password.get_text())
        central = "\n" + say.show("WP_CENTRAL") if "central" in more else ""
        address = more[0] if more else "-"
        if word in ("ok", "added"):
            if word == "added":  # in the list as saved, with Forget, without a new search
                self.known[name] = "personal"
            return say.show(f"WP_{word.upper()}", name, address) + central, "result-ok"
        if word == "noip":
            return say.show("WP_NOIP", name) + central, "result-err"
        if word in ("wrongkey", "invalid"):
            self.password.grab_focus()
        key = "PIN_WRONG" if word == "pin" else f"WP_{word.upper()}"
        return say.show(key, " ".join(more) if word == "saveerror" else name), "result-err"

    async def _connected(self, name: str, typed: str) -> tuple[str, list[str]]:
        """otrd asked to join, its steps shown as they come: the word of the result and what follows it."""
        say, loop = self.kiosk.say, asyncio.get_running_loop()

        def step(line: str) -> None:  # in the thread that waits for otrd
            if line.startswith("step "):
                text = say.show(f"WP_STEP_{line[5:].upper()}", name)
                loop.call_soon_threadsafe(restyle, self.result, text, "result-busy")

        restyle(self.result, say.show("WP_STEP_STOP", name), "result-busy")
        # no code: without a line "result" it is an error
        return _result((await client.request("wifi.connect", on_line=step, name=name, key=typed, pin=self.pin)).lines)

    async def drop(self) -> tuple[str, str]:
        say, name = self.kiosk.say, self.chosen
        # no code: without a line "result" it is an error
        word, _ = _result((await client.request("wifi.forget", name=name, pin=self.pin)).lines)
        if word != "forgotten":
            key = f"WP_{word.upper()}" if word in ("notpersonal", "busy") else "WP_ERROR"
            return say.show("PIN_WRONG" if word == "pin" else key), "result-err"
        self.chosen = ""
        if (why := await self.scan()) not in ("", "WP_NONEFOUND"):  # the list is that of before
            return say.show(why), "result-err"
        return say.show("WP_FORGOTTEN", name), "result-ok"

    async def work(self, what: str) -> None:
        """Nothing on the page can be touched while wifi.sh works."""
        self.page.card.set_sensitive(False)
        if what == "scan":
            restyle(self.result, self.kiosk.say.show("WP_SCANNING"), "result-busy")
            why = await self.scan()
            restyle(self.result, self.kiosk.say.show(why) if why else "", "result-err")
        else:
            restyle(self.result, *await (self.join() if what == "connect" else self.drop()))
            await self.look()
            self.draw()  # which one is joined now, and what is saved
        self.page.card.set_sensitive(True)


async def page(kiosk: "Kiosk", typed: str) -> None:
    """The page itself; TYPED: the PIN of the settings, wifi.sh checks it again before it saves."""
    say = kiosk.say
    if not hardware.network().wifi:
        await kiosk.screens.ask(Message("warn", "", say.show("WP_NOWIFI")), ok(say), seconds=8)
        return
    with Page(kiosk.display, 760, 660) as shown:
        wifi = Wifi(kiosk, shown, typed)
        watching = asyncio.create_task(wifi.watch())
        try:
            what = "scan"
            while what != "close":
                await wifi.work(what)
                what = await shown.wait()
        finally:
            watching.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watching
    await kiosk.reload()  # what it saved


async def show(kiosk: "Kiosk") -> None:
    typed = await pin.ask(kiosk)
    if typed is not None:
        await page(kiosk, typed)
