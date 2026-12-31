"""The session of a sign-in: the attempts, the waits between them, the reconnections after a drop. What the end of a run
means is in after.py, what is waited for before one in waits.py, what goes on beside one in watch.py, the words in
tell.py."""

import asyncio
import enum
import random
import signal
from dataclasses import dataclass, field, replace

from .. import conf, connect, events, files, paths, proxy, redirect
from ..freerdp import Client, Desk, Who, arguments, environment, protected
from ..settings import central, values
from ..tasks import first
from . import after, log_archive, pace, shell_seen, tell, watch, where
from .access import Access, via
from .after import Attempt, Hand, How, Memory, Next, Outcome, Step
from .person import Message, Person, ok
from .progress import Stage
from .site_scripts import script_event
from .waits import HELD, Cancelled, Timed, Waits

ATTEMPTS = 8
ATTEMPTS_AGAIN = 40  # after a drop: the network is coming back
DROPS = 20  # in a row, where the attempts are not paced
LASTING = 300  # seconds: a session this long starts the count of the drops and the pauses of pace.Backoff again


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
        self.access = Access(asyncio.get_running_loop().time(), again=again)
        self.settings = conf.Layers(())  # of the last attempt
        self.avoid: set[str] = set()  # brokers that were no help
        self.lost = ""  # the machine of a session behind a broker that the network cut off
        self.prepared = self.vpn_down = False
        self.statuses = 0  # status PDUs heard in the last run

    @property
    def automatic(self) -> bool:
        """Attempts and reconnections made by themselves are on (AUTO_RETRY)."""
        return self.settings.get("AUTO_RETRY") != "off"

    @property
    def session_hosts(self) -> bool:
        """A session collection of RDS: the attempts made by themselves are paced."""
        return pace.session_hosts(self.settings.get("LOAD_BALANCE_INFO"))

    def after_restart(self) -> None:
        """Windows restarts: waited for as a machine that starts, no attempt of it has failed."""
        self.restarted = self.starting = self.memory.waiting = True
        self.heading = self.desk.texts.show("P_VMWAIT_T")

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    async def run(self) -> Next:
        try:
            last = await self._all()
        except Cancelled:
            last = Next(Outcome.SIGN_IN)
        self.access.end(last, self._now())
        return last

    async def _all(self) -> Next:
        if self.restarted:
            self.waits.restarting()
            await self.waits.machine(0, self.code, starting=True)
        while self.count < self.most:
            self.count += 1
            judged = await self._one()
            self.problem = judged.problem or self.problem
            if isinstance(judged.do, Outcome):
                return judged
            if not await self._then(judged):
                break
        found = f" ({self.found})" if self.found else ""
        events.event(
            f"desktop not available for {self.who.user} after {self.count} attempts: {self.problem}{found}"
            f"{tell.tag(*self.access.failure)}"
        )
        return Next(Outcome.UNAVAILABLE, problem=self.problem)

    async def _one(self) -> Next:
        """One attempt, with the network there."""
        settings = self.settings = conf.Layers.now()  # as they are now: central settings may come during a long wait
        self.access.via = via(settings, where.brokered(settings, self.who))
        start = self._now()
        below = await self.waits.network(settings)
        self.access.add("network", self._now() - start)
        if below:
            self.code = None
            self.access.failure = ("network", "NO_NETWORK" if below == "none" else "NO_ADDRESS")
            return await self.waits.no_network(below, self.count, self.most, tell.tag(*self.access.failure))
        if not self.prepared and not self.again:
            self.prepared = True
            start = self._now()
            self.vpn_down, woken = await self.waits.prepare(settings)
            self.access.add("network", self._now() - start)
            self.access.wol = bool(woken)
            if woken == "woke":
                self.memory.woken_at = self._now()
                self.starting, self.heading = True, self.desk.texts.show("P_WINSTART_T")
        return await self._judge(settings)

    async def _then(self, judged: Next) -> bool:
        """The wait before another attempt; False = there is none."""
        match judged.do:
            case Step.SPENT:
                return False
            case do if do is Step.GIVE_UP or not self.automatic:
                self.access.at_once = True
                return False
            case Step.PACE:
                await self.waits.pause(pace.spread(judged.pause, random.random()), self.heading)
            case Step.WAIT:
                starting = judged.how is How.STARTING
                why = tell.tag(*self.access.failure)
                if not await self.waits.machine(judged.pause, self.code, starting=starting, why=why):
                    return False
                self.count -= 1
            case Step.HOLD:
                self.starting, self.heading = True, self.desk.texts.show(HELD[judged.reason][0])
                await self.waits.hold(judged.pause, judged.reason, self.memory)
                self.count -= 1
            case Step.RETRY:
                await asyncio.sleep(judged.pause)
        return True

    async def _judge(self, settings: conf.Layers) -> Next:
        """One run of FreeRDP and what its end means."""
        fallback = values.words(settings.get("BROKER_FALLBACK"))
        broker = self.who.host or connect.broker_for(self.count, settings.get("BROKER"), fallback, tuple(self.avoid))
        run, asked = await self._attempt(settings, broker)
        self.seconds, self.code = run.seconds, run.end.code

        async def still_there() -> bool:
            return bool(asked) and await connect.still_there(*values.host_port(asked))

        judged = await after.judge(run, self.memory, self._now(), still_there)
        if not self.memory.waiting:
            self.waits.machine_since = None
        judged = self._located(judged, run, asked)
        if isinstance(judged.do, Outcome):
            if text := tell.ended(self.who, judged, run, settings.get("SIGNIN_LOCK")):
                events.event(text)
            if judged.do in (Outcome.REFUSED, Outcome.STOPPED):
                events.event(f"no desktop for {self.who.user}{tell.tag(*self.access.failure)}")
            return judged
        if judged.do is Step.HOLD:
            self.answered = (broker, self.server) if judged.problem == "vm" else ("", "")
            return judged
        return await self._not_open(judged, run, broker, settings)

    def _located(self, judged: Next, run: Attempt, machine: str) -> Next:
        """Where this attempt stopped and why, and the machine to look for after a drop. A stop from here carries
        them: it is said at once."""
        self.lost = where.cut_off(judged, run, machine)
        if where.opened(run):
            return judged
        phase, reason = self.access.failure = where.of(judged, run, self.statuses, vpn_down=self.vpn_down)
        return replace(judged, why=phase, reason=reason) if judged.do is Outcome.STOPPED else judged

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
                head = f"attempt {self.count} for {user} on {broker}"
                other = self.server if self.server != broker else ""
                where.failed(judged, run, head, other, self.access.failure)
            if judged.how is How.OTHER_BROKER and judged.do is Step.RETRY:
                self.avoid.add(broker)
                return where.other_broker(judged, self.avoid, self.who.host, settings)
            if where.to_check(judged, settings, done=bool(self.found) or self.again):
                return await self._check(judged, broker, run, settings)
        return judged

    async def _check(self, judged: Next, broker: str, run: Attempt, settings: conf.Layers) -> Next:
        t = self.desk.texts
        with self.person.busy(t.show("HX_CHECK_T"), t.show("HX_CHECKING", broker)):
            self.found = await connect.diagnose(broker)
        events.event(f"connection check of {broker}: {self.found}")
        # a computer that does not answer, asked once, is not asked again; with one PC any clear cause ends the
        # attempts at once; with a domain the brokers may come back
        silent = not run.brokered and self.found in ("off", "far")
        if silent or (central.setup_kind(settings) != "domain" and self.found != "rdp-answers"):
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
        self.statuses = progress.statuses
        if not self.access.written:
            self.access.run(progress, self._now())
        machine = files.value(run / paths.SESSION_SERVER)
        seconds = self._now() - progress.reached[Stage.STARTED]
        await log_archive.keep(settings, freerdp, self.who.secret, {
            "seconds": round(seconds), "code": end.code, "error": end.words, "attempt": self.count,
            "reconnection": self.again, "broker": broker, "server": self.server, "computer": machine,
        })  # fmt: skip
        hand = hand or await watch.ended_by_others(end, settings, run, machine or self.server)
        asked = "" if settings.get("RDP_GATEWAY") or proxy.rdp(settings, broker) else machine
        known = bool(asked) and shell_seen.seen(asked)
        if asked and progress.stage >= Stage.DESKTOP and not known:
            shell_seen.remember(asked)
        tell.session_quality(self.who.user, progress.traffic, self._now())
        return Attempt(
            end,
            progress.stage,
            seconds,
            hand,
            close_button=settings.get("SESSION_BAR") == "on",
            knows_desktop=known,
            reconnection=self.again,
            brokered=where.brokered(settings, self.who),
            vm_starting=progress.vm_starting,
            session_hosts=pace.session_hosts(settings.get("LOAD_BALANCE_INFO")),
        ), asked

    async def _connect(self, freerdp: Client, settings: conf.Layers, broker: str) -> Hand | None:
        """The screen of the attempt, until the window of the session or the end."""
        t = self.desk.texts
        other = f", {broker}" if broker != self.who.computer(settings) else ""
        counted = "" if self.starting else f"  ({t.show('P_ATTEMPT', str(self.count))}{other})"
        words = f"{self.heading}{counted}"
        with self.person.busy(t.show("P_TITLE"), words, t.show("CANCEL")) as screen:
            # during a wait the time waited goes on the screen of its attempts too
            busy = Timed(screen, t, self.waits.since(self.memory))
            busy.say(words, 8)
            try:
                async with asyncio.timeout(watch.NO_DESKTOP) as limit:

                    async def opening() -> None:
                        await self._start(freerdp, settings, broker)
                        await watch.to_window(freerdp, busy, self.desk, limit, self.memory.preparing_since)

                    return await first(watch.button(busy), opening(), busy.run())
            except TimeoutError:
                events.event(f"connection of {self.who.user}: no desktop after {watch.NO_DESKTOP} s, stopped")
                return Hand.TIMEOUT

    async def _start(self, freerdp: Client, settings: conf.Layers, broker: str) -> None:
        """What FreeRDP needs, made ready, and FreeRDP started."""
        who, run = self.who, self.desk.run
        devices = await redirect.gather(settings, self.kept.reclaimed)
        start = self._now()
        self.server = await self._server(settings, broker)
        self.access.add("name", self._now() - start)
        desk = replace(self.desk, tcp_only=(run / paths.UDP_STALLED).exists())
        if settings.get("MULTIMON") != "off" and desk.monitors > 1 and not desk.apart:
            events.event(
                f"screen: {desk.monitors} monitors show the same picture (X started them as a clone): the "
                "session on one screen"
            )
        events.event(f"sound: {await redirect.sound()}")
        (run / paths.SESSION_USER).write_text(f"{who.user}\n")
        env = environment(settings, who, run)
        freerdp.progress.begin(self._now())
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
        self.access.run(freerdp.progress, self._now())
        self.access.write("ok", self._now())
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
        phase, reason = self.access.failure
        cause = tell.Cause(self.problem, self.found, self.code, phase=phase, reason=reason)
        cause = replace(cause, before="E_NOTRESTORED") if self.again else cause
        if self.again or not self.found or central.setup_kind(conf.Layers.now()) == "domain":
            # where the attempts were paced or are off, the next one is for the person to ask
            retry = self.memory.backoff.used > 0 or not self.automatic
            if not await tell.failed(self.person, self.desk, self.who, cause, retry):
                return Result.SIGN_IN
            events.event(f"desktop of {self.who.user}: trying again, asked at the device")
            return None
        self.kept.helped = self.found
        computer = self.who.computer(conf.Layers.now())
        match await tell.help_screen(self.person, self.desk, computer, self.found, cause):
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
            text = tell.stopped(desk.texts, last.why, last.reason)
            await person.ask(Message("error", "", text), ok(desk.texts), seconds=60)
    return Result.SIGN_IN


async def session(who: Who, desk: Desk, person: Person, kept: Kept) -> Result:
    """From the sign-in to what the kiosk shows next. A session that drops is opened again without asking."""
    kept.code = ""
    try:
        return await _until_over(who, desk, person, kept)
    finally:
        await script_event("script.end", code=kept.code)


async def _lost(attempts: _Attempts, backoff: pace.Backoff) -> Result | bool:
    """A session dropped and not opened by itself: asked. False = connect again, as a new start."""
    if not await attempts.waits.ask_again("T_DROPPED"):
        return Result.SIGN_IN
    backoff.lasted()
    return False


async def _reopen(last: Next, attempts: _Attempts, backoff: pace.Backoff) -> Result | bool:
    """A session dropped: what the kiosk shows instead of opening it again, or, once it is time to, whether the next
    attempts are a reconnection (false: the person asked). Opened again from here on purpose and a restart of Windows
    are no drop."""
    counted = last.how not in (How.REOPENED, How.REBOOT)
    if last.how is not How.REOPENED and not attempts.automatic:
        events.event(f"AUTO_RETRY is off: session of {attempts.who.user} not opened again by itself")
        return await _lost(attempts, backoff) if counted else Result.SIGN_IN
    if not attempts.session_hosts:
        if counted:
            backoff.drops = 1 if attempts.seconds >= LASTING else backoff.drops + 1
        if backoff.drops > DROPS:
            events.event(f"too many drops in a row for {attempts.who.user}: back to the login")
            return Result.SIGN_IN
        await asyncio.sleep(2)
        if attempts.lost and await attempts.waits.gone_for_good(attempts.settings, attempts.lost):
            return Result.SIGN_IN
        return True
    pause: float | None = 0
    if counted:
        if attempts.seconds >= LASTING:
            backoff.lasted()
        pause = backoff.dropped()
    if pause is None:
        events.event(f"too many drops in a row for {attempts.who.user}: not opened again by itself")
        return await _lost(attempts, backoff)
    await asyncio.sleep(2)
    if attempts.lost and await attempts.waits.gone_for_good(attempts.settings, attempts.lost):
        return Result.SIGN_IN
    if pause:
        heading = attempts.desk.texts.show("P_RECONNECTING")
        try:
            await attempts.waits.pause(pace.spread(pause, random.random()), heading)
        except Cancelled:
            return Result.SIGN_IN
    return True


async def _until_over(who: Who, desk: Desk, person: Person, kept: Kept) -> Result:
    """One run after another, until the session is not opened again."""
    (desk.run / paths.CLOSED_BY_MANAGER).unlink(missing_ok=True)
    again, restarted, backoff = False, False, pace.Backoff()
    while True:
        attempts = _Attempts(who, desk, person, kept, again=again)
        attempts.memory.backoff = backoff
        if restarted:
            attempts.after_restart()
        last = await attempts.run()
        kept.code = str(attempts.code) if attempts.code is not None and attempts.code >= 0 else ""
        match last.do:
            case Outcome.DROPPED:
                then = await _reopen(last, attempts, backoff)
                if isinstance(then, Result):
                    return then
                again, restarted = then, last.how is How.REBOOT
            case Outcome.UNAVAILABLE:
                if result := await attempts.unavailable():
                    return result
                again, restarted, backoff = False, False, pace.Backoff()
            case _:
                return await _shown(last, who, desk, person, kept)
