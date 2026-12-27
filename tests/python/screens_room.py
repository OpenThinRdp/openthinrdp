"""What the tests of test_screens*.py share."""

import asyncio
import os
import tempfile
import unittest
from collections.abc import Callable, Coroutine, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from gi.events import GLibEventLoopPolicy
from gi.repository import Gdk, Gtk
from gtk_room import widgets
from otr import client, conf, events, hardware, net, paths, shell, texts
from otr.kiosk import state
from otr.kiosk.monitors import Monitor, Monitors
from otr.kiosk.screens import (
    settings,
)
from otr.settings import pin
from recorder import stand_in

SETTINGS = {
    "LANGUAGE": "en",
    "BROKER": "rdbroker.example.test",
    "SETUP": "domain",
    "BG_TOP": "#1b2733",
    "BG_BOTTOM": "#000000",
    "NETMODE": "dhcp",
    "TRANSPORT": "auto",
    "SCREENS_BUTTON": "on",
    "CLOCK": "24",
    "WIFI": "on",
    "KEYBOARD": "",
}


CONNECTED = [Monitor("DP-1", True, (0, 0), 640), Monitor("DP-2", False, (640, 0), 640)]


UNKNOWN: set[str] = set()


class ScreensRoom(unittest.TestCase):
    idle: float  # seconds nobody touched anything, when a test says it

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "class/net/wlan0").mkdir(parents=True)
        self.values = dict(SETTINGS)
        self.asked: list[tuple[str, dict[str, object]]] = []
        self.answers: dict[str, client.Answer] = {}
        self.said: list[str] = []
        self.held: dict[str, asyncio.Event] = {}  # operations otrd has not ended yet
        said = texts.Texts.show

        def show(these: texts.Texts, key: str, *values: str) -> str:
            if (
                key not in these.texts
                and not key.startswith(("F_", "SEC_", "H_", "Help_"))
                and key != "DHCP"
                and not key.isdigit()
            ):
                UNKNOWN.add(key)
            return said(these, key, *values)

        self.patch(
            (texts.Texts, "show", show),
            (state, "Layers", SimpleNamespace(now=self.layers)),
            (client, "request", self.request),
            (Monitors, "arrange", mock.AsyncMock(return_value=CONNECTED)),
            (state.keyboard, "use", mock.AsyncMock()),
            (paths, "KIOSK_RUN", self.folder),
            (net, "RESOLV", self.folder / "resolv.conf"),
            (net, "SYS", self.folder / "class/net"),
            (pin, "OWN", self.folder / "pin"),
            (pin, "SITE", self.folder / "pin-site"),
            (hardware, "SYS", self.folder),
            (settings, "BLUETOOTH", self.folder),
            (events, "event", self.said.append),
            (shell, "answer", mock.AsyncMock(return_value="")),
            (shell, "output", mock.Mock(return_value="")),
        )

    def patch(self, *changes: tuple[object, str, object]) -> None:
        fakes.patch_all(self, changes)

    def layers(self) -> conf.Layers:
        layers = conf.Layers(())
        layers.layers = [self.values, conf.parse(paths.DEFAULTS.read_text(encoding="utf-8"))]
        return layers

    async def request(self, operation: str, on_line: Any = None, **fields: object) -> client.Answer:
        self.asked.append((operation, fields))
        answer = self.answers.get(operation, client.Answer())
        for line in answer.lines if on_line else []:
            on_line(line)
        await asyncio.sleep(0.05)  # the answer comes later than its lines
        if operation in self.held:
            await self.held[operation].wait()
        if operation == "settings.save" and not answer.code:
            self.values.update(stand_in(fields["settings"]))
        return answer

    def fields(self, operation: str) -> dict[str, object]:
        return next(fields for name, fields in self.asked if name == operation)

    # the person

    def shown(self) -> list[Gtk.Widget]:
        return [w for top in Gtk.Window.list_toplevels() if top.get_mapped() for w in widgets(top) if w.get_mapped()]

    def _showing(self, words: str) -> Iterator[Gtk.Widget]:
        """The buttons and the texts on the screen with these words that can be used."""
        return (
            widget
            for widget in self.shown()
            if isinstance(widget, (Gtk.Button, Gtk.Label))
            and words in (widget.get_label() or "")
            and widget.is_sensitive()
        )

    async def see(self, words: str, kind: type = Gtk.Widget) -> Gtk.Widget:
        """The button or the text with these words, once it is on the screen and can be used."""
        async with asyncio.timeout(5):
            while (found := next((w for w in self._showing(words) if isinstance(w, kind)), None)) is None:
                await asyncio.sleep(0.02)
        return found

    async def press(self, words: str) -> None:
        """A button with these words, or the section of the settings with this name."""
        async with asyncio.timeout(5):
            while not self._pressed(words):
                await asyncio.sleep(0.02)

    def _pressed(self, words: str) -> bool:
        for widget in self._showing(words):
            while widget and not isinstance(widget, (Gtk.Button, Gtk.ListBoxRow)):
                widget = widget.get_parent()
            if isinstance(widget, Gtk.Button):
                widget.clicked()
                return True
            if widget:
                widget.get_parent().select_row(widget)
                return True
        return False

    def entries(self) -> list[Gtk.Entry]:
        return [w for w in self.shown() if isinstance(w, Gtk.Entry)]

    async def field(self, title: str) -> Gtk.Widget:
        """The widget beside a title of the settings page."""
        await self.see(title, Gtk.Label)
        label = next(w for w in self.shown() if isinstance(w, Gtk.Label) and w.get_label() == title)
        grid = label.get_parent()
        at = grid.child_get_property(label, "top-attach")
        return next(w for w in grid.get_children() if grid.child_get_property(w, "top-attach") == at and w is not label)

    def photograph(self, name: str) -> None:
        if folder := os.environ.get("OTR_SHOTS"):
            while Gtk.events_pending():
                Gtk.main_iteration()
            screen = Gdk.get_default_root_window()
            Gdk.pixbuf_get_from_window(screen, 0, 0, screen.get_width(), screen.get_height()).savev(
                f"{folder}/{name}.png", "png", [], []
            )

    async def shot(self, name: str) -> None:
        if os.environ.get("OTR_SHOTS"):
            await asyncio.sleep(0.3)  # drawn whole before its picture
            self.photograph(name)

    async def until(self, true: Callable[[], object]) -> None:
        """Looked at until it holds: the limit is for a screen that never gets there."""
        async with asyncio.timeout(5):
            while not true():
                await asyncio.sleep(0.02)

    def go(self, screen: Any, person: Coroutine[Any, Any, None]) -> Any:
        """What the screen SCREEN(kiosk) answers, while the person uses it."""

        async def both() -> Any:
            kept = Monitors()
            kept.connected = CONNECTED
            self.kiosk = state.Kiosk(self.layers(), kept)
            async with asyncio.timeout(30), asyncio.TaskGroup() as tasks:
                shown = tasks.create_task(screen(self.kiosk))
                tasks.create_task(person)
            return shown.result()

        try:
            return GLibEventLoopPolicy().get_event_loop().run_until_complete(both())
        finally:
            self.assertEqual(UNKNOWN, set(), "texts no language has")

    def has_an_address(self) -> None:
        """Got by DHCP: the fields show it, the settings say nothing of it."""
        self.patch(
            (net, "address", lambda nic="": "192.0.2.57/24" if nic else ""),
            (hardware, "route", lambda: ("192.0.2.1", "eth0")),
        )
