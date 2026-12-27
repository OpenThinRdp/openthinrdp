"""What goes on beside one run of FreeRDP. While it connects and while the session is open, small watchers each wait for
one thing; the first that has something to say ends the run, with who ended it (after.Hand). None = FreeRDP ended by
itself."""

import asyncio
import time
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from .. import client, conf, connect, events, paths, tasks, x11
from ..freerdp import Client, Desk, Who
from ..net import ports
from ..settings import central, values
from ..tasks import alone, first
from . import hang
from .after import Hand
from .person import Busy
from .progress import End, Stage, Traffic
from .waits import Timed

NO_DESKTOP = 150  # seconds for an attempt; a machine that starts takes one or two minutes
PREPARING = 300  # seconds for an attempt whose broker keeps saying it works
# the status of the broker ([MS-RDPBCGR] 2.2.5.2) -> what it is doing, on the screen
BROKER_SAYS = {
    0x401: "P_BS_FIND",
    0x402: "P_BS_PREPARE",
    0x403: "P_BS_PREPARE",
    0x501: "P_BS_LOAD",
    0x502: "P_BS_WAKE",
    0x503: "P_BS_BOOT",
    0x504: "P_BS_READY",
    0x505: "P_BS_READY",
}
SILENT = 60  # seconds without a word of an open session: stuck, stopped or without its server
NO_UDP = 10  # seconds after the window for the UDP tunnel, when only UDP is allowed
Watch = Coroutine[Any, Any, Hand | None]


async def button(busy: Busy) -> Hand:
    await busy.cancelled.wait()
    return Hand.CANCEL


def _cancel(timer: asyncio.TimerHandle | None) -> None:
    if timer:
        timer.cancel()


async def to_window(freerdp: Client, busy: Timed, desk: Desk, limit: asyncio.Timeout, since: float | None) -> None:
    """The steps on the screen, from what FreeRDP says, until the window is there or FreeRDP ends. LIMIT, that of the
    attempt, is longer for a broker that says it is at work: PREPARING in all, from SINCE when earlier attempts
    waited for it already. The screen counts that time."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    began = start if since is None else since
    later = None

    def preparing() -> None:
        busy.say(desk.texts.show("P_VMSTART"), 45)
        busy.count_from(began, PREPARING)

    try:
        async for progress in freerdp.events():
            if progress.statuses and progress.stage < Stage.MOVED:
                limit.reschedule(began + PREPARING)
                busy.count_from(began, PREPARING)
            if progress.stage >= Stage.WINDOW:
                busy.say(desk.texts.show("P_READY"), 100)
                return
            if progress.stage == Stage.MOVED:
                _cancel(later)
                busy.say(desk.texts.show("P_STARTING"), 65)
            elif progress.stage == Stage.ANSWERED and progress.last_status in BROKER_SAYS:
                _cancel(later)
                busy.say(desk.texts.show(BROKER_SAYS[progress.last_status]), 45)
            elif progress.stage == Stage.ANSWERED and not later:
                busy.say(desk.texts.show("P_AUTH"), 30)
                # still on the broker after 5 s: it prepares the machine, usually starting it
                later = loop.call_later(5, preparing)
    finally:
        _cancel(later)


async def ended_by_others(end: End, settings: conf.Layers, run: Path, machine: str) -> Hand | None:
    """FreeRDP ended: who else had a part in it, as it says or as the manager left written. MACHINE is the one it
    reached."""
    if end.by_key:
        return Hand.KEY
    flag = run / paths.CLOSED_BY_MANAGER
    if flag.exists():
        flag.unlink()
        return Hand.MANAGER
    return await _udp_broke(end, settings, run, machine)


async def _udp_broke(end: End, settings: conf.Layers, run: Path, machine: str) -> Hand | None:
    """FreeRDP ended because UDP went silent. A cable out or a machine that is gone silences it too, and says nothing
    of UDP: it is UDP that does not work here only when the machine still takes connections."""
    if not end.udp_broke:
        return None
    if not await _takes_connections(settings, machine):
        return None
    if settings.get("TRANSPORT") == "udp":
        return Hand.NO_UDP
    events.event("watchdog: FreeRDP received nothing over UDP: the tunnel broke down, TCP until the device restarts")
    (run / paths.UDP_STALLED).touch()
    return None


async def _takes_connections(settings: conf.Layers, machine: str) -> bool:
    """The machine; through an RD Gateway it may not be reachable from here: the gateway then."""
    if await ports.state(*values.host_port(machine), 3) == "open":
        return True
    gateway = settings.get("RDP_GATEWAY")
    return bool(gateway) and await ports.state(*values.host_port(gateway, 443), 3) == "open"


async def opened(freerdp: Client, who: Who, desk: Desk, settings: conf.Layers) -> Hand | None:
    """While the session is open."""
    udp_only = settings.get("TRANSPORT") == "udp"
    return await first(
        _follow(freerdp, who, desk, udp_only=udp_only),
        _silent(freerdp, who),
        _clock(who),
        _leave(who, desk, settings),
    )


def quality(traffic: Traffic) -> str:
    """The line of kiosk.quality, read by the report: samples, latency sum and most (tenths of a ms), bytes received,
    peak kbit/s, seconds (both as measured), over UDP."""
    received, seconds = traffic.measured()
    numbers = (
        traffic.samples,
        traffic.delay_total * 10,
        traffic.delay_most * 10,
        received,
        traffic.peak,
        int(seconds),
        int(traffic.udp),
    )
    return " ".join(str(n) for n in numbers) + "\n"


async def learn(who: Who, settings: conf.Layers, address: str) -> None:
    """The desktop opened: the password kept (otr/remember.py decides), and in a workgroup the MAC of the PC learnt for
    Wake-on-LAN. Not after a PIN or a badge."""
    if who.kind:
        return
    if settings.get("REMEMBER_PASSWORD") == "on":
        await client.request("password.keep", user=who.user, password=who.secret)
    if central.setup_kind(settings) != "workgroup" or (not who.host and settings.get("WAKE_MAC")):
        return
    if address and (mac := await connect.learnable_mac(address)):
        await client.request("wake.learn", host=who.computer(settings), mac=mac)


async def _follow(freerdp: Client, who: Who, desk: Desk, *, udp_only: bool) -> Hand | None:
    window = freerdp.progress.reached[Stage.WINDOW]
    said = False
    async for progress in freerdp.events():
        ready = progress.reached.get(Stage.DESKTOP, 0)
        if not said and ready and ready - window < 300:
            said = True
            events.event(f"desktop of {who.user} ready {ready - window:.1f} s after the window")
        if progress.traffic.first:
            (desk.run / paths.SESSION_QUALITY).write_text(quality(progress.traffic))
        if udp_only and not progress.udp and progress.heard - window >= NO_UDP:
            return Hand.NO_UDP
    return None


async def _silent(freerdp: Client, who: Who) -> Hand | None:
    """FreeRDP says it is alive every 5 s from its main loop: a silent one is stuck, whatever the way (a deadlock
    between USB and the channels, a socket nobody reads, a process stopped). What it was doing is kept before it is
    killed. One that had said its end was stuck on the way out: the session is over as it said, not opened again."""
    loop = asyncio.get_running_loop()
    while (rest := SILENT - freerdp.progress.silent(loop.time())) > 0:
        await asyncio.sleep(rest)
    assert freerdp.process
    await asyncio.to_thread(hang.report, freerdp.process.pid)
    events.event(f"watchdog: FreeRDP of {who.user} said nothing for {SILENT} s, killed (session-hang.log)")
    # the whole diagnostics a few seconds later, FreeRDP gone and its log complete
    loop.call_later(5, lambda: alone(client.request("diagnostics.collect", why="watchdog")))
    if freerdp.progress.end:
        await freerdp.stop()
        return None
    return Hand.STUCK


async def _clock(who: Who) -> Hand:
    """Windows takes the time zone when a session opens: across daylight saving it would stay an hour off."""
    before = time.strftime("%z")
    while True:
        await asyncio.sleep(60)
        time.tzset()  # the zone of the device as it is now
        if (now := time.strftime("%z")) != before:
            events.event(
                f"session of {who.user}: the time changed ({before} to {now}, daylight saving time), "
                "opened again so Windows shows the new time"
            )
            return Hand.AGAIN


async def _leave(who: Who, desk: Desk, settings: conf.Layers) -> Hand:
    """Signed in with a PIN or a badge: a badge shown (it signs in next), or nobody at keyboard and mouse for
    SIGNIN_LOCK minutes."""
    if not who.kind:
        await tasks.never()
    idle_most = settings.number("SIGNIN_LOCK", 0) * 60
    while True:
        await asyncio.sleep(1)
        if not desk.badges.empty():  # it stays there for the sign-in screen
            return Hand.BADGE
        if idle_most and x11.idle() >= idle_most:
            return Hand.AWAY
