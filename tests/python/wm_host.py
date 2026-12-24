"""The window manager of the kiosk alone, in the loop and the style of the kiosk, for the tests."""

import asyncio
import sys

from gi.events import GLibEventLoopPolicy

from otr.conf import Layers
from otr.kiosk.screens import style
from otr.kiosk.wm.manager import Manager
from otr.kiosk.wm.titlebar import Bars


async def main() -> None:
    style.use(style.Look.of(Layers(), 1280), None)
    manager = Manager(Bars())
    print("ready", manager.support, flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    sys.exit(GLibEventLoopPolicy().get_event_loop().run_until_complete(main()))
