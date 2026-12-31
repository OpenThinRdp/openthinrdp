"""What a sign-in waits for, on a screen with a button that ends it: the network, the tunnel of the VPN, a PC woken up,
a machine that restarts, a broker or an RD Gateway that needs a moment more."""

import asyncio

from .. import conf, connect, events
from ..freerdp import Desk, Who
from ..net import ports
from ..settings import central, values
from ..tasks import first
from ..texts import Texts
from .after import Memory, Next, Step
from .person import Busy, Button, Message, Person

NETWORK = 120  # seconds for an address, with the cable in or the Wi-Fi on
# what is missing below the address (connect.lacking) -> what is said of it
LACKING = {"cable": "P_ADDRWAIT", "wifi": "P_WIFIWAIT", "none": "T_NET"}
MACHINE = 300  # seconds for a machine that starts, restarts or installs updates
BETWEEN = 20  # seconds between two attempts on such a machine
TUNNEL = 60  # seconds for the tunnel of the VPN
WAKE = 180  # seconds for a PC switched on, unless WAKE_WAIT says otherwise
WAKE_PACKETS = 3  # one at each of the first looks at the port
WAKE_LOOK = 3  # seconds between two looks at the port of a PC woken up
GONE = 30  # seconds without an answer for the machine of a dropped session to count as gone
# why a short wait is made (after.py) -> heading and text of its screen
HELD = {
    "BROKER_PREPARING": ("P_VMWAIT_T", "P_BROKERPREP"),
    "WINDOWS_STARTING": ("P_WINSTART_T", "P_WINSTART"),
    "PROXY_TS_CONNECTFAILED": ("P_GWWAIT_T", "P_GWWAIT"),
}


class Cancelled(Exception):
    """The button was pressed: back to the sign-in screen."""


async def _pressed(busy: Busy, seconds: float, what: str) -> None:
    """The button of the screen, waited for this long; WHAT it cancels, for the events."""
    try:
        await asyncio.wait_for(busy.cancelled.wait(), seconds)
    except TimeoutError:
        return
    events.event(f"{what} cancelled by the user")
    raise Cancelled


def clock(seconds: float) -> str:
    """A time on the screen, minutes and seconds: 1:05."""
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


class Timed:
    """The screen of a wait: under its words the time waited, one second at a time. SINCE None: no wait yet, the words
    alone, until count_from."""

    def __init__(self, busy: Busy, texts: Texts, since: float | None) -> None:
        self.busy, self.texts, self.since = busy, texts, since
        self.words = ""
        self.part: int | None = None
        self.cancelled = busy.cancelled

    def count_from(self, since: float) -> None:
        """A wait has begun; one that was counted already goes on as it is."""
        if self.since is None:
            self.since = since
            self.say(self.words, self.part)

    def say(self, text: str, part: int | None = None) -> None:
        self.words, self.part = text, part
        if self.since is None:
            self.busy.say(text, part)
            return
        line = self.texts.show("P_VMWAIT", clock(asyncio.get_running_loop().time() - self.since))
        self.busy.say(f"{self.words}\n{line}" if self.words else line, self.part)

    async def run(self) -> None:
        """Said again every second, until stopped."""
        while True:
            await asyncio.sleep(1)
            if self.since is not None:
                self.say(self.words, self.part)


async def network_screen(person: Person, texts: Texts, settings: conf.Layers, since: float, most: float) -> str:
    """The network waited for, MOST seconds from SINCE (the clock of the loop), with a button that ends the wait
    (Cancelled). What is missing still: "" = nothing."""
    below = await connect.lacking(settings)
    if not below:
        return ""
    loop = asyncio.get_running_loop()
    with person.busy(texts.show("P_NETWAIT_T"), texts.show(LACKING[below]), texts.show("CANCEL")) as busy:
        timed = Timed(busy, texts, since)
        while below and (waited := loop.time() - since) < most:
            timed.say(texts.show(LACKING[below]), int(waited * 100 / most))  # a cable can go meanwhile
            await _pressed(busy, 1, f"waiting for the network after {int(waited)} s")
            below = await connect.lacking(settings)
    return below


class Waits:
    """Of one sign-in: the attempts share the time each may take."""

    def __init__(self, who: Who, desk: Desk, person: Person) -> None:
        self.who, self.texts, self.person = who, desk.texts, person
        self.network_since: float | None = None
        self.machine_since: float | None = None
        self.held = ""  # the short wait said last

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    async def network(self, settings: conf.Layers) -> str:
        """What is missing below the address (connect.lacking), "" = there is a network. With the cable in or the Wi-Fi
        on the address is on its way (DHCP, a switch port that passes traffic 30 s after the link): waited for, up to
        NETWORK in all."""
        below = await connect.lacking(settings)
        if below in ("", "none"):
            return below
        if self.network_since is None:
            self.network_since = self._now()
            what = "Wi-Fi on, not connected yet" if below == "wifi" else "cable connected, no address yet"
            events.event(f"{what}: {self.who.user} waits for the network up to {NETWORK // 60} min")
        below = await network_screen(self.person, self.texts, settings, self.network_since, NETWORK)
        if not below:
            events.event(f"network ready after {int(self._now() - self.network_since)} s of waiting")
        return below

    async def tunnel(self, settings: conf.Layers) -> bool:
        """The tunnel of the VPN waited for, up to TUNNEL; False = still down."""
        if await connect.tunnel_up(settings):
            return True
        events.event(f"the VPN is not up yet: {self.who.user} waits for it up to {TUNNEL} s")
        t, start, up = self.texts, self._now(), False
        with self.person.busy(t.show("P_NETWAIT_T"), t.show("P_VPNWAIT"), t.show("CANCEL")) as busy:
            timed = Timed(busy, t, start)
            while not up and (waited := self._now() - start) < TUNNEL:
                timed.say(t.show("P_VPNWAIT"), int(waited * 100 / TUNNEL))
                await first(_pressed(busy, 2, "waiting for the VPN"), timed.run())
                up = await connect.tunnel_up(settings)
        waited = int(self._now() - start)
        events.event(f"VPN up after {waited} s" if up else f"VPN still down after {waited} s: connecting anyway")
        return up

    async def prepare(self, settings: conf.Layers) -> tuple[bool, str]:
        """Before the first attempt of a sign-in: the tunnel of the VPN up, a PC that sleeps woken. (the tunnel is
        still down, what wake() says)."""
        down = not await self.tunnel(settings)
        return down, await self.wake(settings)

    async def pause(self, seconds: float, heading: str) -> None:
        """Before an attempt made by itself: the time left on the screen."""
        user, t, end = self.who.user, self.texts, self._now() + seconds
        events.event(f"desktop of {user}: next attempt by itself in {round(seconds)} s")
        with self.person.busy(heading, t.show("P_NEXTTRY", clock(seconds)), t.show("CANCEL")) as busy:
            while (left := end - self._now()) > 0:
                busy.say(t.show("P_NEXTTRY", clock(left)))
                await _pressed(busy, min(1, left), f"waiting for the next attempt of {user}")

    async def ask_again(self, key: str) -> bool:
        """A session lost and not opened again by itself: said with the text KEY; true = connect again."""
        t = self.texts
        buttons = [Button("back", t.show("BACK_LOGIN")), Button("again", t.show("B_RECONNECT"), main=True)]
        message = Message("warn", t.show("E_NOTRESTORED"), t.show(key), left="back")
        if await self.person.ask(message, buttons, seconds=300) != "again":
            return False
        events.event(f"session of {self.who.user}: connecting again, asked at the device")
        return True

    async def no_network(self, below: str, count: int, most: int, tagged: str) -> Next:
        """Attempt COUNT of MOST found nothing to connect over (connect.lacking said BELOW)."""
        t = self.texts
        problem, what, key = (
            ("net", "no cable and no Wi-Fi", "P_NONET")
            if below == "none"
            else ("noaddr", f"no address after {NETWORK // 60} min", "P_NOADDR")
        )
        events.event(f"attempt {count} for {self.who.user}: no network ({what}){tagged}")
        said = Message("warn", t.show("E_NET"), t.show(key, str(count), str(most)), left="cancel")
        if await self.person.ask(said, [Button("cancel", t.show("CANCEL"), main=True)], seconds=5) == "cancel":
            events.event(f"waiting for the network cancelled by the user after attempt {count}")
            raise Cancelled
        return Next(Step.RETRY, problem=problem)

    async def wake(self, settings: conf.Layers) -> str:
        """In a workgroup a PC that does not answer gets a Wake-on-LAN packet, and time to start: "woke", "silent",
        or "" when it was not woken. Not through an RD Gateway: neither the packet nor the port reach the PC."""
        computer = self.who.computer(settings)
        if central.setup_kind(settings) != "workgroup" or connect.via_gateway(settings, computer):
            return ""
        host, port = values.host_port(computer)
        mac = connect.wake_mac(settings, computer)
        if not mac or await ports.state(host, port, 2) == "open":
            return ""
        most = settings.number("WAKE_WAIT", WAKE)
        events.event(f"{host} does not answer on port {port}: Wake-on-LAN to {mac}, waiting up to {most} s")
        t, start = self.texts, self._now()
        with self.person.busy(t.show("P_WAKE_T"), t.show("P_WAKE", host), t.show("CANCEL")) as busy:
            timed = Timed(busy, t, start)
            timed.say(t.show("P_WAKE", host))
            if await first(self._knock(busy, mac, (host, port), most), timed.run()):
                events.event(f"{host} woke up after {int(self._now() - start)} s")
                return "woke"
        events.event(f"{host} still not answering after {most} s: connecting anyway")
        return "silent"

    async def _knock(self, busy: Busy, mac: str, address: tuple[str, int], most: int) -> bool:
        """The packets, then the port looked at until it answers or MOST seconds have gone."""
        start, looks, unsent = self._now(), 0, False
        while self._now() - start < most:
            if looks < WAKE_PACKETS and not connect.magic(mac) and not unsent:
                unsent = True
                events.event(f"Wake-on-LAN: the packet could not be sent to {mac}")
            looks += 1
            await _pressed(busy, WAKE_LOOK, "Wake-on-LAN wait")
            if await ports.state(*address, 2) == "open":
                return True
        return False

    def since(self, memory: Memory) -> float | None:
        """Since when (the clock of the loop) the wait that goes on has been going on; None = none."""
        for since in (memory.gateway_since, memory.preparing_since, memory.woken_at, self.machine_since):
            if since is not None:
                return since
        return None

    async def hold(self, seconds: float, why: str, memory: Memory) -> None:
        """A short wait of its own (after.py decides for how long in all), said once in the events."""
        if why != self.held:
            self.held = why
            events.event(f"desktop of {self.who.user}: waiting ({why})")
        heading, text = HELD[why]
        t = self.texts
        with self.person.busy(t.show(heading), t.show(text), t.show("CANCEL")) as busy:
            pressed = _pressed(busy, seconds, f"waiting for the desktop of {self.who.user} ({why})")
            if (since := self.since(memory)) is not None:
                timed = Timed(busy, t, since)
                timed.say(t.show(text))
                await first(pressed, timed.run())
            else:
                await pressed

    async def gone_for_good(self, settings: conf.Layers, address: str) -> bool:
        """The network cut the session off and the machine does not answer any more: it may have been switched off, and
        the broker would start it again. Asked first; true = back to the sign-in."""
        try:
            if await self._answers(settings, address):
                return False
        except Cancelled:
            return True
        user = self.who.user
        events.event(f"session of {user}: the computer does not answer any more: not started again by itself")
        return not await self.ask_again("T_GONE")

    async def _answers(self, settings: conf.Layers, address: str) -> bool:
        """The machine, looked for GONE seconds once the device has its network back: true also when the network stays
        away, the attempts say that."""
        self.network_since = None
        if await self.network(settings):
            return True
        host, port = values.host_port(address)
        start = self._now()
        t = self.texts
        with self.person.busy(t.show("P_RECONNECTING"), t.show("P_LOOKING"), t.show("CANCEL")) as busy:
            while self._now() - start < GONE:
                if await ports.state(host, port, 3) == "open":
                    return True
                await _pressed(busy, 3, f"looking for the computer of {self.who.user}")
        return False

    def _say_waiting(self, *, starting: bool, why: str) -> None:
        """The wait for the machine begins."""
        user, most = self.who.user, MACHINE // 60
        if starting:
            events.event(f"desktop of {user}: the virtual machine is starting, waiting (up to {most} min){why}")
        else:
            events.event(
                f"desktop of {user} not ready: the broker answers, the virtual machine does not "
                f"(restarting or updating): waiting up to {most} min{why}"
            )

    def restarting(self) -> None:
        """Windows said it restarts: the wait begins, and was said already."""
        self.machine_since = self._now()

    def machine_ready(self) -> None:
        """A session opened: how long the machine was waited for, if it was."""
        if self.machine_since is not None:
            waited = int(self._now() - self.machine_since)
            events.event(f"desktop of {self.who.user}: virtual machine ready after {waited} s of waiting")

    async def machine(self, seconds: float, code: int | None, *, starting: bool, why: str = "") -> bool:
        """The broker answers and the machine gives no desktop: it starts, restarts or installs updates. One wait of
        SECONDS (0 = BETWEEN); False = give up, a failure counted with CODE, the exit code of the last run. WHY: the
        phase and reason of that run, for the events."""
        now, user = self._now(), self.who.user
        if self.machine_since is None:
            self.machine_since = now
            self._say_waiting(starting=starting, why=why)
        minutes = int(now - self.machine_since) // 60
        if now - self.machine_since >= MACHINE:
            events.event(f"desktop of {user} still not ready after {minutes} min: giving up (code {code}){why}")
            return False
        t = self.texts
        line = t.show("P_VMWAIT", clock(now - self.machine_since))
        with self.person.busy(t.show("P_VMWAIT_T"), line, t.show("CANCEL")) as busy:
            pressed = _pressed(busy, seconds or BETWEEN, f"waiting for the desktop of {user} after {minutes} min")
            timed = Timed(busy, t, self.machine_since)
            await first(pressed, timed.run())
        return True
