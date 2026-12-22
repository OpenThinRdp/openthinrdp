"""The session of a sign-in: the attempts, the waits between them, the reconnections after a drop. What the end of a run means is in
after.py, what goes on beside one in watch.py, what is said when no desktop comes in tell.py."""
import asyncio
import enum
import signal
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from .. import client, conf, connect, redirect
from ..events import event
from ..freerdp import Client, Desk, Who, arguments, card_environment
from ..settings import central, values
from ..tasks import first
from . import after, tell, watch
from .after import Attempt, Hand, Next, Outcome, Step
from .person import Button, Person
from .progress import End, Progress, Stage

ATTEMPTS = 8
ATTEMPTS_AGAIN = 40         # after a drop: the network is coming back
NETWORK_WAIT = 120          # seconds for an address, with the cable in or the Wi-Fi on
MACHINE_WAIT = 1200         # seconds for a machine that restarts or installs updates
DROPS = 20                  # in a row
LASTING = 300               # seconds: a session this long starts the count of the drops again


class Result(enum.Enum):
    """What the kiosk does next."""
    OVER = "ended on purpose: the page of its end"
    ELSEWHERE = "taken by another device: asked what to do"
    SIGN_IN = "the sign-in screen"
    ADDRESS = "the settings, to change the address"


@dataclass
class Kept:
    """What stays from one sign-in to the next while the kiosk runs."""
    by_server_at: float = float("-inf")                 # after.Memory's
    reclaimed: set[str] = field(default_factory=set)    # USB devices given back to their driver
    helped: str = ""                                    # the connection help shown last: a desktop after it is counted


def duration(seconds: float) -> str:
    return f"{int(seconds)} s" if seconds < 120 else f"{int(seconds) // 60} min"


def _error(end: End) -> str:
    """Why, in FreeRDP's words."""
    return end.info_name if end.info else end.error


def _shell_seen() -> Path:
    """The machines that tell when the desktop of the user is ready: only there does its silence mean it was not."""
    return Path.home() / ".openthinrdp-shell-seen"


def _seen(machine: str) -> bool:
    try:
        return machine in _shell_seen().read_text().splitlines()
    except OSError:
        return False


class _Tries:
    """The attempts until the session ends for good, or drops."""

    def __init__(self, who: Who, desk: Desk, person: Person, kept: Kept, *, again: bool) -> None:
        self.who, self.desk, self.person, self.kept, self.again = who, desk, person, kept, again
        self.memory = after.Memory(by_server_at=kept.by_server_at)
        self.count = 0
        self.most = ATTEMPTS_AGAIN if again else ATTEMPTS
        self.heading = desk.texts.show("P_RECONNECTING" if again else "P_CONNECTING")
        self.problem = ""                       # why there is no desktop, for the last screen
        self.found = ""                         # by the connection check
        self.code: int | None = None
        self.seconds = 0.0                      # of the last run
        self.server = ""                        # the name FreeRDP was given
        self.pin = ("", "")                     # a broker whose machine was not ready, and the name it was reached by
        self.waiting_since: float | None = None
        self.waiting_said = 0.0
        self.network_since: float | None = None

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    async def run(self) -> Next:
        while self.count < self.most:
            self.count += 1
            settings = conf.Layers()            # as they are now: central settings may come during a long wait
            judged = await self._network(settings)
            if not judged:
                if self.count == 1 and not self.again and not await self._wake(settings):
                    return Next(Outcome.SIGN_IN)
                judged = await self._judge(settings)
            self.problem = judged.problem or self.problem
            match judged.do:
                case Outcome():
                    return judged
                case Step.GIVE_UP:
                    break
                case Step.WAIT:
                    if not await self._wait_for_machine():
                        break
                    self.count -= 1
                case Step.RETRY:
                    await asyncio.sleep(judged.pause)
        found = f" ({self.found})" if self.found else ""
        event(f"desktop not available for {self.who.user} after {self.count} attempts: {self.problem}{found}")
        return Next(Outcome.UNAVAILABLE, problem=self.problem)

    async def _network(self, settings: conf.Layers) -> Next | None:
        """None = there is one. With the cable in or the Wi-Fi on the address is on its way (DHCP, a switch port that passes traffic
        30 s after the link): waited for, up to 2 minutes in all, and the attempts do not count."""
        below = await connect.network(settings)
        if below and below != "none" and self.network_since is None:
            self.network_since = self._now()
            what = "Wi-Fi on, not connected yet" if below == "wifi" else "cable connected, no address yet"
            event(f"attempt {self.count} for {self.who.user}: {what}: waiting for the network up to 2 min")
        if below and below != "none" and self._now() - self.network_since < NETWORK_WAIT:
            t = self.desk.texts
            message = "P_WIFIWAIT" if below == "wifi" else "P_ADDRWAIT"
            with self.person.busy(t.show("P_NETWAIT_T"), t.show(message, "0"), t.show("CANCEL")) as busy:
                while below and (waited := self._now() - self.network_since) < NETWORK_WAIT:
                    busy.say(t.show(message, str(int(waited))), int(waited * 100 / NETWORK_WAIT))
                    if await watch.pressed(busy, 1):
                        event(f"waiting for the network cancelled by the user after {int(waited)} s")
                        return Next(Step.GIVE_UP, problem="noaddr")
                    below = await connect.network(settings)
            if not below:
                event(f"network ready after {int(self._now() - self.network_since)} s of waiting")
        return await self._no_network(below) if below else None

    async def _no_network(self, below: str) -> Next:
        t = self.desk.texts
        problem, what, key = (("net", "no cable and no Wi-Fi", "P_NONET") if below == "none"
                              else ("noaddr", "no address after 2 min", "P_NOADDR"))
        self.code = None
        event(f"attempt {self.count} for {self.who.user}: no network ({what})")
        await self.person.ask("warn", t.show("E_NET"), t.show(key, str(self.count), str(self.most)), seconds=5)
        return Next(Step.RETRY, problem=problem)

    async def _wake(self, settings: conf.Layers) -> bool:
        """In a workgroup a PC that does not answer gets a Wake-on-LAN packet and a wait. False = cancelled by the user."""
        if central.setup_kind(settings) != "workgroup":
            return True
        host, port = connect.address(self.who.host or settings.get("BROKER"))
        mac = connect.wake_mac(settings, self.who.host or settings.get("BROKER"))
        if not mac or await connect.port_state(host, port, 2) == "open":
            return True
        asked = settings.get("WAKE_WAIT")
        most = int(asked) if asked.isdigit() and len(asked) <= 6 else 120
        event(f"{host} does not answer on port {port}: Wake-on-LAN to {mac}, waiting up to {most} s")
        t, start, unsent = self.desk.texts, self._now(), False
        with self.person.busy(t.show("P_WAKE_T"), t.show("P_WAKE", host), t.show("CANCEL")) as busy:
            while self._now() - start < most:
                if not connect.magic(mac) and not unsent:
                    unsent = True
                    event(f"Wake-on-LAN: the packet could not be sent to {mac}")
                if await watch.pressed(busy, 10):
                    event("Wake-on-LAN wait cancelled by the user")
                    return False
                if await connect.port_state(host, port, 2) == "open":
                    event(f"{host} woke up after {int(self._now() - start)} s")
                    await asyncio.sleep(5)
                    return True
        event(f"{host} still not answering after {most} s: connecting anyway")
        return True

    async def _wait_for_machine(self) -> bool:
        """The broker answers and the machine refuses the desktop: it restarts or installs updates. One wait of 20 s; False = give up."""
        now, user = self._now(), self.who.user
        if self.waiting_since is None:
            self.waiting_since = self.waiting_said = now
            event(f"desktop of {user} not ready: the broker answers, the virtual machine does not (restarting or updating): waiting up to 20 min")
        minutes = int(now - self.waiting_since) // 60
        if now - self.waiting_since >= MACHINE_WAIT:
            event(f"desktop of {user} still not ready after {minutes} min: giving up")
            return False
        if now - self.waiting_said >= 300:
            self.waiting_said = now
            event(f"desktop of {user}: still waiting for the virtual machine ({minutes} min)")
        t = self.desk.texts
        with self.person.busy(t.show("P_VMWAIT_T"), t.show("P_VMWAIT", str(minutes)), t.show("CANCEL")) as busy:
            if await watch.pressed(busy, 20):
                event(f"waiting for the desktop of {user} cancelled by the user after {minutes} min")
                return False
        return True

    async def _judge(self, settings: conf.Layers) -> Next:
        """One run of FreeRDP and what its end means."""
        broker = connect.broker_for(self.count, settings.get("BROKER"), values.words(settings.get("BROKER_FALLBACK")))
        broker = self.who.host or broker
        run, machine = await self._attempt(settings, broker)
        self.seconds, self.code = run.seconds, run.end.code
        loop, now = asyncio.get_running_loop(), self._now()

        def still_there() -> bool:
            # through a gateway the machine cannot be asked: its end counts as an ending
            if settings.get("RDP_GATEWAY") or not machine:
                return False
            return asyncio.run_coroutine_threadsafe(connect.still_there(*connect.address(machine)), loop).result()

        judged = await asyncio.to_thread(after.after, run, self.memory, now, still_there)
        if not self.memory.waiting:
            self.waiting_since = None
        if isinstance(judged.do, Outcome):
            if text := self._ended(judged.do, run, settings, reconnected_once=self.memory.by_server_at == now):
                event(text)
            return judged
        return await self._not_open(judged, run, broker, settings)

    def _ended(self, outcome: Outcome, run: Attempt, settings: conf.Layers, *, reconnected_once: bool) -> str:
        """The event of a session that ended or dropped."""
        user, lasted, code = self.who.user, duration(run.seconds), run.end.code
        why, error = after.reason(run.end), _error(run.end)
        match outcome:
            case Outcome.SIGN_IN:
                left = f"session of {user} left the device after {lasted}: "
                return {Hand.CANCEL: f"connection of {user} cancelled with the button after {int(run.seconds)}s",
                        Hand.MANAGER: f"session of {user} disconnected from the manager after {lasted}",
                        Hand.BADGE: f"{left}a badge was shown",
                        Hand.AWAY: f"{left}{settings.get('SIGNIN_LOCK')} minutes without keyboard and mouse"}.get(run.hand, "") if run.hand else ""
            case Outcome.OVER if run.hand is Hand.KEY or run.close_button and "CONNECT_CANCELLED" in run.end.error:
                return f"session of {user} ended after {lasted} (closed on the device with {'the key' if run.hand else 'the bar'})"
            case Outcome.OVER:
                return f"session of {user} ended after {lasted} ({why}, code {code})"
            case Outcome.ELSEWHERE if code == after.OTHER_CONNECTION:
                return f"session of {user} taken over by another device after {lasted} (code {code}): no reconnection"
            case Outcome.ELSEWHERE:
                return (f"session of {user} disconnected after {lasted} while its VM still runs (code {code}): "
                        "taken over by another device or disconnected on the server, no reconnection")
            case Outcome.DROPPED if reconnected_once:
                return f"session of {user} closed by the server {lasted} after the automatic reconnection (code {code}): reconnecting once more"
            case Outcome.DROPPED:
                return f"session of {user} DROPPED after {lasted} ({why}, code {code}): reconnecting{f' - {error}' if error else ''}"
        return ""                   # refused and stopped are said elsewhere

    async def _not_open(self, judged: Next, run: Attempt, broker: str, settings: conf.Layers) -> Next:
        """No session for the person: said, the next screen's words, and the cause looked for once."""
        t, user, code = self.desk.texts, self.who.user, run.end.code
        retrying = f"{t.show(tell.FAILED.get(judged.problem, tell.FAILED['other'])[0])}, {t.show('P_RETRY')}"
        error = _error(run.end)
        suffix = f" - {error}" if error else ""
        if run.hand is Hand.NO_UDP:
            self.heading = retrying
            event(f"UDP only: the session of {user} runs without UDP, closed")
        elif run.stage >= Stage.WINDOW and not (code == after.BY_THE_SERVER and run.seconds < after.EARLY):
            if judged.why.startswith("dropped"):
                event(f"session of {user} dropped after {duration(run.seconds)} before the desktop was ready (code {code}): trying again{suffix}")
            elif judged.why:
                event(f"session of {user} closed by the server (code {code}) {duration(run.seconds)} after it started, "
                      "before the desktop was ready: the VM is restarting, signing in again")
        else:
            self.heading = retrying
            # the next attempts go to the broker that answered: the alias would pick one at random
            self.pin = (broker, self.server) if judged.problem == "vm" else ("", "")
            if self.waiting_since is None:
                if judged.problem == "vm":
                    other = f" {self.server}" if self.server != broker else ""
                    error = f"the broker{other} answered, the virtual machine was not ready{suffix}"
                event(f"attempt {self.count} for {user} on {broker} failed after {int(run.seconds)}s "
                      f"(code {code}, {judged.problem}): {error or 'no error logged'}")
            if not self.found and not self.again and judged.do is Step.RETRY and judged.problem in ("dns", "broker", "other"):
                return await self._check(judged, broker, settings)
        return judged

    async def _check(self, judged: Next, broker: str, settings: conf.Layers) -> Next:
        t = self.desk.texts
        with self.person.busy(t.show("HX_CHECK_T"), t.show("HX_CHECKING", broker)):
            self.found = await connect.diagnose(broker)
        event(f"connection check of {broker}: {self.found}")
        # with one PC a clear cause ends the attempts at once; with a domain the brokers may come back
        if central.setup_kind(settings) != "domain" and self.found != "rdp-answers":
            return Next(Step.GIVE_UP, problem=judged.problem)
        return judged

    async def _attempt(self, settings: conf.Layers, broker: str) -> tuple[Attempt, str]:
        """One run of FreeRDP, and the machine it reached ("address:port")."""
        run = self.desk.run
        freerdp = Client(run / "kiosk.log")
        for name in ("kiosk.vm", "kiosk.quality"):
            (run / name).unlink(missing_ok=True)
        try:
            hand = await self._connect(freerdp, settings, broker)
            if not hand and freerdp.progress.stage >= Stage.WINDOW:
                hand = await self._session(freerdp, settings, broker)
            if hand:            # ended from here; one that ends by itself keeps its own exit code
                await freerdp.stop(signal.SIGTERM if hand in (Hand.BADGE, Hand.AWAY) else signal.SIGKILL)
            end = await freerdp.wait()
        finally:
            await freerdp.stop()
            (run / "kiosk.user").unlink(missing_ok=True)
            await watch.release_usb()
        hand = hand or self._ended_by_others(freerdp, settings)
        progress = freerdp.progress
        machine = (run / "kiosk.vm").read_text().strip() if (run / "kiosk.vm").is_file() else ""
        known = bool(machine) and not settings.get("RDP_GATEWAY") and _seen(machine)
        if machine and not settings.get("RDP_GATEWAY") and progress.stage >= Stage.DESKTOP and not known:
            with _shell_seen().open("a") as seen:
                seen.write(f"{machine}\n")
        self._quality(progress)
        return Attempt(end, progress.stage, self._now() - progress.reached[Stage.STARTED], hand,
                       close_button=settings.get("SESSION_BAR") == "on", knows_desktop=known, reconnection=self.again), machine

    def _ended_by_others(self, freerdp: Client, settings: conf.Layers) -> Hand | None:
        """FreeRDP ended: who else had a part in it, from the flags they leave, or its log."""
        run = self.desk.run
        # the key of SESSION_CLOSE_KEY (rdp-action.sh), an administrator from the manager
        for name, hand in (("kiosk.userclose", Hand.KEY), ("kiosk.disconnect", Hand.MANAGER)):
            if (run / name).exists():
                (run / name).unlink()
                return hand
        if not freerdp.udp_broke():
            return None
        if settings.get("TRANSPORT") == "udp":
            return Hand.NO_UDP
        event("watchdog: FreeRDP received nothing over UDP: the tunnel broke down, TCP until the device restarts")
        (run / "kiosk.udpstall").touch()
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
                event(f"connection of {self.who.user}: no desktop after {watch.NO_DESKTOP} s, stopped")
                return Hand.TIMEOUT

    async def _start(self, freerdp: Client, settings: conf.Layers, broker: str) -> None:
        """What FreeRDP needs, made ready, and FreeRDP started."""
        who, run = self.who, self.desk.run
        devices = await redirect.gather(settings, self.kept.reclaimed)
        self.server = await self._server(settings, broker)
        desk = replace(self.desk, tcp_only=(run / "kiosk.udpstall").exists())
        if settings.get("MULTIMON") != "off" and desk.monitors > 1 and not desk.apart:
            event(f"screen: {desk.monitors} monitors show the same picture (X started them as a clone): the session on one screen")
        event(f"sound: {await redirect.sound()}")
        if devices.held:        # a device that hangs while Windows starts it must not hold up the display (usb-hold.sh)
            await client.request("usb.hold", ids=list(devices.held))
        (run / "kiosk.user").write_text(f"{who.user}\n")      # who the session is for: the report, the power off hours, the jobs
        environment = card_environment(run) if who.kind == "cert" else {}
        await freerdp.start(arguments(settings, who, self.server, desk, devices), environment)

    async def _server(self, settings: conf.Layers, broker: str) -> str:
        """Kerberos needs the server's own name (connect.krb_host)."""
        if self.who.kind != "cert" and settings.get("RDP_AUTH") == "ntlm":
            return broker
        before = self.pin[1] if self.pin[0] == broker else ""
        server = before or await connect.krb_host(broker)
        if server != broker:
            event(f"broker {broker}: connecting to {server} (Kerberos{', the broker that answered before' if before else ''})")
        return server

    async def _session(self, freerdp: Client, settings: conf.Layers, broker: str) -> Hand | None:
        """The window is on the screen: an open session from now on, whatever happens next."""
        while not self.desk.badges.empty():                          # a badge read while it connected does not end it
            self.desk.badges.get_nowait()
        event(f"session of {self.who.user} opened (broker {broker})")
        if self.kept.helped:
            event(f"connected after the connection help ({self.kept.helped})")
            self.kept.helped = ""
        self._times(freerdp.progress)
        name, port = freerdp.progress.server or (self.server, connect.RDP_PORT)
        address = (await connect.addresses(name) or [name])[0]
        (self.desk.run / "kiosk.vm").write_text(f"[{address}]:{port}\n" if ":" in address else f"{address}:{port}\n")
        with self.desk.window():
            if not self.who.kind:
                await self._remember(settings, address)
            udp_only = settings.get("TRANSPORT") == "udp" and not settings.get("RDP_GATEWAY")
            return await watch.opened(freerdp, self.who, self.desk, self.person, settings, udp_only=udp_only)

    def _times(self, progress: Progress) -> None:
        """The broker, the machine made ready, Windows until the window. One PC alone has no machine to wait for."""
        reached = progress.reached
        start, broker, window = reached[Stage.STARTED], reached[Stage.ANSWERED], reached[Stage.WINDOW]
        moved = reached[Stage.MOVED] if reached[Stage.MOVED] != window else broker
        event(f"sign-in of {self.who.user}: {window - start:.1f} s (broker {broker - start:.1f} s, VM {moved - broker:.1f} s, "
              f"Windows {window - moved:.1f} s){', reconnection' if self.again else ''}")

    def _quality(self, progress: Progress) -> None:
        """The quality of the session, for the manager (Experience): from 30 s of it on."""
        traffic = progress.traffic
        if traffic.samples < 6 or not traffic.first:
            return
        seconds = self._now() - traffic.first[0]
        average = int(traffic.received * 8 / 1000 / max(seconds, 1))
        event(f"session quality of {self.who.user}: latency {traffic.delay_total / traffic.samples:.1f} ms (max {traffic.delay_most:.1f} ms), "
              f"{average} kbit/s average (peak {traffic.peak} kbit/s), {duration(seconds)}, over {'UDP' if traffic.udp else 'TCP'}")

    async def _remember(self, settings: conf.Layers, address: str) -> None:
        """The desktop opened: the password kept (remember.sh decides), and in a workgroup the MAC of the PC learnt for Wake-on-LAN."""
        if settings.get("REMEMBER_PASSWORD") == "on":
            await client.request("password.keep", user=self.who.user, password=self.who.secret)
        if central.setup_kind(settings) != "workgroup" or (not self.who.host and settings.get("WAKE_MAC")):
            return
        if mac := await connect.learnable_mac(address):
            await client.request("wake.learn", host=self.who.host or settings.get("BROKER"), mac=mac)

    async def unavailable(self) -> Result | None:
        """No desktop after the attempts: said. None = try again."""
        if self.again:
            await tell.failed(self.person, self.desk, self.who, self.problem, self.found, self.code, before="E_NOTRESTORED")
            return Result.SIGN_IN
        if not self.found or central.setup_kind(conf.Layers()) == "domain":
            await tell.failed(self.person, self.desk, self.who, self.problem, self.found, self.code)
            return Result.SIGN_IN
        self.kept.helped = self.found
        match await tell.help_screen(self.person, self.desk, self.who, self.found, self.code):
            case "retry":
                event("connection help: trying again")
                return None
            case "address":
                event("connection help: changing the address")
                return Result.ADDRESS
        return Result.SIGN_IN


async def session(who: Who, desk: Desk, person: Person, memory: Kept) -> Result:
    """From the sign-in to what the kiosk shows next. A session that drops is opened again without asking."""
    settings = conf.Layers()
    for name in ("kiosk.disconnect", "kiosk.userclose"):
        (desk.run / name).unlink(missing_ok=True)
    if settings.get("TRANSPORT") == "udp" and settings.get("RDP_GATEWAY"):
        event("TRANSPORT=udp with an RD Gateway: TCP used (FreeRDP carries no UDP through a gateway)")
    again, drops = False, 0
    while True:
        tries = _Tries(who, desk, person, memory, again=again)
        last = await tries.run()
        memory.by_server_at = tries.memory.by_server_at
        match last.do:
            case Outcome.DROPPED:
                drops = 1 if tries.seconds >= LASTING else drops + 1
                if drops > DROPS:
                    event(f"too many drops in a row for {who.user}: back to the login")
                    return Result.SIGN_IN
                again = True
                await asyncio.sleep(2)
            case Outcome.UNAVAILABLE:
                if then := await tries.unavailable():
                    return then
                again, drops = False, 0
            case Outcome.OVER:
                return Result.OVER
            case Outcome.ELSEWHERE:
                return Result.ELSEWHERE
            case Outcome.REFUSED:
                if shown := await tell.refused(person, desk, who, last.problem, last.why):
                    memory.helped = shown
                return Result.SIGN_IN
            case Outcome.STOPPED:
                text = desk.texts.show("E_TIMEOUT", str(watch.NO_DESKTOP))
                await person.ask("error", "", text, [Button("ok", desk.texts.show("OK"), main=True)], seconds=60)
                return Result.SIGN_IN
            case _:
                return Result.SIGN_IN
