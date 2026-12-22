"""What goes on beside one run of FreeRDP. While it connects and while the session is open, small watchers each wait for one thing;
the first that has something to say ends the run, with who ended it (after.Hand). None = FreeRDP ended by itself."""
import asyncio
import functools
import os
import time
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from .. import client as otrd
from .. import conf, connect, redirect, shell, uevents
from ..events import event
from ..freerdp import Client, Desk, Who
from .after import Hand
from .person import Busy, Person
from .progress import Stage, Traffic

NO_DESKTOP = 150        # seconds for an attempt; a machine that starts takes one or two minutes
SILENT = 60             # seconds without a word of an open session: stuck, stopped or without its server
NO_UDP = 10             # seconds after the window for the UDP tunnel, when only UDP is allowed
NO_EVENTS = 10          # ours says which server it connects to at once
RELEASE = 15            # seconds after the window for the USB devices held for the desktop
HELD = Path("/run/openthinrdp-usb-held")        # written by usb-hold.sh
Watch = Coroutine[Any, Any, Hand | None]


async def as_root(operation: str, **fields: object) -> otrd.Answer:
    """What only root may do; a refusal is an event, never the end of the session."""
    try:
        return await asyncio.to_thread(otrd.ask, operation, **fields)
    except otrd.Refused as e:
        event(str(e))
        return otrd.Answer(code=1)


async def release_usb() -> None:
    """A release still pending must not hit the next connection."""
    if HELD.is_file() and HELD.stat().st_size:
        await as_root("usb.release")


async def first(*watchers: Watch) -> Hand | None:
    """What the first one that ends says; the others are stopped."""
    tasks = [asyncio.ensure_future(w) for w in watchers]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        return next(t for t in tasks if t in done).result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def pressed(busy: Busy, seconds: float) -> bool:
    """The button of the screen, waited for this long."""
    try:
        await asyncio.wait_for(busy.cancelled.wait(), seconds)
    except TimeoutError:
        return False
    return True


async def button(busy: Busy) -> Hand:
    await busy.cancelled.wait()
    return Hand.CANCEL


@functools.cache
def _older_package_said() -> None:
    event("FreeRDP says nothing of the session: an older package of it is installed")


def _no_events(freerdp: Client, limit: asyncio.Timeout) -> None:
    """A FreeRDP without the events says nothing: then there is no telling that the desktop came, so no time limit."""
    if freerdp.progress.server is None and freerdp.process and freerdp.process.returncode is None:
        limit.reschedule(None)
        _older_package_said()


async def to_window(freerdp: Client, busy: Busy, desk: Desk, limit: asyncio.Timeout) -> None:
    """The steps on the screen, from what FreeRDP says, until the window is there or FreeRDP ends."""
    loop = asyncio.get_running_loop()
    silent = loop.call_later(NO_EVENTS, _no_events, freerdp, limit)
    later = None
    try:
        async for progress in freerdp.events():
            if progress.stage >= Stage.WINDOW:
                busy.say(desk.texts.show("P_READY"), 100)
                return
            if progress.stage == Stage.MOVED:
                if later:
                    later.cancel()
                busy.say(desk.texts.show("P_STARTING"), 65)
            elif progress.stage == Stage.ANSWERED and not later:
                busy.say(desk.texts.show("P_AUTH"), 30)
                # still on the broker after 5 s: it prepares the machine, usually starting it
                later = loop.call_later(5, busy.say, desk.texts.show("P_VMSTART"), 45)
    finally:
        silent.cancel()
        if later:
            later.cancel()


async def opened(freerdp: Client, who: Who, desk: Desk, person: Person, settings: conf.Layers, *, udp_only: bool) -> Hand | None:
    """While the session is open."""
    return await first(_follow(freerdp, who, desk, udp_only=udp_only), _silent(freerdp, who), _clock(who), _devices(who, desk, person),
                       _leave(who, desk, settings))


def quality(traffic: Traffic, now: float) -> str:
    """The line of kiosk.quality, read by the report: samples, latency sum and most (tenths of a ms), bytes at the start and now,
    peak kbit/s, seconds, over UDP."""
    seconds = int(now - traffic.first[0]) if traffic.first else 0
    numbers = (traffic.samples, traffic.delay_total * 10, traffic.delay_most * 10, 0, traffic.received, traffic.peak, seconds, int(traffic.udp))
    return " ".join(str(n) for n in numbers) + "\n"


async def _follow(freerdp: Client, who: Who, desk: Desk, *, udp_only: bool) -> Hand | None:
    window = freerdp.progress.reached[Stage.WINDOW]
    said = False
    async for progress in freerdp.events():
        ready = progress.reached.get(Stage.DESKTOP, 0)
        if not said and ready and ready - window < 300:
            said = True
            event(f"desktop of {who.user} ready {ready - window:.1f} s after the window")
        if progress.traffic.samples:
            (desk.run / "kiosk.quality").write_text(quality(progress.traffic, progress.heard))
        if udp_only and not progress.udp and progress.heard - window >= NO_UDP:
            return Hand.NO_UDP
    return None


async def _silent(freerdp: Client, who: Who) -> Hand:
    """FreeRDP says it is alive every 5 s from its main loop: a silent one is stuck, whatever the way (a deadlock between USB and the
    channels, a socket nobody reads, a process stopped). What it was doing is kept before it is killed."""
    loop = asyncio.get_running_loop()
    while (rest := SILENT - freerdp.progress.silent(loop.time())) > 0:
        await asyncio.sleep(rest)
    assert freerdp.process
    await asyncio.to_thread(shell.call, "common", 'OTR_NO_DIAG=1 hang_report "$1"', str(freerdp.process.pid))
    event(f"watchdog: FreeRDP of {who.user} said nothing for {SILENT} s, killed (session-hang.log)")
    # the whole diagnostics a few seconds later, FreeRDP gone and its log complete
    loop.call_later(5, lambda: asyncio.ensure_future(as_root("diagnostics.collect", why="watchdog")))
    return Hand.AGAIN


async def _clock(who: Who) -> Hand:
    """Windows takes the time zone when a session opens: across daylight saving it would stay an hour off."""
    before = time.strftime("%z")
    while True:
        await asyncio.sleep(60)
        time.tzset()                    # the zone of the device as it is now
        if (now := time.strftime("%z")) != before:
            event(f"session of {who.user}: the time changed ({before} to {now}, daylight saving time), opened again so Windows shows the new time")
            return Hand.AGAIN


async def _devices(who: Who, desk: Desk, person: Person) -> Hand:
    """The USB devices held for the desktop, then the webcams: FreeRDP announces them to Windows only when it connects."""
    await asyncio.sleep(RELEASE)
    changes = uevents.Changes("usb")
    await release_usb()
    before = redirect.webcams()
    while True:
        await changes.next()
        if redirect.webcams() == before:
            continue
        person.toast(desk.texts.show("CAM_RECONNECT"), 8)
        await asyncio.sleep(3)          # a change must last
        if (now := redirect.webcams()) != before:
            event(f"session of {who.user}: webcams changed ({before} to {now}), opened again so that Windows sees them")
            return Hand.AGAIN


async def _leave(who: Who, desk: Desk, settings: conf.Layers) -> Hand:
    """Signed in with a PIN or a badge: a badge shown (it signs in next), or nobody at keyboard and mouse for SIGNIN_LOCK minutes."""
    if not who.kind:
        await asyncio.Event().wait()
    tap = desk.run / "badge.tap"
    lock = settings.get("SIGNIN_LOCK")
    idle_most = int(lock) * 60000 if lock.isdigit() and len(lock) <= 3 else 0
    seconds = 0
    while True:
        await asyncio.sleep(1)
        seconds += 1
        if tap.is_file() and tap.stat().st_size:
            os.replace(tap, desk.run / "badge.next")
            return Hand.BADGE
        if idle_most and seconds % 5 == 0:
            idle = (await connect.output("xprintidle")).strip()
            if idle.isdigit() and int(idle) >= idle_most:
                return Hand.AWAY
