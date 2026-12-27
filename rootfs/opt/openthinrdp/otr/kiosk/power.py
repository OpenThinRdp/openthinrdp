"""Switching off and restarting, after what must not be cut: an update, settings being put in place, a stick being
written."""

import asyncio
import os
import time

from .. import client, device, events, files, paths
from ..session.person import Message, ok
from .state import Kiosk

APPLY_MOST = 10
STICK = 4  # seconds for a stick to write what is left, the person told not to take it out
STOPPING = 60  # systemd ends the kiosk well before
REFUSED_SHOWN = 60  # seconds: the device may have nobody at it


async def off(kiosk: Kiosk, why: str, *, restart: bool = False) -> None:
    """It comes back only if the device refused."""
    what = "restart" if restart else "power off"
    events.event(f"{what} ({why})")
    kiosk.busy = True
    try:
        await _after_the_update(kiosk, what)
        end = time.monotonic() + APPLY_MOST
        while files.held(device.APPLYING) and time.monotonic() < end:
            await asyncio.sleep(0.5)
        if device.on_stick():
            with kiosk.screens.busy(kiosk.say.show("LIVE_SAVING_T"), kiosk.say.show("LIVE_SAVING")):
                await asyncio.to_thread(os.sync)
                await asyncio.sleep(STICK)
        answer = await client.request("power.restart" if restart else "power.off")
        if answer.code:
            events.event(f"{what} refused: {answer.text[:150]}")
            say = kiosk.say
            message = Message("error", say.show("POWER"), say.show("POWER_REFUSED"))
            await kiosk.screens.ask(message, ok(say), seconds=REFUSED_SHOWN)
            return
        await asyncio.sleep(STOPPING)
    finally:
        kiosk.busy = False


async def _after_the_update(kiosk: Kiosk, what: str) -> None:
    if device.updating() is None:
        return
    events.event(f"{what} waits for the software update to finish")
    # the update switches the device off by itself at its end, instead of starting the kiosk again
    files.write(paths.POWER_ASKED, "reboot\n" if what == "restart" else "poweroff\n")
    since = time.monotonic()
    text = kiosk.say.show("WAIT_UPDATE")
    with kiosk.screens.busy(kiosk.say.show("UPDATE_RUNNING"), text) as busy:
        while (done := device.still_updating(since)) is not None:
            busy.say(f"{text} ({done}%)", done)
            await asyncio.sleep(1)
    paths.POWER_ASKED.unlink(missing_ok=True)  # one that came too late is not left for the next update
