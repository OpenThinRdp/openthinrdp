"""run remote_screen.serve: what the unit of the remote screen runs. When it ends systemd stops all that it started,
then runs "run remote_screen.serve over"."""

import asyncio
import shutil
import sys

from .. import asking, conf, events, paths, tasks, texts
from . import FOLDER, ON, PASSWORD, VNC


async def _run(command: list[str]) -> None:
    await (await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.DEVNULL)).wait()


async def _notice() -> None:
    """The notice and the blue frame around the screens, again after the X session restarts: never missing while someone
    watches."""
    say = texts.Texts(conf.for_words().get("LANGUAGE"))
    words = (f"--text={say.show('REMOTE_SCREEN_ON')}", f"--t-hide={say.show('REMOTE_HIDE')}")
    while True:
        await _run(asking.screen("toast", *words, f"--while-file={ON}"))
        await asyncio.sleep(2)


async def serve() -> None:
    """Until x11vnc or the bridge ends. As the account of the X session: as root the X server refuses its shared memory
    (BadAccess on MIT-SHM). -forever: the viewer may come back; -shared: the person keeps mouse and keyboard."""
    ON.touch()
    events.event("remote screen: started by an administrator over SSH (stops by itself after 2 hours)")
    where = ("-localhost", "-rfbport", str(VNC), "-passwdfile", str(PASSWORD))
    screen = [*asking.AS_KIOSK, "x11vnc", *where, "-forever", "-shared", "-noxdamage", "-quiet"]
    bridge = [*asking.AS_KIOSK, str(paths.HOME / "run"), "remote_screen.bridge"]
    await tasks.first(_run(screen), _run(bridge), _notice())


def over() -> None:
    ON.unlink(missing_ok=True)
    shutil.rmtree(FOLDER, ignore_errors=True)
    events.event("remote screen: stopped")


if __name__ == "__main__":
    over() if sys.argv[1:] == ["over"] else asyncio.run(serve())
