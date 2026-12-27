"""What a sign-in waits for, on a screen with a button that ends it: the network, a PC woken up, a machine that
restarts."""

import asyncio

from .. import conf, connect, events
from ..freerdp import Desk, Who
from ..net import ports
from ..settings import central, values
from ..texts import Texts
from .person import Busy, Person

NETWORK = 120  # seconds for an address, with the cable in or the Wi-Fi on
# what is missing below the address (connect.lacking) -> what is said of it
LACKING = {"cable": "P_ADDRWAIT", "wifi": "P_WIFIWAIT", "none": "T_NET"}
MACHINE = 1200  # seconds for a machine that starts, restarts or installs updates
BETWEEN = 20  # seconds between two attempts on such a machine
WAKE = 120  # seconds for a PC switched on, unless WAKE_WAIT says otherwise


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


async def network_screen(person: Person, texts: Texts, settings: conf.Layers, since: float, most: float) -> str:
    """The network waited for, MOST seconds from SINCE (the clock of the loop), with a button that ends the wait
    (Cancelled). What is missing still: "" = nothing."""
    below = await connect.lacking(settings)
    if not below:
        return ""
    loop = asyncio.get_running_loop()
    with person.busy(texts.show("P_NETWAIT_T"), texts.show(LACKING[below], "0"), texts.show("CANCEL")) as busy:
        while below and (waited := loop.time() - since) < most:
            busy.say(texts.show(LACKING[below], str(int(waited))), int(waited * 100 / most))  # a cable can go meanwhile
            await _pressed(busy, 1, f"waiting for the network after {int(waited)} s")
            below = await connect.lacking(settings)
    return below


class Waits:
    """Of one sign-in: the attempts share the time each may take."""

    def __init__(self, who: Who, desk: Desk, person: Person) -> None:
        self.who, self.texts, self.person = who, desk.texts, person
        self.network_since: float | None = None
        self.machine_since: float | None = None
        self.machine_said = 0.0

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

    async def wake(self, settings: conf.Layers) -> None:
        """In a workgroup a PC that does not answer gets a Wake-on-LAN packet, and time to start."""
        if central.setup_kind(settings) != "workgroup":
            return
        computer = self.who.computer(settings)
        host, port = values.host_port(computer)
        mac = connect.wake_mac(settings, computer)
        if not mac or await ports.state(host, port, 2) == "open":
            return
        most = settings.number("WAKE_WAIT", WAKE)
        events.event(f"{host} does not answer on port {port}: Wake-on-LAN to {mac}, waiting up to {most} s")
        t, start, unsent = self.texts, self._now(), False
        with self.person.busy(t.show("P_WAKE_T"), t.show("P_WAKE", host), t.show("CANCEL")) as busy:
            while self._now() - start < most:
                if not connect.magic(mac) and not unsent:
                    unsent = True
                    events.event(f"Wake-on-LAN: the packet could not be sent to {mac}")
                await _pressed(busy, 10, "Wake-on-LAN wait")
                if await ports.state(host, port, 2) == "open":
                    events.event(f"{host} woke up after {int(self._now() - start)} s")
                    await asyncio.sleep(5)
                    return
        events.event(f"{host} still not answering after {most} s: connecting anyway")

    def _say_waiting(self, *, starting: bool) -> None:
        """The wait for the machine begins."""
        user, most = self.who.user, MACHINE // 60
        if starting:
            events.event(f"desktop of {user}: the virtual machine is starting, waiting (up to {most} min)")
        else:
            events.event(
                f"desktop of {user} not ready: the broker answers, the virtual machine does not "
                f"(restarting or updating): waiting up to {most} min"
            )

    def restarting(self) -> None:
        """Windows said it restarts: the wait begins, and was said already."""
        self.machine_since = self.machine_said = self._now()

    def machine_ready(self) -> None:
        """A session opened: how long the machine was waited for, if it was."""
        if self.machine_since is not None:
            waited = int(self._now() - self.machine_since)
            events.event(f"desktop of {self.who.user}: virtual machine ready after {waited} s of waiting")

    async def machine(self, seconds: float, code: int | None, *, starting: bool) -> bool:
        """The broker answers and the machine gives no desktop: it starts, restarts or installs updates. One wait of
        SECONDS (0 = BETWEEN); False = give up, a failure counted with CODE, the exit code of the last run."""
        now, user = self._now(), self.who.user
        if self.machine_since is None:
            self.machine_since = self.machine_said = now
            self._say_waiting(starting=starting)
        minutes = int(now - self.machine_since) // 60
        if now - self.machine_since >= MACHINE:
            events.event(f"desktop of {user} still not ready after {minutes} min: giving up (code {code})")
            return False
        if now - self.machine_said >= 300:
            self.machine_said = now
            events.event(f"desktop of {user}: still waiting for the virtual machine ({minutes} min)")
        t = self.texts
        with self.person.busy(t.show("P_VMWAIT_T"), t.show("P_VMWAIT", str(minutes)), t.show("CANCEL")) as busy:
            await _pressed(busy, seconds or BETWEEN, f"waiting for the desktop of {user} after {minutes} min")
        return True
