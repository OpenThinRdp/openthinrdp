"""What to do when FreeRDP has ended: the rules, and nothing else. No screen, no network, no clock in here.

The exit codes (measured on Windows 10, 11, Server 2016 to 2025): inside a session the code is why the server ended it.
12 = Disconnect or Sign out in the Start menu. 1 = the machine shuts down or restarts, an administrator disconnected the
session, or (Windows 11) another device took it: whether the machine still answers tells them apart. 5 = another device
took it. 147 = the connection broke. 255 with the reason 0x19 = Windows shuts down: over, as a sign out. 0x1A = it
restarts: opened again once it is back.

Before a desktop the waits come from what is heard, not from a clock alone: the status PDUs of a broker at work, the
errors a broker or an RD Gateway declares, a PC that Wake-on-LAN has just started. With a session collection of RDS
the time to become active run out starts the wait for a machine only when the broker has said it is starting one; else,
and after a drop, the attempts made by themselves come after growing pauses and are few: many devices insisting do not
help a server that cannot open sessions (pace.py). Elsewhere a time run out behind a broker is a machine starting."""

import enum
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from .pace import Backoff
from .phases import authenticated, gateway, phase
from .phases import reason as name_of
from .progress import End, Stage

REFUSED = {
    132: "INVALID",
    134: "INVALID",
    154: "INVALID",
    135: "LOCKED",
    148: "EXPIRED",
    149: "EXPIRED",
    152: "EXPIRED",
    151: "DISABLED",
    153: "DISABLED",  # CLIENT_REVOKED: Kerberos refuses a disabled or locked account
    157: "DISABLED",
    155: "DENIED",
    156: "DENIED",
    158: "DENIED",
    159: "DENIED",
}
ON_PURPOSE = {
    0: "closed",
    1: "VM shut down or disconnected by an administrator",
    2: "disconnected by an administrator",
    3: "idle timeout",
    11: "user disconnect or sign out",
    12: "user disconnect or sign out",
}
UNEXPECTED = {137: "killed (watchdog or kill -9)", 147: "network lost"}
OTHER_CONNECTION, BY_THE_SERVER, SERVER_REASON, CANCELLED = 5, 1, 255, 145
SHUTTING_DOWN, RESTARTING = 0x19, 0x1A  # as the server says it, and FreeRDP's events repeat it
NO_NAME, NO_BROKER = {139, 140}, {131, 133, 141, 142, 143, 147, 150}
NOT_ACTIVATED = "ERRCONNECT_ACTIVATION_TIMEOUT"

EARLY = 20  # seconds: an end by the server before this is an attempt that failed, not a session
YOUNG = 90  # seconds: a machine that is still starting drops its first sessions within this
STARTING = 300  # seconds: a machine that restarts to finish its updates does it within this
EARLY_ENDS = 3  # times a machine may do that before it is taken for an administrator who switches it off
WITHOUT_UDP = 3  # sessions without UDP, when only UDP is allowed, before it is said
SERVER_AGAIN = 300  # seconds in which an end by the server after a reconnection counts as a drop only once
SOON_AFTER_RECONNECTION = 120  # seconds: an end by the server within them may be the server closing the session again

PREPARING = 300  # seconds for a broker that keeps saying it works, without sending the device on
GATEWAY_TARGET = 180  # seconds for a computer the RD Gateway cannot reach
WOKEN = 120  # seconds for Windows to finish starting once the port of a PC just woken answers
WOKEN_PAUSES = (10, 20, 30)

# ERRINFO_CB_... (MS-RDPBCGR 2.2.5.1.1). The machine on its way: LOADING_DESTINATION, ONLINE_VM_WAKE, ONLINE_VM_BOOT,
# ONLINE_VM_BOOT_TIMEOUT
CB_ON_ITS_WAY = (0x402, 0x405, 0x406, 0x411)
CB_NOT_FOUND, CB_NO_ADDRESS = 0x400, 0x407
CB_ONCE_MORE = (0x404, 0x412)  # REDIRECTING_TO_DESTINATION, SESSMON_FAILED
CB_FINAL = (0x408, 0x409, 0x410)  # POOL_NOT_FREE, CONNECTION_CANCELLED, INVALID_SETTINGS
TRANSIT_PAUSE = 12  # seconds between two attempts on a machine on its way

GW_TARGET = "PROXY_TS_CONNECTFAILED"  # the gateway cannot reach the computer: switched off, seen from outside
GW_FINAL = (
    "PROXY_NAP_ACCESSDENIED",
    "PROXY_RAP_ACCESSDENIED",
    "PROXY_QUARANTINE_ACCESSDENIED",
    "PROXY_COOKIE_AUTHENTICATION_ACCESS_DENIED",
    "PROXY_UNSUPPORTED_AUTHENTICATION_METHOD",
    "PROXY_CAPABILITYMISMATCH",
    "PROXY_NOCERTAVAILABLE",
)
GW_BUSY, GW_ERROR = "PROXY_MAXCONNECTIONSREACHED", "PROXY_INTERNALERROR"


class Outcome(enum.Enum):
    """The session is over, and the screen that follows."""

    OVER = "ended on purpose"
    REFUSED = "user or password refused"
    UNAVAILABLE = "no desktop after the attempts"
    DROPPED = "dropped: opened again without asking"
    ELSEWHERE = "taken by another device, or disconnected on the server"
    SIGN_IN = "back to the sign-in without a word"
    BADGE = "back to the sign-in, where the badge shown signs in"
    STOPPED = "stopped here, and said"


class Hand(enum.Enum):
    """Ended from this device: who did it."""

    CANCEL = enum.auto()  # the button while it connected
    MANAGER = enum.auto()  # an administrator, from the manager
    BADGE = enum.auto()  # a badge shown
    AWAY = enum.auto()  # nobody at the device
    KEY = enum.auto()  # the key that closes the session
    TIMEOUT = enum.auto()  # no desktop in time
    NO_UDP = enum.auto()  # without UDP, the only transport allowed
    STUCK = enum.auto()  # the watchdog: FreeRDP said nothing any more
    AGAIN = enum.auto()  # to open it again at once: the time changed


@dataclass(frozen=True)
class Attempt:
    """One run of FreeRDP."""

    end: End
    stage: Stage
    seconds: float
    hand: Hand | None = None
    close_button: bool = False  # the bar with the button that closes the session is on
    knows_desktop: bool = False  # this machine has told before when the desktop is ready
    reconnection: bool = False  # the first run after a drop
    brokered: bool = False  # a broker stands in front of the machine
    vm_starting: bool = False  # the broker said it loads, wakes or boots a virtual machine
    session_hosts: bool = False  # the connection asks a session collection of RDS (pace.session_hosts)


@dataclass
class Memory:
    """What the attempts of one sign-in leave to the next ones."""

    waiting: bool = False  # for a machine that is restarting or installing updates
    refusals: int = 0  # in a row, by a machine whose broker answers
    early_ends: int = 0
    without_udp: int = 0
    by_server_at: float = float("-inf")
    preparing_since: float | None = None  # the broker says it works and sends the device nowhere
    gateway_since: float | None = None  # the RD Gateway cannot reach the computer
    woken_at: float | None = None  # the port of a PC woken up answered
    woken_tries: int = 0
    tried_once: set[str] = field(default_factory=set)  # errors that get one more attempt, and had it
    backoff: Backoff = field(default_factory=Backoff)  # stays over the drops


class Step(enum.Enum):
    RETRY = "another attempt"
    WAIT = "wait for the machine, then another attempt that does not count"
    GIVE_UP = "no more attempts"
    HOLD = "a short wait of its own, then another attempt that does not count"
    PACE = "another attempt after a growing pause"
    SPENT = "no more attempts by themselves"


class How(enum.Enum):
    """The ends the events tell in words of their own."""

    HERE = enum.auto()  # closed at the device
    ONCE_MORE = enum.auto()  # closed by the server after the automatic reconnection
    NOT_READY = enum.auto()  # dropped before the desktop was ready
    RESTARTING = enum.auto()  # closed by the server before the desktop was ready: the VM is restarting
    REOPENED = enum.auto()  # opened again from here on purpose: no drop
    STARTING = enum.auto()  # the broker answered and is still making the VM ready: no failed attempt
    SHUT_DOWN = enum.auto()  # Windows was shut down
    REBOOT = enum.auto()  # Windows restarts: no drop
    OTHER_BROKER = enum.auto()  # this broker is no help: another one, when there is one


@dataclass(frozen=True)
class Next:
    do: Outcome | Step
    why: str = ""  # for the events: the code of a refusal, how it was closed at the device
    problem: str = ""  # what the screen says: REFUSED's words, or net, dns, broker, vm, udp, other
    pause: float = 0.0
    how: How | None = None
    reason: str = ""  # ours, instead of the name FreeRDP gives the end


def on_purpose(end: End) -> bool:
    return end.code in ON_PURPOSE or (end.code == SERVER_REASON and end.info == SHUTTING_DOWN)


def reason(end: End) -> str:
    if end.code == SERVER_REASON:
        return {SHUTTING_DOWN: "VM shutting down", RESTARTING: "VM restarting"}.get(end.info, "error 255")
    return ON_PURPOSE.get(end.code) or UNEXPECTED.get(end.code) or f"error {end.code}"


def closed_early(attempt: Attempt) -> bool:
    """Closed by the server so soon after its window that it was no session."""
    return attempt.end.code == BY_THE_SERVER and attempt.seconds < EARLY


def problem(attempt: Attempt) -> str:
    """Why there is no desktop: the name, the broker (or the one PC), the machine behind it."""
    if attempt.end.code in NO_NAME:
        return "dns"
    if attempt.stage >= Stage.ANSWERED:
        return "vm"
    return "broker" if attempt.end.code in NO_BROKER else "other"


def _by_hand(attempt: Attempt) -> Next | None:
    match attempt.hand:
        case Hand.CANCEL | Hand.MANAGER | Hand.AWAY:
            return Next(Outcome.SIGN_IN)
        case Hand.BADGE:
            return Next(Outcome.BADGE)
        case Hand.KEY:
            return Next(Outcome.OVER, "closed on the device with the key", how=How.HERE)
        case Hand.TIMEOUT:
            return Next(Outcome.STOPPED)
        case Hand.STUCK:
            return Next(Outcome.DROPPED)
        case Hand.AGAIN:
            return Next(Outcome.DROPPED, how=How.REOPENED)
    if attempt.close_button and attempt.end.code == CANCELLED and "CONNECT_CANCELLED" in attempt.end.error:
        return Next(Outcome.OVER, "closed on the device with the bar", how=How.HERE)
    return None


def _without_udp(memory: Memory) -> Next:
    memory.without_udp += 1
    if memory.without_udp >= WITHOUT_UDP:
        return Next(Step.GIVE_UP, problem="udp")
    return Next(Step.RETRY, problem="udp", pause=5)


def _paced_case(attempt: Attempt, memory: Memory) -> bool:
    """A session collection of RDS, after a drop or a time to become active that ran out: the next attempts come after
    growing pauses."""
    failing = attempt.reconnection or attempt.end.error == NOT_ACTIVATED or memory.backoff.used > 0
    return attempt.session_hosts and failing


def _wait_or(attempt: Attempt, memory: Memory, otherwise: Next) -> Next:
    """The second refusal in a row by a machine whose broker answers: it is restarting or updating, the attempts would
    only be spent. Not where the attempts are paced."""
    memory.refusals += 1
    if memory.waiting:
        return Next(Step.WAIT, problem="vm")
    if memory.refusals < 2 or _paced_case(attempt, memory):
        return otherwise
    memory.waiting = True
    return replace(otherwise, do=Step.WAIT, pause=0)


def _server_said(end: End) -> Next | None:
    """The server said Windows shuts down (nothing opens it again, it would be started again) or restarts."""
    if end.code != SERVER_REASON:
        return None
    if end.info == SHUTTING_DOWN:
        return Next(Outcome.OVER, how=How.SHUT_DOWN)
    return Next(Outcome.DROPPED, how=How.REBOOT) if end.info == RESTARTING else None


async def _was_open(attempt: Attempt, memory: Memory, now: float, still_there: Callable[[], Awaitable[bool]]) -> Next:
    """The window was there: a session, however it went. Only why it ended counts."""
    end = attempt.end
    if said := _server_said(end):
        return said
    if attempt.seconds < YOUNG and not on_purpose(end) and (memory.waiting or end.error == NOT_ACTIVATED):
        return _wait_or(attempt, memory, Next(Step.RETRY, problem="vm", pause=2, how=How.NOT_READY))
    if end.code == BY_THE_SERVER:
        # the server also sends it when it closes a session just opened again after a drop: one more drop, but only once
        soon = attempt.reconnection and attempt.seconds < SOON_AFTER_RECONNECTION
        if soon and now - memory.by_server_at > SERVER_AGAIN:
            memory.by_server_at = now
            return Next(Outcome.DROPPED, how=How.ONCE_MORE)
        if await still_there():
            return Next(Outcome.ELSEWHERE)  # its VM still runs: taken over, or disconnected on the server
    return Next(Outcome.OVER if on_purpose(end) else Outcome.DROPPED)


def _restarting(attempt: Attempt, memory: Memory) -> bool:
    """Closed by the server before the desktop was ready, after it had one before: the VM is restarting."""
    return (
        attempt.end.code == BY_THE_SERVER
        and attempt.stage == Stage.WINDOW
        and attempt.knows_desktop
        and EARLY <= attempt.seconds < STARTING
        and memory.early_ends < EARLY_ENDS
    )


def _starting(memory: Memory) -> Next:
    """The time to become active ran out on a VM that is starting: waited for at once. The first time the next attempt
    comes soon, the VM may be nearly there."""
    pause = 0 if memory.waiting else 5
    memory.waiting = True
    return Next(Step.WAIT, problem="vm", pause=pause, how=How.STARTING)


def _once_more(memory: Memory, name: str, what: str, pause: float) -> Next:
    """One more attempt for this error, then no other."""
    if name in memory.tried_once:
        return Next(Step.GIVE_UP, problem=what)
    memory.tried_once.add(name)
    return Next(Step.RETRY, problem=what, pause=pause)


def _broker_said(end: End, memory: Memory) -> Next | None:
    """The broker declares what is wrong."""
    if end.info in CB_ON_ITS_WAY:
        memory.waiting = True
        return Next(Step.WAIT, problem="vm", pause=TRANSIT_PAUSE, how=How.STARTING)
    if end.info in CB_FINAL:
        return Next(Step.GIVE_UP, problem="broker")
    if end.info in CB_ONCE_MORE:
        return _once_more(memory, name_of(end), "broker", TRANSIT_PAUSE)
    if end.info == CB_NO_ADDRESS:  # the network of the guest is not ready yet
        return Next(Step.RETRY, problem="vm", pause=30)
    if end.info == CB_NOT_FOUND:
        return replace(_once_more(memory, name_of(end), "broker", 0), how=How.OTHER_BROKER)
    return None


def _gateway_said(attempt: Attempt, memory: Memory, now: float) -> Next | None:
    """The RD Gateway declares what is wrong."""
    error = gateway(attempt.end)
    if error == GW_TARGET:
        if memory.gateway_since is None:
            memory.gateway_since = now - attempt.seconds
        if now - memory.gateway_since >= GATEWAY_TARGET:
            return Next(Step.GIVE_UP, problem="gateway")
        return Next(Step.HOLD, problem="gateway", pause=15, reason=error)
    if error in GW_FINAL:
        return Next(Step.GIVE_UP, problem="gateway")
    if error == GW_BUSY:
        return Next(Step.RETRY, problem="gateway", pause=30)
    return _once_more(memory, error, "gateway", 5) if error == GW_ERROR else None


def _preparing(attempt: Attempt, memory: Memory, now: float) -> Next:
    """The time ran out while the broker was still saying it works: again at once, for PREPARING in all."""
    if memory.preparing_since is None:
        memory.preparing_since = now - attempt.seconds
    if now - memory.preparing_since >= PREPARING:
        return Next(Step.GIVE_UP, problem="vm", reason="BROKER_NOT_READY")
    return Next(Step.HOLD, problem="vm", pause=1, reason="BROKER_PREPARING")


def _not_activated(attempt: Attempt, memory: Memory, now: float) -> Next:
    """Behind a broker the time to become active ran out. Who has not moved the device on is judged by what the broker
    said meanwhile: it always says something right after the sign-in, unless it hangs. A session host that cannot open
    sessions ends the same way as a virtual machine still starting: with a session collection a machine is waited for
    only when the broker said it is starting one."""
    end = attempt.end
    if not attempt.session_hosts and (attempt.stage >= Stage.MOVED or end.statuses is None):
        return _starting(memory)
    if attempt.stage < Stage.MOVED and end.statuses:
        return _preparing(attempt, memory, now)
    if attempt.session_hosts and (attempt.vm_starting or memory.waiting):
        return _starting(memory)
    if attempt.stage < Stage.MOVED and authenticated(end):
        return Next(Step.RETRY, problem="broker", how=How.OTHER_BROKER, reason="BROKER_STUCK")
    return Next(Step.RETRY, problem="vm") if attempt.session_hosts else _starting(memory)


def _windows_starting(attempt: Attempt, memory: Memory, now: float) -> Next | None:
    """A PC just woken answers on its port before Windows takes a sign-in: waited for, not counted."""
    if memory.woken_at is None or attempt.brokered or now - memory.woken_at >= WOKEN:
        return None
    if phase(attempt.end, attempt.stage, False) not in ("security", "login", "desktop"):
        return None
    pause = WOKEN_PAUSES[min(memory.woken_tries, len(WOKEN_PAUSES) - 1)]
    memory.woken_tries += 1
    return Next(Step.HOLD, problem="vm", pause=pause, reason="WINDOWS_STARTING")


def _declared(attempt: Attempt, memory: Memory, now: float) -> Next | None:
    """What the end itself, or the waking of the PC, says better than the rules of a failure."""
    return (
        _broker_said(attempt.end, memory)
        or _gateway_said(attempt, memory, now)
        or _windows_starting(attempt, memory, now)
    )


def _not_opened(attempt: Attempt, memory: Memory, now: float) -> Next:
    what = problem(attempt)
    failed = Next(Step.RETRY, problem=what, pause=5)
    if what == "vm":
        if attempt.brokered and attempt.end.error == NOT_ACTIVATED:
            return _not_activated(attempt, memory, now)
        return _wait_or(attempt, memory, failed)
    memory.refusals = 0
    return Next(Step.WAIT, problem="vm") if memory.waiting else failed


def _paced(judged: Next, attempt: Attempt, memory: Memory) -> Next:
    """Another attempt where they are paced: after the next pause, or none. Not while a machine is waited for, nor to
    another broker."""
    another = judged.do is Step.RETRY and judged.how is not How.OTHER_BROKER and not memory.waiting
    if not another or not _paced_case(attempt, memory):
        return judged
    pause = memory.backoff.next()
    if pause is None:
        return replace(judged, do=Step.SPENT)
    return replace(judged, do=Step.PACE, pause=pause)


async def judge(attempt: Attempt, memory: Memory, now: float, still_there: Callable[[], Awaitable[bool]]) -> Next:
    """STILL_THERE asks the machine of the session if it takes connections: only when the answer matters, it takes
    seconds."""
    return _paced(await _judged(attempt, memory, now, still_there), attempt, memory)


async def _judged(attempt: Attempt, memory: Memory, now: float, still_there: Callable[[], Awaitable[bool]]) -> Next:
    """What the end means, before the pace of the attempts."""
    end = attempt.end
    if by_hand := _by_hand(attempt):
        return by_hand
    if end.code in REFUSED:  # at any time, and never tried again: the attempts would lock the account
        return Next(Outcome.REFUSED, f"code {end.code}", REFUSED[end.code])
    if attempt.hand is Hand.NO_UDP:
        return _without_udp(memory)
    if end.code == OTHER_CONNECTION:  # taking it back would drop the other device, which would do the same
        return Next(Outcome.ELSEWHERE)
    if attempt.stage >= Stage.DESKTOP:
        memory.waiting, memory.refusals = False, 0
        memory.preparing_since = memory.gateway_since = memory.woken_at = None
    if _restarting(attempt, memory):
        memory.early_ends += 1
        memory.waiting = True
        return Next(Step.WAIT, problem="vm", how=How.RESTARTING)
    if attempt.stage >= Stage.WINDOW and not closed_early(attempt):
        return await _was_open(attempt, memory, now, still_there)
    return _declared(attempt, memory, now) or _not_opened(attempt, memory, now)
