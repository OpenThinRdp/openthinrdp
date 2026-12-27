"""One access, from "Sign in" (or a drop) to the desktop or to its end, as one line of the events: the statistics read
it (stats_log.py). Fixed words and numbers only, never a name or an address."""

from .. import conf, events
from .after import Next, Outcome
from .progress import PHASES, Progress


def via(settings: conf.Layers, brokered: bool) -> str:
    found = ["broker" if brokered else "direct"]
    found += ["gateway"] if settings.get("RDP_GATEWAY") else []
    found += ["vpn"] if settings.get("VPN") not in ("", "off") else []
    return "+".join(found)


class Access:
    def __init__(self, now: float, *, again: bool) -> None:
        self.start, self.again = now, again
        self.seconds = dict.fromkeys(PHASES, 0.0)
        self.runs = self.statuses = self.last_status = self.ntstatus = 0
        self.ran = 0.0  # seconds of the runs of FreeRDP: what is left of the access was waiting
        self.wol = self.written = False
        self.via = "direct"  # as the last attempt went
        self.at_once = False  # a rule stopped it: no attempts were left to run out
        self.failure = ("network", "")  # phase and reason of the last attempt without a desktop

    def add(self, phase: str, seconds: float) -> None:
        self.seconds[phase] += seconds

    def run(self, progress: Progress, now: float) -> None:
        """A run of FreeRDP has ended, or its window is there."""
        for phase, seconds in progress.durations(now).items():
            self.add(phase, seconds)
        end = progress.end
        self.runs += 1
        self.ran += now - progress.marks[0][1]
        self.statuses += progress.statuses
        self.last_status = progress.last_status or self.last_status
        self.ntstatus = (end.ntstatus if end else 0) or self.ntstatus

    def end(self, last: Next, now: float) -> None:
        """An access that opened no window: how it ended."""
        outcomes: dict[object, str] = {Outcome.REFUSED: "failed", Outcome.STOPPED: "failed"}
        outcomes[Outcome.UNAVAILABLE] = "failed" if self.at_once else "gave-up"
        self.write(outcomes.get(last.do, "cancelled"), now)

    def write(self, outcome: str, now: float) -> None:
        """Once: OUTCOME is ok, failed, cancelled or gave-up."""
        if self.written:
            return
        self.written = True
        phase, reason = ("desktop", "") if outcome == "ok" else self.failure
        times = ",".join(f"{name}:{round(seconds)}" for name, seconds in self.seconds.items() if round(seconds))
        events.event(
            f"access: via={self.via} phase={phase} outcome={outcome} "
            f"reason={'-' if outcome == 'cancelled' else reason or '-'} ntstatus=0x{self.ntstatus:08x} "
            f"statuses={self.statuses} last_status=0x{self.last_status:x} attempts={self.runs} "
            f"waited={max(0, round(now - self.start - self.ran))} wol={'yes' if self.wol else 'no'} "
            f"again={'yes' if self.again else 'no'} times={times or '-'}"
        )
