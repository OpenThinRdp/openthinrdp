"""What the person and the computer do around the screens."""

import asyncio
import os
from typing import Any
from unittest import mock

from otr import x11
from otr.kiosk import state
from otr.kiosk.screens import display
from screens_room import ScreensRoom


def browser_on_path(room: ScreensRoom) -> None:
    """A program in the place of Chromium, the only thing not real: it says how it was started and stays until the
    person closes it (the file "close")."""
    program = room.folder / "bin/chromium"
    program.parent.mkdir()
    program.write_text(
        f'#!/bin/sh\necho "$@" >{room.folder}/opened\n'
        f"while [ ! -e {room.folder}/close ]; do sleep 0.05; done\n: >{room.folder}/closed-by-the-person\n"
    )
    program.chmod(0o755)
    environment = {"PATH": f"{program.parent}:{os.environ['PATH']}", "HOME": str(room.folder)}
    started = mock.patch.dict(os.environ, environment)
    started.start()
    room.addCleanup(started.stop)


def left_alone(room: ScreensRoom, seconds: float = 1000) -> None:
    """Nobody has touched keyboard and mouse for SECONDS; the pages look often."""
    room.idle = seconds
    for owner, name, value in ((x11, "idle", lambda: room.idle), (display, "IDLE_LOOK", 0.02)):
        patcher = mock.patch.object(owner, name, value)
        patcher.start()
        room.addCleanup(patcher.stop)


def by_itself(room: ScreensRoom, screen: Any) -> Any:
    """What SCREEN answers when nobody touches anything."""

    async def timed(kiosk: state.Kiosk) -> Any:
        async with asyncio.timeout(3):
            return await screen(kiosk)

    return room.go(timed, asyncio.sleep(0))
