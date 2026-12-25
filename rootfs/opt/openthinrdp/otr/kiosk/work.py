"""The work of the kiosk once X is there: sign-in and session, over and over, and what goes on beside them."""

import asyncio
import collections
import sys
import time
import traceback
from pathlib import Path

from gi.repository import Gio

from .. import device, events, freerdp, paths, shell, tasks
from ..conf import Layers
from ..session.site_scripts import script_event
from . import firststart
from .monitors import Monitors
from .screens import update
from .signin import SignInScreen
from .state import Kiosk
from .wm.manager import Manager
from .wm.titlebar import Bars

FAILURES, WITHIN = 3, 60  # that many errors in so many seconds: better a new start than a screen that flickers
# what the page of now is drawn from, beside the monitors
DRAWN_FROM = (
    paths.CONF,
    paths.SITE,
    paths.STATE / "central-keys",
    paths.STATE / "branding/splash.png",
    paths.STATE / "branding/logo.png",
    paths.NOTICE,
    paths.NEWER,
    paths.NEW_KIOSK,
)


def _place(error: BaseException) -> str:
    """Where in our code, for the event: never the words of the error, which may hold a name."""
    ours = [frame for frame in traceback.extract_tb(error.__traceback__) if str(paths.HOME) in frame.filename]
    return f"{Path(ours[-1].filename).name}:{ours[-1].lineno}" if ours else "?"


async def _forever(kiosk: Kiosk) -> None:
    """An error in one turn costs that turn, not the kiosk. Ends when an update brought a new one, never under who types
    nor during a session: the page is drawn again first (DRAWN_FROM)."""
    screen, failed = SignInScreen(kiosk), collections.deque[float](maxlen=FAILURES)
    first_start = True
    while not kiosk.replaced:
        try:
            if first_start:
                first_start = False
                await firststart.run(kiosk)
            await screen.turn()
        except Exception as e:
            traceback.print_exc()
            events.event(f"kiosk: {type(e).__name__} at {_place(e)}, back to the sign-in screen")
            failed.append(time.monotonic())
            if len(failed) == FAILURES and failed[-1] - failed[0] < WITHIN:
                raise
    events.event("software update: new kiosk loaded")
    sys.exit(0)


def _on_change(file: Path, event_set: asyncio.Event) -> Gio.FileMonitor:
    monitor = Gio.File.new_for_path(str(file)).monitor_file(Gio.FileMonitorFlags.NONE, None)
    monitor.connect("changed", lambda *_: event_set.set())
    return monitor


def _watch_files(kiosk: Kiosk) -> list[Gio.FileMonitor]:
    """Kept by the caller."""
    drawn = [_on_change(file, kiosk.changed) for file in DRAWN_FROM]
    return [*drawn, _on_change(device.UPDATE, kiosk.update_due)]


async def _video_engine(kiosk: Kiosk) -> None:
    kiosk.h264 = await freerdp.video_engine()


async def until_the_end_of(server: asyncio.subprocess.Process) -> None:
    (paths.KIOSK_RUN / paths.SESSION_USER).unlink(missing_ok=True)  # a session that ended with the kiosk of before
    await script_event("script.end", code="")  # its script of the end, if it had a script at all
    Manager(Bars())  # before the first window, and as long as this program
    settings = Layers()
    monitors = Monitors()
    await monitors.arrange(settings)
    kiosk = Kiosk(settings, monitors)
    await kiosk.reload()
    tasks.alone(_video_engine(kiosk))
    events.event("kiosk started")
    _watching = _watch_files(kiosk)  # held until the end: a monitor nobody holds stops
    async with asyncio.TaskGroup() as parts:
        for work in (
            shell.answer("numlockx", "on"),
            monitors.watch(lambda: kiosk.settings),
            update.watch(kiosk),
            _forever(kiosk),
        ):
            parts.create_task(work)
        code = await server.wait()
        print(f"the X server ended (code {code}): the kiosk ends with it", file=sys.stderr)
        sys.exit(1)
