"""The session of a sign-in: the attempts, the waits between them, the reconnections after a drop. What the end of a run
means is in after.py, what is waited for before one in waits.py, what goes on beside one in watch.py, the words in
tell.py."""

import asyncio
import enum
import signal
from dataclasses import dataclass, field, replace

from .. import conf, connect, events, files, paths, redirect
from ..freerdp import Client, Desk, Who, arguments, environment, protected
from ..net import ports
from ..settings import central, values
from ..tasks import first
from . import after, shell_seen, tell, watch
from .after import Attempt, Hand, How, Memory, Next, Outcome, Step
from .person import Button, Message, Person, ok
from .progress import End, Stage
from .site_scripts import script_event
from .waits import NETWORK, Cancelled, Waits

ATTEMPTS = 8
ATTEMPTS_AGAIN = 40  # after a drop: the network is coming back
DROPS = 20  # in a row
LASTING = 300  # seconds: a session this long starts the count of the drops again


class Result(enum.Enum):
    """What the kiosk does next."""

    OVER = "ended on purpose: the page of its end"
    ELSEWHERE = "taken by another device: asked what to do"
    SIGN_IN = "the sign-in screen"
    BADGE = "the sign-in screen, and the badge that ended the session signs in"
    ADDRESS = "the settings, to change the address"


@dataclass
class Kept:
    """What stays from one sign-in to the next while the kiosk runs."""

    memory: Memory = field(default_factory=Memory)  # of the last sign-in: after.py counts with it
    reclaimed: set[str] = field(default_factory=set)  # USB devices given back to their driver
    helped: str = ""  # the connection help shown last: a desktop after it is counted
    code: str = ""  # of the last run of FreeRDP, for the script of the end


class _Attempts:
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
        self.starting = False  # the machine starts or restarts: the screens say the wait, not attempts
        self.restarted = False  # Windows restarts: waited for before the first attempt

    def after_restart(self) -> None:
        """Windows restarts: waited for as a machine that starts, no attempt of it has failed."""
        self.restarted = self.starting = self.memory.waiting = True
        self.heading = self.desk.texts.show("P_VMWAIT_T")

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    async def run(self) -> Next:
        try:
            return await self._all()
        except Cancelled:
            return Next(Outcome.SIGN_IN)

    async def _all(self) -> Next:
        if self.restarted:
            self.waits.restarting()
            await self.waits.machine(0, self.code, starting=True)
        while self.count < self.most:
            self.count += 1
            settings = conf.Layers.now()  # as they are now: central settings may come during a long wait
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
                    if not await self.waits.machine(judged.pause, self.code, starting=judged.how is How.STARTING):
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
            else ("noaddr", f"no address after {NETWORK // 60} min", "P_NOADDR")
        )
        self.code = None
        events.event(f"attempt {self.count} for {self.who.user}: no network ({what})")
        said = Message("warn", t.show("E_NET"), t.show(key, str(self.count), str(self.most)), left="cancel")
        if await self.person.ask(said, [Button("cancel", t.show("CANCEL"), main=True)], seconds=5) == "cancel":
            events.event(f"waiting for the network cancelled by the user after attempt {self.count}")
            raise Cancelled
        return Next(Step.RETRY, problem=problem)

    async def _judge(self, settings: conf.Layers) -> Next:
        """One run of FreeRDP and what its end means."""
        broker = connect.broker_for(self.count, settings.get("BROKER"), values.words(settings.get("BROKER_FALLBACK")))
        broker = self.who.host or broker
        run, asked = await self._attempt(settings, broker)
        self.seconds, self.code = run.seconds, run.end.code

        async def still_there() -> bool:
            return bool(asked) and await connect.still_there(*values.host_port(asked))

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
            if text := tell.closed(self.who, judged, run):
                events.event(text)
        else:
            self.starting = self.starting or judged.how is How.STARTING
            self.heading = t.show("P_VMWAIT_T") if self.starting else retrying
            # the next attempts go to the broker that answered: the alias would pick one at random
            self.answered = (broker, self.server) if judged.problem == "vm" else ("", "")
            if self.waits.machine_since is None and judged.how is not How.STARTING:
                self._say_failed(judged, run, broker)
            if (
                not self.found
                and not self.again
                and judged.do is Step.RETRY
                and judged.problem in ("dns", "broker", "other")
            ):
                return await self._check(judged, broker, settings)
        return judged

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
        """One run of FreeRDP, and the machine it reached ("address:port") when it can be asked: through a gateway it
        cannot, and its end counts as an ending."""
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
        progress = freerdp.progress
        machine = files.value(run / paths.SESSION_SERVER)
        hand = hand or await self._ended_by_others(end, settings, machine)
        asked = "" if settings.get("RDP_GATEWAY") else machine
        known = bool(asked) and shell_seen.seen(asked)
        if asked and progress.stage >= Stage.DESKTOP and not known:
            shell_seen.remember(asked)
        tell.session_quality(self.who.user, progress.traffic, self._now())
        # a broker stands in front of the machine in a domain; the protected sign-in only goes straight to a computer
        brokered = central.setup_kind(settings) == "domain" and not self.who.host and not protected(settings)
        return Attempt(
            end,
            progress.stage,
            self._now() - progress.reached[Stage.STARTED],
            hand,
            close_button=settings.get("SESSION_BAR") == "on",
            knows_desktop=known,
            reconnection=self.again,
            brokered=brokered,
        ), asked

    async def _ended_by_others(self, end: End, settings: conf.Layers, machine: str) -> Hand | None:
        """FreeRDP ended: who else had a part in it, as it says or as the manager left written."""
        if end.by_key:
            return Hand.KEY
        flag = self.desk.run / paths.CLOSED_BY_MANAGER
        if flag.exists():
            flag.unlink()
            return Hand.MANAGER
        return await self._udp_broke(end, settings, machine)

    async def _udp_broke(self, end: End, settings: conf.Layers, machine: str) -> Hand | None:
        """FreeRDP ended because UDP went silent. A cable out or a machine that is gone silences it too, and says
        nothing of UDP: it is UDP that does not work here only when the machine still takes connections."""
        if not end.udp_broke:
            return None
        if not await self._takes_connections(settings, machine):
            return None
        if settings.get("TRANSPORT") == "udp":
            return Hand.NO_UDP
        events.event(
            "watchdog: FreeRDP received nothing over UDP: the tunnel broke down, TCP until the device restarts"
        )
        (self.desk.run / paths.UDP_STALLED).touch()
        return None

    async def _takes_connections(self, settings: conf.Layers, machine: str) -> bool:
        """The machine; through an RD Gateway it may not be reachable from here: the gateway then."""
        if await ports.state(*values.host_port(machine or self.server), 3) == "open":
            return True
        gateway = settings.get("RDP_GATEWAY")
        return bool(gateway) and await ports.state(*values.host_port(gateway, 443), 3) == "open"

    async def _connect(self, freerdp: Client, settings: conf.Layers, broker: str) -> Hand | None:
        """The screen of the attempt, until the window of the session or the end."""
        t = self.desk.texts
        other = f", {broker}" if broker != self.who.computer(settings) else ""
        counted = "" if self.starting else f"  ({t.show('P_ATTEMPT', str(self.count))}{other})"
        words = f"{self.heading}{counted}"
        with self.person.busy(t.show("P_TITLE"), words, t.show("CANCEL")) as busy:
            busy.say(words, 8)
            try:
                async with asyncio.timeout(watch.NO_DESKTOP):

                    async def opening() -> None:
                        await self._start(freerdp, settings, broker)
                        await watch.to_window(freerdp, busy, self.desk)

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
        (run / paths.SESSION_USER).write_text(f"{who.user}\n")
        env = environment(settings, who, run)
        await freerdp.start(arguments(settings, who, self.server, desk, devices), env)

    async def _server(self, settings: conf.Layers, broker: str) -> str:
        """Kerberos needs the server's own name (connect.krb_host)."""
        if self.who.kind != "cert" and settings.get("RDP_AUTH") == "ntlm" and not protected(settings):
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
        self.waits.machine_ready()
        if self.kept.helped:
            events.event(f"connected after the connection help ({self.kept.helped})")
            self.kept.helped = ""
        tell.signed_in(self.who.user, freerdp.progress, again=self.again)
        name, port = freerdp.progress.server or (self.server, values.RDP_PORT)
        address = freerdp.progress.address
        host = address or name  # through a gateway or a proxy the name is all there is
        (self.desk.run / paths.SESSION_SERVER).write_text(f"[{host}]:{port}\n" if ":" in host else f"{host}:{port}\n")
        with self.desk.window():
            remembering = asyncio.create_task(watch.learn(self.who, settings, address))
            script = asyncio.create_task(script_event("script.session", user=self.who.user, computer=name))
            try:
                return await watch.opened(freerdp, self.who, self.desk, settings)
            finally:
                await remembering
                await script

    async def unavailable(self) -> Result | None:
        """No desktop after the attempts: said. None = try again."""
        cause = tell.Cause(self.problem, self.found, self.code)
        if self.again:
            await tell.failed(self.person, self.desk, self.who, replace(cause, before="E_NOTRESTORED"))
            return Result.SIGN_IN
        if not self.found or central.setup_kind(conf.Layers.now()) == "domain":
            await tell.failed(self.person, self.desk, self.who, cause)
            return Result.SIGN_IN
        self.kept.helped = self.found
        computer = self.who.computer(conf.Layers.now())
        match await tell.help_screen(self.person, self.desk, computer, self.found, self.code):
            case "retry":
                events.event("connection help: trying again")
                return None
            case "address":
                events.event("connection help: changing the address")
                return Result.ADDRESS
        return Result.SIGN_IN


async def _shown(last: Next, who: Who, desk: Desk, person: Person, kept: Kept) -> Result:
    """The session is not opened again: what there is to say, and what the kiosk shows next."""
    match last.do:
        case Outcome.OVER:
            return Result.OVER
        case Outcome.ELSEWHERE:
            return Result.ELSEWHERE
        case Outcome.BADGE:
            return Result.BADGE
        case Outcome.REFUSED:
            if shown := await tell.refused(person, desk, who, last.problem, last.why):
                kept.helped = shown
        case Outcome.STOPPED:
            text = desk.texts.show("E_TIMEOUT", str(watch.NO_DESKTOP))
            await person.ask(Message("error", "", text), ok(desk.texts), seconds=60)
    return Result.SIGN_IN


async def session(who: Who, desk: Desk, person: Person, kept: Kept) -> Result:
    """From the sign-in to what the kiosk shows next. A session that drops is opened again without asking."""
    kept.code = ""
    try:
        return await _until_over(who, desk, person, kept)
    finally:
        await script_event("script.end", code=kept.code)


def _in_a_row(drops: int, last: Next, seconds: float) -> int:
    """The drops in a row, LAST counted. A session opened again on purpose is none, nor is a restart of Windows."""
    if last.how in (How.REOPENED, How.REBOOT):
        return drops
    return 1 if seconds >= LASTING else drops + 1


async def _until_over(who: Who, desk: Desk, person: Person, kept: Kept) -> Result:
    """One run after another, until the session is not opened again."""
    (desk.run / paths.CLOSED_BY_MANAGER).unlink(missing_ok=True)
    again, restarted, drops = False, False, 0
    while True:
        attempts = _Attempts(who, desk, person, kept, again=again)
        if restarted:
            attempts.after_restart()
        last = await attempts.run()
        kept.code = str(attempts.code) if attempts.code is not None and attempts.code >= 0 else ""
        match last.do:
            case Outcome.DROPPED:
                drops = _in_a_row(drops, last, attempts.seconds)
                if drops > DROPS:
                    events.event(f"too many drops in a row for {who.user}: back to the login")
                    return Result.SIGN_IN
                again, restarted = True, last.how is How.REBOOT
                await asyncio.sleep(2)
            case Outcome.UNAVAILABLE:
                if then := await attempts.unavailable():
                    return then
                again, restarted, drops = False, False, 0
            case _:
                return await _shown(last, who, desk, person, kept)
