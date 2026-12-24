"""The session of a sign-in: the attempts, the waits between them, the reconnections after a drop. What the end of a run
means is in after.py, what is waited for before one in waits.py, what goes on beside one in watch.py, the words in
tell.py."""

import asyncio
import enum
import signal
from dataclasses import dataclass, field, replace

from .. import client, conf, connect, events, files, paths, redirect
from ..freerdp import Client, Desk, Who, arguments, card_environment
from ..settings import central, values
from ..tasks import first
from . import after, shell_seen, tell, watch
from .after import Attempt, Hand, Memory, Next, Outcome, Step
from .person import Person, ok
from .progress import Progress, Stage
from .waits import Cancelled, Waits

ATTEMPTS = 8
ATTEMPTS_AGAIN = 40  # after a drop: the network is coming back
DROPS = 20  # in a row
LASTING = 300  # seconds: a session this long starts the count of the drops again


class Result(enum.Enum):
    """What the kiosk does next."""

    OVER = "ended on purpose: the page of its end"
    ELSEWHERE = "taken by another device: asked what to do"
    SIGN_IN = "the sign-in screen"
    ADDRESS = "the settings, to change the address"


@dataclass
class Kept:
    """What stays from one sign-in to the next while the kiosk runs."""

    memory: Memory = field(default_factory=Memory)  # of the last sign-in: after.py counts with it
    reclaimed: set[str] = field(default_factory=set)  # USB devices given back to their driver
    helped: str = ""  # the connection help shown last: a desktop after it is counted


class _Tries:
    """The attempts until the session ends for good, or drops."""

    def __init__(self, who: Who, desk: Desk, person: Person, kept: Kept, *, again: bool) -> None:
        self.who, self.desk, self.person, self.kept, self.again = who, desk, person, kept, again
        self.memory = kept.memory = Memory(by_server_at=kept.memory.by_server_at)
        self.waits = Waits(who, desk, person)
        self.count = 0
        self.most = ATTEMPTS_AGAIN if again else ATTEMPTS
        self.heading = desk.texts.show("P_RECONNECTING" if again else "P_CONNECTING")
        self.problem = ""  # why there is no desktop, for the last screen
        self.found = ""  # by the connection check
        self.code: int | None = None
        self.seconds = 0.0  # of the last run
        self.server = ""  # the name FreeRDP was given
        self.answered = ("", "")  # a broker whose machine was not ready, and the name it was reached by
        self.holding: asyncio.Task[client.Answer] | None = None  # the USB devices on their way out of Windows' start

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    async def run(self) -> Next:
        try:
            return await self._all()
        except Cancelled:
            return Next(Outcome.SIGN_IN)

    async def _all(self) -> Next:
        while self.count < self.most:
            self.count += 1
            settings = conf.Layers()  # as they are now: central settings may come during a long wait
            if below := await self.waits.network(settings):
                judged = await self._no_network(below)
            else:
                if self.count == 1 and not self.again:
                    await self.waits.wake(settings)
                judged = await self._judge(settings)
            self.problem = judged.problem or self.problem
            match judged.do:
                case Outcome():
                    return judged
                case Step.GIVE_UP:
                    break
                case Step.WAIT:
                    if not await self.waits.machine():
                        break
                    self.count -= 1
                case Step.RETRY:
                    await asyncio.sleep(judged.pause)
        found = f" ({self.found})" if self.found else ""
        events.event(f"desktop not available for {self.who.user} after {self.count} attempts: {self.problem}{found}")
        return Next(Outcome.UNAVAILABLE, problem=self.problem)

    async def _no_network(self, below: str) -> Next:
        t = self.desk.texts
        problem, what, key = (
            ("net", "no cable and no Wi-Fi", "P_NONET")
            if below == "none"
            else ("noaddr", "no address after 2 min", "P_NOADDR")
        )
        self.code = None
        events.event(f"attempt {self.count} for {self.who.user}: no network ({what})")
        await self.person.ask("warn", t.show("E_NET"), t.show(key, str(self.count), str(self.most)), seconds=5)
        return Next(Step.RETRY, problem=problem)

    async def _judge(self, settings: conf.Layers) -> Next:
        """One run of FreeRDP and what its end means."""
        broker = connect.broker_for(self.count, settings.get("BROKER"), values.words(settings.get("BROKER_FALLBACK")))
        broker = self.who.host or broker
        run, machine = await self._attempt(settings, broker)
        self.seconds, self.code = run.seconds, run.end.code

        async def still_there() -> bool:
            # through a gateway the machine cannot be asked: its end counts as an ending
            return (
                bool(machine)
                and not settings.get("RDP_GATEWAY")
                and await connect.still_there(*values.host_port(machine))
            )

        judged = await after.judge(run, self.memory, self._now(), still_there)
        if not self.memory.waiting:
            self.waits.machine_since = None
        if isinstance(judged.do, Outcome):
            if text := tell.ended(self.who, judged, run, settings.get("SIGNIN_LOCK")):
                events.event(text)
            return judged
        return await self._not_open(judged, run, broker, settings)

    async def _not_open(self, judged: Next, run: Attempt, broker: str, settings: conf.Layers) -> Next:
        """No session for the person: said, the next screen's words, and the cause looked for once."""
        t, user = self.desk.texts, self.who.user
        retrying = f"{t.show(tell.FAILED.get(judged.problem, tell.FAILED['other'])[0])}, {t.show('P_RETRY')}"
        if run.hand is Hand.NO_UDP:
            self.heading = retrying
            events.event(f"UDP only: the session of {user} runs without UDP, closed")
        elif run.stage >= Stage.WINDOW and not after.closed_early(run):
            self._say_closed(judged, run)
        else:
            self.heading = retrying
            # the next attempts go to the broker that answered: the alias would pick one at random
            self.answered = (broker, self.server) if judged.problem == "vm" else ("", "")
            if self.waits.machine_since is None:
                self._say_failed(judged, run, broker)
            if (
                not self.found
                and not self.again
                and judged.do is Step.RETRY
                and judged.problem in ("dns", "broker", "other")
            ):
                return await self._check(judged, broker, settings)
        return judged

    def _say_closed(self, judged: Next, run: Attempt) -> None:
        """A window was there, and it closed before the desktop."""
        user, code, lasted = self.who.user, run.end.code, tell.duration(run.seconds)
        suffix = f" - {run.end.words}" if run.end.words else ""
        if judged.why.startswith("dropped"):
            events.event(
                f"session of {user} dropped after {lasted} before the desktop was ready (code {code}): "
                f"trying again{suffix}"
            )
        elif judged.why:
            events.event(
                f"session of {user} closed by the server (code {code}) {lasted} after it started, "
                "before the desktop was ready: the VM is restarting, signing in again"
            )

    def _say_failed(self, judged: Next, run: Attempt, broker: str) -> None:
        """An attempt that reached no desktop."""
        error = run.end.words
        if judged.problem == "vm":
            other = f" {self.server}" if self.server != broker else ""
            suffix = f" - {error}" if error else ""
            error = f"the broker{other} answered, the virtual machine was not ready{suffix}"
        events.event(
            f"attempt {self.count} for {self.who.user} on {broker} failed after {int(run.seconds)}s "
            f"(code {run.end.code}, {judged.problem}): {error or 'no error logged'}"
        )

    async def _check(self, judged: Next, broker: str, settings: conf.Layers) -> Next:
        t = self.desk.texts
        with self.person.busy(t.show("HX_CHECK_T"), t.show("HX_CHECKING", broker)):
            self.found = await connect.diagnose(broker)
        events.event(f"connection check of {broker}: {self.found}")
        # with one PC a clear cause ends the attempts at once; with a domain the brokers may come back
        if central.setup_kind(settings) != "domain" and self.found != "rdp-answers":
            return Next(Step.GIVE_UP, problem=judged.problem)
        return judged

    async def _attempt(self, settings: conf.Layers, broker: str) -> tuple[Attempt, str]:
        """One run of FreeRDP, and the machine it reached ("address:port")."""
        run = self.desk.run
        freerdp = Client(run / paths.SESSION_LOG)
        for name in (paths.SESSION_SERVER, paths.SESSION_QUALITY):
            (run / name).unlink(missing_ok=True)
        try:
            hand = await self._connect(freerdp, settings, broker)
            if not hand and freerdp.progress.stage >= Stage.WINDOW:
                hand = await self._session(freerdp, settings, broker)
            if hand:  # ended from here; one that ends by itself keeps its own exit code
                await freerdp.stop(signal.SIGTERM if hand in (Hand.BADGE, Hand.AWAY) else signal.SIGKILL)
            end = await freerdp.wait()
        finally:
            await freerdp.stop()
            (run / paths.SESSION_USER).unlink(missing_ok=True)
            if self.holding:  # cancelled in the middle of it: only what is held can be given back
                await self.holding
            await watch.release_usb()
        progress = freerdp.progress
        machine = files.value(run / paths.SESSION_SERVER)
        hand = hand or await self._ended_by_others(freerdp, settings, machine)
        known = bool(machine) and not settings.get("RDP_GATEWAY") and shell_seen.seen(machine)
        if machine and not settings.get("RDP_GATEWAY") and progress.stage >= Stage.DESKTOP and not known:
            shell_seen.remember(machine)
        self._quality(progress)
        return Attempt(
            end,
            progress.stage,
            self._now() - progress.reached[Stage.STARTED],
            hand,
            mute=progress.server is None,
            close_button=settings.get("SESSION_BAR") == "on",
            knows_desktop=known,
            reconnection=self.again,
        ), machine

    async def _ended_by_others(self, freerdp: Client, settings: conf.Layers, machine: str) -> Hand | None:
        """FreeRDP ended: who else had a part in it, from the flags they leave, or its log."""
        run = self.desk.run
        # the key of SESSION_CLOSE_KEY (rdp-action.sh), an administrator from the manager
        for name, hand in ((paths.CLOSED_BY_KEY, Hand.KEY), (paths.CLOSED_BY_MANAGER, Hand.MANAGER)):
            if (run / name).exists():
                (run / name).unlink()
                return hand
        return await self._udp_broke(freerdp, settings, machine)

    async def _udp_broke(self, freerdp: Client, settings: conf.Layers, machine: str) -> Hand | None:
        """FreeRDP ended because UDP went silent. A cable out or a machine that is gone silences it too, and says
        nothing of UDP: it is UDP that does not work here only when the machine still takes connections."""
        if not freerdp.udp_broke():
            return None
        if await connect.port_state(*values.host_port(machine or self.server), 3) != "open":
            return None
        if settings.get("TRANSPORT") == "udp":
            return Hand.NO_UDP
        events.event(
            "watchdog: FreeRDP received nothing over UDP: the tunnel broke down, TCP until the device restarts"
        )
        (self.desk.run / paths.UDP_STALLED).touch()
        return None

    async def _connect(self, freerdp: Client, settings: conf.Layers, broker: str) -> Hand | None:
        """The screen of the attempt, until the window of the session or the end."""
        t = self.desk.texts
        other = f", {broker}" if broker != (self.who.host or settings.get("BROKER")) else ""
        words = f"{self.heading}  ({t.show('P_ATTEMPT', str(self.count))}{other})"
        with self.person.busy(t.show("P_TITLE"), words, t.show("CANCEL")) as busy:
            busy.say(words, 8)
            try:
                async with asyncio.timeout(watch.NO_DESKTOP) as limit:

                    async def opening() -> None:
                        await self._start(freerdp, settings, broker)
                        await watch.to_window(freerdp, busy, self.desk, limit)

                    return await first(watch.button(busy), opening())
            except TimeoutError:
                events.event(f"connection of {self.who.user}: no desktop after {watch.NO_DESKTOP} s, stopped")
                return Hand.TIMEOUT

    async def _start(self, freerdp: Client, settings: conf.Layers, broker: str) -> None:
        """What FreeRDP needs, made ready, and FreeRDP started."""
        who, run = self.who, self.desk.run
        devices = await redirect.gather(settings, self.kept.reclaimed)
        self.server = await self._server(settings, broker)
        desk = replace(self.desk, tcp_only=(run / paths.UDP_STALLED).exists())
        if settings.get("MULTIMON") != "off" and desk.monitors > 1 and not desk.apart:
            events.event(
                f"screen: {desk.monitors} monitors show the same picture (X started them as a clone): the "
                "session on one screen"
            )
        events.event(f"sound: {await redirect.sound()}")
        if devices.held:  # a device that hangs while Windows starts it must not hold up the display (usb-hold.sh)
            self.holding = asyncio.create_task(client.request("usb.hold", ids=list(devices.held)))
            await asyncio.shield(self.holding)
        (run / paths.SESSION_USER).write_text(
            f"{who.user}\n"
        )  # who the session is for: the report, the power off hours, the jobs
        environment = card_environment(run) if who.kind == "cert" else {}
        await freerdp.start(arguments(settings, who, self.server, desk, devices), environment)

    async def _server(self, settings: conf.Layers, broker: str) -> str:
        """Kerberos needs the server's own name (connect.krb_host)."""
        if self.who.kind != "cert" and settings.get("RDP_AUTH") == "ntlm":
            return broker
        before = self.answered[1] if self.answered[0] == broker else ""
        server = before or await connect.krb_host(broker)
        if server != broker:
            events.event(
                f"broker {broker}: connecting to {server} "
                f"(Kerberos{', the broker that answered before' if before else ''})"
            )
        return server

    async def _session(self, freerdp: Client, settings: conf.Layers, broker: str) -> Hand | None:
        """The window is on the screen: an open session from now on, whatever happens next."""
        while not self.desk.badges.empty():  # a badge read while it connected does not end it
            self.desk.badges.get_nowait()
        events.event(f"session of {self.who.user} opened (broker {broker})")
        if self.kept.helped:
            events.event(f"connected after the connection help ({self.kept.helped})")
            self.kept.helped = ""
        self._times(freerdp.progress)
        name, port = freerdp.progress.server or (self.server, values.RDP_PORT)
        address = (await connect.addresses(name) or [name])[0]
        (self.desk.run / paths.SESSION_SERVER).write_text(
            f"[{address}]:{port}\n" if ":" in address else f"{address}:{port}\n"
        )
        with self.desk.window():
            remembering = asyncio.create_task(self._remember(settings, address))
            try:
                return await watch.opened(freerdp, self.who, self.desk, self.person, settings)
            finally:
                await remembering

    def _times(self, progress: Progress) -> None:
        """The broker, the machine made ready, Windows until the window. One PC alone has no machine to wait for."""
        reached = progress.reached
        start, broker, window = reached[Stage.STARTED], reached[Stage.ANSWERED], reached[Stage.WINDOW]
        moved = reached[Stage.MOVED] if reached[Stage.MOVED] != window else broker
        events.event(
            f"sign-in of {self.who.user}: {window - start:.1f} s (broker {broker - start:.1f} s, VM "
            f"{moved - broker:.1f} s, "
            f"Windows {window - moved:.1f} s){', reconnection' if self.again else ''}"
        )

    def _quality(self, progress: Progress) -> None:
        """The quality of the session, for the manager (Experience): from 30 s of it on."""
        traffic = progress.traffic
        if traffic.samples < 6 or not traffic.first:
            return
        seconds = self._now() - traffic.first[0]
        average = int(traffic.received * 8 / 1000 / max(seconds, 1))
        events.event(
            f"session quality of {self.who.user}: latency {traffic.delay_total / traffic.samples:.1f} ms "
            f"(max {traffic.delay_most:.1f} ms), "
            f"{average} kbit/s average (peak {traffic.peak} kbit/s), {tell.duration(seconds)}, over "
            f"{'UDP' if traffic.udp else 'TCP'}"
        )

    async def _remember(self, settings: conf.Layers, address: str) -> None:
        """The desktop opened: the password kept (remember.sh decides), and in a workgroup the MAC of the PC learnt for
        Wake-on-LAN. Not after a PIN or a badge."""
        if self.who.kind:
            return
        if settings.get("REMEMBER_PASSWORD") == "on":
            await client.request("password.keep", user=self.who.user, password=self.who.secret)
        if central.setup_kind(settings) != "workgroup" or (not self.who.host and settings.get("WAKE_MAC")):
            return
        if mac := await connect.learnable_mac(address):
            await client.request("wake.learn", host=self.who.host or settings.get("BROKER"), mac=mac)

    async def unavailable(self) -> Result | None:
        """No desktop after the attempts: said. None = try again."""
        cause = tell.Cause(self.problem, self.found, self.code)
        if self.again:
            await tell.failed(self.person, self.desk, self.who, replace(cause, before="E_NOTRESTORED"))
            return Result.SIGN_IN
        if not self.found or central.setup_kind(conf.Layers()) == "domain":
            await tell.failed(self.person, self.desk, self.who, cause)
            return Result.SIGN_IN
        self.kept.helped = self.found
        match await tell.help_screen(self.person, self.desk, self.who, self.found, self.code):
            case "retry":
                events.event("connection help: trying again")
                return None
            case "address":
                events.event("connection help: changing the address")
                return Result.ADDRESS
        return Result.SIGN_IN


async def _shown(last: Next, who: Who, desk: Desk, person: Person, memory: Kept) -> Result:
    """The session is not opened again: what there is to say, and what the kiosk shows next."""
    match last.do:
        case Outcome.OVER:
            return Result.OVER
        case Outcome.ELSEWHERE:
            return Result.ELSEWHERE
        case Outcome.REFUSED:
            if shown := await tell.refused(person, desk, who, last.problem, last.why):
                memory.helped = shown
        case Outcome.STOPPED:
            text = desk.texts.show("E_TIMEOUT", str(watch.NO_DESKTOP))
            await person.ask("error", "", text, ok(desk.texts), seconds=60)
    return Result.SIGN_IN


async def session(who: Who, desk: Desk, person: Person, memory: Kept) -> Result:
    """From the sign-in to what the kiosk shows next. A session that drops is opened again without asking."""
    settings = conf.Layers()
    for name in (paths.CLOSED_BY_MANAGER, paths.CLOSED_BY_KEY):
        (desk.run / name).unlink(missing_ok=True)
    if settings.get("TRANSPORT") == "udp" and settings.get("RDP_GATEWAY"):
        events.event("TRANSPORT=udp with an RD Gateway: TCP used (FreeRDP carries no UDP through a gateway)")
    again, drops = False, 0
    while True:
        tries = _Tries(who, desk, person, memory, again=again)
        last = await tries.run()
        match last.do:
            case Outcome.DROPPED:
                drops = 1 if tries.seconds >= LASTING else drops + 1
                if drops > DROPS:
                    events.event(f"too many drops in a row for {who.user}: back to the login")
                    return Result.SIGN_IN
                again = True
                await asyncio.sleep(2)
            case Outcome.UNAVAILABLE:
                if then := await tries.unavailable():
                    return then
                again, drops = False, 0
            case _:
                return await _shown(last, who, desk, person, memory)
