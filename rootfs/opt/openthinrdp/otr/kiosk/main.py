"""The kiosk: the screen of the device, from the start of X to its end. systemd starts it again whenever it ends."""

import asyncio
import sys

from gi.events import GLibEventLoopPolicy

from .. import events, files, paths
from . import xserver

FAILURES_SAID = paths.KIOSK_RUN / "kiosk.xfail"  # why X did not start: said once per reason, until the device restarts


async def _server_or_leave() -> asyncio.subprocess.Process:
    try:
        return await xserver.start()
    except (xserver.NoScreen, OSError) as e:
        said = files.lines(FAILURES_SAID.read_text()) if FAILURES_SAID.is_file() else []
        if str(e) not in said:
            FAILURES_SAID.write_text("\n".join([*said, str(e)]) + "\n")
            events.event(f"screen: {e}; the kiosk tries again every {xserver.AGAIN} s (said once)")
        await asyncio.sleep(xserver.AGAIN)
        sys.exit(1)


async def main() -> None:
    server = await _server_or_leave()
    FAILURES_SAID.unlink(missing_ok=True)
    from .work import until_the_end_of  # GTK looks for the screen when it is imported, and never again

    await until_the_end_of(server)


if __name__ == "__main__":
    # GTK and asyncio in one loop: asyncio.run() does not take it
    GLibEventLoopPolicy().get_event_loop().run_until_complete(main())
