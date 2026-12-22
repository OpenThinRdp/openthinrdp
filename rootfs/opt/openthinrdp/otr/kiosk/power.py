"""Switching off and restarting, after what must not be cut: an update, settings being put in place, a stick being written."""
import asyncio
import os
import time

from .. import client, files, paths
from ..events import event
from .. import device
from .state import Kiosk

UPDATE_MOST = 900       # seconds: an update that takes longer is stuck
APPLY_MOST = 10
STICK = 4               # seconds for a stick to write what is left, the person told not to take it out
STOPPING = 60           # systemd ends the kiosk well before


async def off(kiosk: Kiosk, why: str, *, restart: bool = False) -> None:
    """It comes back only if the device refused."""
    what = "restart" if restart else "power off"
    event(f"{what} ({why})")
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
            event(f"{what} refused: {answer.text[:150]}")
            return
        await asyncio.sleep(STOPPING)
    finally:
        kiosk.busy = False


async def _after_the_update(kiosk: Kiosk, what: str) -> None:
    if device.updating() is None:
        return
    event(f"{what} waits for the software update to finish")
    # the update switches the device off by itself at its end, instead of starting the kiosk again
    (paths.KIOSK_RUN / "openthinrdp-poweroff-pending").write_text("reboot" if what == "restart" else "poweroff")
    end = time.monotonic() + UPDATE_MOST
    text = kiosk.say.show("WAIT_UPDATE")
    with kiosk.screens.busy(kiosk.say.show("UPDATE_RUNNING"), text) as busy:
        while (done := device.updating()) is not None and time.monotonic() < end:
            busy.say(f"{text} ({done}%)", done)
            await asyncio.sleep(1)
