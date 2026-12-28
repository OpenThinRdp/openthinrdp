"""What the tests of test_signin*.py share."""

import asyncio
import unittest
from collections.abc import Callable, Coroutine
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
import places
from fakes import layers
from gi.events import GLibEventLoopPolicy
from gi.repository import Gtk
from gtk_room import widgets
from otr import client, conf
from otr.freerdp import Who
from otr.kiosk import offer, signin, state
from otr.kiosk.monitors import Monitor, Monitors
from otr.session.run import Result

SETTINGS = {
    "LANGUAGE": "en",
    "BROKER": "rdbroker.example.test",
    "SETUP": "domain",
    "SHUTDOWN_SECS": "10",
    "BG_TOP": "#1b2733",
    "BG_BOTTOM": "#000000",
}


SCREEN = [Monitor("DP-1", True, (0, 0), 1280)]


class SignInRoom(unittest.TestCase):
    def setUp(self) -> None:
        self.run_folder = places.folder_of(self)
        self.values = dict(SETTINGS)
        self.sessions: list[Who] = []
        self.results: list[Result] = []
        self.busy: list[bool] = []
        self.asked: list[str] = []
        self.said: list[str] = []
        self.answers: dict[str, client.Answer] = {}
        fakes.patch_all(
            self,
            (
                (signin, "READY", self.run_folder / "ready"),
                (signin.paths, "KIOSK_RUN", self.run_folder),
                (state, "Layers", SimpleNamespace(now=self.layers)),
                (signin.events, "event", self.said.append),
                (client, "request", self.request),
                (signin.run, "session", self.session),
                (Monitors, "arrange", mock.AsyncMock(return_value=SCREEN)),
                (state.keyboard, "use", mock.AsyncMock()),
                (signin.power, "STOPPING", 0),
                (offer.licensing, "state", lambda: "yes"),  # a licence in force
                (offer.licensing, "days_to_warn", lambda: 0),
            ),
        )

    def layers(self) -> conf.Layers:
        return layers(**self.values)

    async def request(self, operation: str, **_: object) -> client.Answer:
        self.asked.append(operation)
        return self.answers.get(operation, client.Answer())

    async def session(self, who: Who, *_: object) -> Result:
        self.sessions.append(who)
        self.busy.append(self.kiosk.busy)
        return self.results.pop(0)

    # the person

    def shown(self) -> list[Gtk.Widget]:
        return [w for w in widgets(self.kiosk.display.windows[0]) if w.get_mapped()]

    async def see(self, text: str) -> Gtk.Widget:
        """The button or the text with these words, once it is on the screen."""
        async with asyncio.timeout(5):
            while (found := self._labelled(text)) is None:
                await asyncio.sleep(0.02)
        return found

    def _labelled(self, text: str) -> Gtk.Widget | None:
        buttons = (widget for widget in self.shown() if isinstance(widget, (Gtk.Button, Gtk.Label)))
        return next((widget for widget in buttons if text in (widget.get_label() or "")), None)

    async def press(self, text: str) -> None:
        widget = await self.see(text)
        while not isinstance(widget, Gtk.Button):
            widget = widget.get_parent()
        widget.clicked()

    async def until(self, true: Callable[[], object]) -> None:
        """Looked at until it holds: the limit is for a screen that never gets there."""
        async with asyncio.timeout(5):
            while not true():
                await asyncio.sleep(0.02)

    async def type(self, user: str, secret: str) -> None:
        await self.see("Sign in")
        entries = [w for w in self.shown() if isinstance(w, Gtk.Entry)]
        entries[0].set_text(user)
        entries[-1].set_text(secret)
        await self.press("Sign in")

    def go(self, *turns: Coroutine[Any, Any, None], times: int = 1) -> None:
        """TIMES turns of the kiosk, while the person does the rest."""

        async def both() -> None:
            async with asyncio.timeout(20), asyncio.TaskGroup() as tasks:
                tasks.create_task(kiosk())
                for turn in turns:
                    tasks.create_task(turn)

        async def kiosk() -> None:
            for _ in range(times):
                await self.screen.turn()

        async def start() -> None:
            kept = Monitors()
            kept.connected = SCREEN
            self.kiosk = state.Kiosk(self.layers(), kept)
            self.screen = signin.SignInScreen(self.kiosk)
            await both()

        GLibEventLoopPolicy().get_event_loop().run_until_complete(start())

    def badge(self) -> None:
        self.values |= {"SIGNIN": "badge", "SIGNIN_DESKTOP": "personal"}
        fakes.patch_all(self, [(offer, "way", lambda _: offer.Way.BADGE)])

    def entries(self) -> list[Gtk.Entry]:
        return [w for w in self.shown() if isinstance(w, Gtk.Entry)]

    async def written(self, was: Gtk.Entry) -> None:
        """A file the page is drawn from was written: WAS is waited to go, a field of the page drawn anew."""
        self.kiosk.changed.set()
        await self.until(lambda: self.entries() and self.entries()[-1] != was)
