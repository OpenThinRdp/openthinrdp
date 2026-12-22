"""The kiosk: the screen of the device, from the start of X to its end. systemd starts it again whenever it ends."""
import asyncio
import collections
import sys
import time
import traceback
from pathlib import Path

from gi.events import GLibEventLoopPolicy
from gi.repository import Gio

from .. import freerdp, paths, shell
from ..conf import Layers
from ..events import event
from . import firststart, notice, xserver
from .monitors import Monitors
from .screens import update
from .signin import SignInScreen
from .state import Kiosk

SAID = paths.KIOSK_RUN / "kiosk.xfail"          # why X did not start: said once per reason, until the device restarts
FAILURES, WITHIN = 3, 60                        # that many errors in so many seconds: better a new start than a screen that flickers
# what the page of now is drawn from, beside the monitors
DRAWN_FROM = (paths.CONF, paths.SITE, paths.STATE / "central-keys", paths.STATE / "branding/splash.png", paths.STATE / "branding/logo.png",
              notice.NOTICE, notice.NEWER, paths.NEW_KIOSK)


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
            event(f"kiosk: {type(e).__name__} at {_place(e)}, back to the sign-in screen")
            failed.append(time.monotonic())
            if len(failed) == FAILURES and failed[-1] - failed[0] < WITHIN:
                raise
    event("software update: new kiosk loaded")
    sys.exit(0)


def _watch_files(kiosk: Kiosk) -> list[Gio.FileMonitor]:
    """Kept by the caller: a monitor nobody holds stops."""
    watching = [Gio.File.new_for_path(str(file)).monitor_file(Gio.FileMonitorFlags.NONE, None) for file in DRAWN_FROM]
    for monitor in watching:
        monitor.connect("changed", lambda *_: kiosk.changed.set())
    return watching


async def _video_engine(kiosk: Kiosk) -> None:
    kiosk.h264 = await freerdp.video_engine()


async def _x() -> asyncio.subprocess.Process:
    try:
        return await xserver.start()
    except (xserver.NoScreen, OSError) as e:
        said = SAID.read_text().splitlines() if SAID.is_file() else []
        if str(e) not in said:
            SAID.write_text("\n".join([*said, str(e)]) + "\n")
            event(f"screen: {e}; the kiosk tries again every {xserver.AGAIN} s (said once)")
        await asyncio.sleep(xserver.AGAIN)
        sys.exit(1)


async def main() -> None:
    server = await _x()
    SAID.unlink(missing_ok=True)
    (paths.KIOSK_RUN / "kiosk.user").unlink(missing_ok=True)       # a session that ended with the kiosk of before
    settings = Layers()
    monitors = Monitors(settings)
    kiosk = Kiosk(settings, monitors, await monitors.arrange())
    await kiosk.reload()
    kiosk.beside(_video_engine(kiosk))
    event("kiosk started")
    watching = _watch_files(kiosk)
    async with asyncio.TaskGroup() as tasks:
        for work in (xserver.window_manager(paths.HOME / "openbox-rc.xml"), shell.answer("numlockx", "on"), monitors.watch(), update.watch(kiosk), _forever(kiosk)):
            tasks.create_task(work)
        code = await server.wait()
        print(f"the X server ended (code {code}): the kiosk ends with it", file=sys.stderr)
        del watching
        sys.exit(1)


if __name__ == "__main__":
    # GTK and asyncio in one loop: asyncio.run() does not take it
    GLibEventLoopPolicy().get_event_loop().run_until_complete(main())
