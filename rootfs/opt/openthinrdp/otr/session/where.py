"""What run.py asks of one attempt that reached no desktop: where it stopped, whether to check the connection or to
leave a broker out, and the line of its failure."""

from dataclasses import replace

from .. import conf, connect, events
from ..freerdp import Who, protected
from ..settings import central, values
from . import after, phases, tell
from .after import Attempt, Hand, Next, Outcome, Step
from .progress import Stage


def brokered(settings: conf.Layers, who: Who) -> bool:
    """A broker stands in front of the machine in a domain; the protected sign-in only goes straight to a computer."""
    return central.setup_kind(settings) == "domain" and not who.host and not protected(settings)


def opened(run: Attempt) -> bool:
    """A window that was a session: nothing failed."""
    return run.stage >= Stage.WINDOW and not after.closed_early(run)


def of(judged: Next, run: Attempt, statuses: int, *, vpn_down: bool) -> tuple[str, str]:
    """(phase, reason) of an attempt that stopped."""
    phase = phases.phase(run.end, run.stage, run.brokered)
    reason = judged.reason or phases.reason(run.end)
    if run.hand is Hand.TIMEOUT:
        reason = "BROKER_NOT_READY" if phase == "broker" and statuses else "NO_DESKTOP"
    elif run.hand is Hand.NO_UDP:
        reason = "NO_UDP"
    if vpn_down and phase in ("name", "reachable"):
        return "network", "VPN_DOWN"
    return phase, reason


def cut_off(judged: Next, run: Attempt, machine: str) -> str:
    """The machine of a session behind a broker that the network cut off: looked for before it is started again."""
    cut = judged.do is Outcome.DROPPED and judged.how is None and not run.end.info
    return machine if cut and run.brokered else ""


def other_broker(judged: Next, avoid: set[str], host: str, settings: conf.Layers) -> Next:
    """With the brokers to AVOID, or with one computer chosen by HOST, there may be nothing more to try."""
    known = [settings.get("BROKER"), *values.words(settings.get("BROKER_FALLBACK"))]
    if host or all(each in avoid for each in known):
        return replace(judged, do=Step.GIVE_UP, problem="broker", how=None)
    return judged


def to_check(judged: Next, settings: conf.Layers, *, done: bool) -> bool:
    """The connection check asks the computer from here: not twice, and never through a gateway."""
    looked = done or connect.via_gateway(settings)
    return not looked and judged.do in (Step.RETRY, Step.PACE) and judged.problem in ("dns", "broker", "other")


def failed(judged: Next, run: Attempt, head: str, other: str, failure: tuple[str, str]) -> None:
    """The line of an attempt that reached no desktop; HEAD = "attempt N for USER on BROKER", OTHER the name FreeRDP
    was given when it is another."""
    error = run.end.words
    if judged.problem == "vm":
        other = f" {other}" if other else ""
        suffix = f" - {error}" if error else ""
        error = f"the broker{other} answered, the virtual machine was not ready{suffix}"
    events.event(
        f"{head} failed after {int(run.seconds)}s (code {run.end.code}, {judged.problem}): "
        f"{error or 'no error logged'}{tell.tag(*failure)}"
    )
