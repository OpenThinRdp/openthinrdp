"""What a sign-in waits for, on a screen with a button that ends it: the network, a PC woken up, a machine that
restarts."""

import asyncio

from .. import conf, connect, events
from ..freerdp import Desk, Who
from ..net import ports
from ..settings import central, values
from .person import Busy, Person

NETWORK = 120  # seconds for an address, with the cable in or the Wi-Fi on
MACHINE = 1200  # seconds for a machine that restarts or installs updates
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
        t, message = self.texts, "P_WIFIWAIT" if below == "wifi" else "P_ADDRWAIT"
        with self.person.busy(t.show("P_NETWAIT_T"), t.show(message, "0"), t.show("CANCEL")) as busy:
            while below and (waited := self._now() - self.network_since) < NETWORK:
                busy.say(t.show(message, str(int(waited))), int(waited * 100 / NETWORK))
                await _pressed(busy, 1, f"waiting for the network after {int(waited)} s")
                below = await connect.lacking(settings)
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

    async def machine(self) -> bool:
        """The broker answers and the machine refuses the desktop: it restarts or installs updates. One wait of 20 s;
        False = give up."""
        now, user = self._now(), self.who.user
        if self.machine_since is None:
            self.machine_since = self.machine_said = now
            events.event(
                f"desktop of {user} not ready: the broker answers, the virtual machine does not "
                f"(restarting or updating): waiting up to {MACHINE // 60} min"
            )
        minutes = int(now - self.machine_since) // 60
        if now - self.machine_since >= MACHINE:
            events.event(f"desktop of {user} still not ready after {minutes} min: giving up")
            return False
        if now - self.machine_said >= 300:
            self.machine_said = now
            events.event(f"desktop of {user}: still waiting for the virtual machine ({minutes} min)")
        t = self.texts
        with self.person.busy(t.show("P_VMWAIT_T"), t.show("P_VMWAIT", str(minutes)), t.show("CANCEL")) as busy:
            await _pressed(busy, 20, f"waiting for the desktop of {user} after {minutes} min")
        return True
