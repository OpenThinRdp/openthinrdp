"""What every part of the kiosk works with: the settings as they are now, their texts, the screens."""

import asyncio
import os
from collections.abc import Iterator
from contextlib import contextmanager

from .. import client, paths
from ..conf import Layers
from ..freerdp import Desk
from ..session.run import Kept
from ..texts import Texts
from . import keyboard
from .badge import Readers
from .monitors import Monitor, Monitors, same_picture
from .pointer import Pointer
from .screens import usb_corner
from .screens.display import Display
from .screens.message import Screens
from .screens.style import Look


class Kiosk:
    def __init__(self, settings: Layers, monitors: Monitors) -> None:
        self.settings, self.monitors = settings, monitors
        self.say = Texts(settings.get("LANGUAGE"))
        self.display = Display(self._look())
        self.screens = Screens(self.display)
        self.pointer = Pointer()
        self.badges: asyncio.Queue[str] = asyncio.Queue()  # shown to the readers
        self.kept = Kept()  # what the sessions leave to the next ones
        self.update_due = asyncio.Event()  # an update may have begun, or the screen is free for its notice
        self._busy = False
        self.browsing = False  # a web page is open: the screen is not switched off under it
        self.layout = ""
        self.h264 = False  # the processor encodes the picture of the webcam (work.py asks once)
        self.readers_asked = ("", "")  # SIGNIN and BADGE_READER of the readers of now
        self.reading: asyncio.Task[None] | None = None
        self.closed: set[str] = set()  # the notices read, until the kiosk starts again
        self.installed = self._mark()

    @property
    def connected(self) -> list[Monitor]:
        return self.monitors.connected

    @property
    def busy(self) -> bool:
        """A session, or the device about to switch off: nothing comes above it."""
        return self._busy

    @busy.setter
    def busy(self, value: bool) -> None:
        self._busy = value
        if not value:
            self.update_due.set()

    def _look(self) -> Look:
        return Look.of(self.settings, max((m.width for m in self.connected), default=0))

    @property
    def changed(self) -> asyncio.Event:
        """What the page of now was drawn from is no longer so."""
        return self.display.changed

    @staticmethod
    def _mark() -> int:
        return paths.NEW_KIOSK.stat().st_mtime_ns if paths.NEW_KIOSK.exists() else 0

    @property
    def replaced(self) -> bool:
        """An update has installed a new kiosk: this one ends as soon as nobody needs it."""
        return self._mark() != self.installed

    @property
    def device(self) -> str:
        return os.uname().nodename

    async def reload(self) -> None:
        self.changed.clear()  # before reading: a change that comes meanwhile is for the next turn
        self.settings = Layers.now()
        await self.monitors.arrange(self.settings)
        self.say = Texts(self.settings.get("LANGUAGE"))
        if (look := self._look()) != self.display.look:
            self.display.use(look)
        if (layout := keyboard.wanted(self.settings)) != self.layout and await keyboard.use(layout):
            self.layout = layout
        self._take_badges()

    def _take_badges(self) -> None:
        """The readers the settings ask for."""
        way, reader = asked = self.settings.get("SIGNIN"), self.settings.get("BADGE_READER")
        if asked == self.readers_asked:
            return
        self.readers_asked = asked
        if self.reading:
            self.reading.cancel()
        wanted = way in ("badge", "badge-pin")
        self.reading = asyncio.create_task(Readers(reader, self.badges).watch()) if wanted else None

    async def save(self, **settings: str) -> client.Answer:
        """The settings changed, with those that depend on them. Code 0 = they are saved; else the lines say why not."""
        answer = await client.request("settings.save", settings=settings, heal="yes")
        await self.reload()
        return answer

    def desk(self) -> Desk:
        """The device as a session sees it."""
        return Desk(
            self.say,
            paths.KIOSK_RUN,
            scale=round(self.display.look.scale * 100),
            monitors=len([m for m in self.connected if m.place]),
            apart=not same_picture(self.connected),
            h264=self.h264,
            badges=self.badges,
            window=self._under_the_session,
        )

    @contextmanager
    def _under_the_session(self) -> Iterator[None]:
        above = asyncio.create_task(usb_corner.over_session(self))
        try:
            with self.pointer.shown():
                yield
        finally:
            above.cancel()
