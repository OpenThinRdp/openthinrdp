"""The jobs of the manager (config/jobs.conf): each run once, at its time, and what came of it."""

import contextlib
import os
import re
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import conf, device, events, files, paths, scripts, shell, texts
from .asking import cancelled, switch_off, window
from .daytime import clock, latest
from .updates import work

FILE = paths.STATE / "jobs.conf"  # the last good copy of the one of the folder
LATE = timedelta(hours=3)  # a job runs within this time of its own

WHY = {
    "skipped": "remote session open for 3 hours",
    "off": "switched on after the time",
    "waiting": "remote session open",
    "cancelled": "by the user of the device",
    "failed": "an action or a script this device cannot run",
}


@dataclass(frozen=True)
class Job:
    """A line of jobs.conf: id|when|once, daily or weekly|days|action|targets|force|text."""

    id: str
    when: str
    repeat: str
    days: str
    action: str
    targets: frozenset[str]  # "*", names of devices, "g:<group>", in small letters
    forced: bool
    text: str

    @classmethod
    def parse(cls, line: str) -> "Job | None":
        words = line.rstrip("\r").split("|", 7)
        words += [""] * (8 - len(words))
        name, when, repeat, days, action, targets, force, text = words
        name, action = name.replace(" ", ""), action.replace(" ", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):
            return None
        named = frozenset(targets.replace(" ", "").lower().split(","))
        return cls(name, when, repeat, days, action, named, force.strip() == "1", text)

    def is_for(self, name: str, group: str) -> bool:
        mine = {"*", name.lower(), *([f"g:{group.lower()}"] if group else [])}
        return bool(mine & self.targets)

    def run_at(self, now: datetime) -> datetime | None:
        """The time of its run that has passed last; None: none yet, or a line that cannot be read."""
        if self.repeat == "once":
            with contextlib.suppress(ValueError, OverflowError):
                # in the time of the device, as NOW is: a line written by hand may give a zone
                at = datetime.fromisoformat(self.when).astimezone().replace(tzinfo=None)
                return at if at <= now else None
        elif self.repeat in ("daily", "weekly") and (hour := clock(self.when)):
            at = latest(now, hour)
            return at if self.repeat == "daily" or str(at.isoweekday()) in (self.days or "1234567") else None
        return None


@dataclass(frozen=True)
class Moment:
    """The device when a job is looked at."""

    now: datetime
    booted: datetime
    busy: bool  # a session is open


def decide(job: Job, at: datetime, before: str, device_now: Moment) -> str:
    """What the run of AT needs now: "" nothing, "run", or the result to write without running (skipped, off, waiting).
    BEFORE is what was written of it."""
    if before not in ("", "waiting"):
        return ""
    if device_now.now >= at + LATE:
        return "skipped" if before else ""
    if job.action != "update" and device_now.booted > at:
        return "off"
    if job.action in ("restart", "poweroff") and device_now.busy and not job.forced:
        return "" if before else "waiting"
    return "run"


class Results:
    """jobs-state: a line for each run; jobs-last: the last run of each job, for the report."""

    def __init__(self) -> None:
        self.runs = files.lines(files.old(paths.STATE / "jobs-state"))
        report = files.lines(files.old(paths.STATE / "jobs-last"))
        self.last = dict(line.split("=", 1) for line in report if "=" in line)

    def of(self, job: Job, at: datetime) -> str:
        run = f"{job.id}@{int(at.timestamp())} "
        return next((line.removeprefix(run) for line in reversed(self.runs) if line.startswith(run)), "")

    def put(self, job: Job, at: datetime, result: str) -> None:
        self.runs.append(f"{job.id}@{int(at.timestamp())} {result}")
        self.last.pop(job.id, None)
        self.last[job.id] = f"{result}@{at.strftime(events.STAMP)}"
        self.save()
        why = f", {WHY[result]}" if result in WHY else ""
        events.event(f"job {job.id} ({job.action}): {result}{why}")

    def keep(self, names: set[str]) -> None:
        """The jobs gone from the file leave the report; the runs do not grow for ever."""
        self.last = {name: run for name, run in self.last.items() if name in names}
        if len(self.runs) > 2000:
            self.runs = self.runs[-1000:]
        self.save()

    def save(self) -> None:
        files.update(paths.STATE / "jobs-state", "".join(f"{line}\n" for line in self.runs))
        files.update(paths.STATE / "jobs-last", "".join(f"{name}={run}\n" for name, run in self.last.items()))


def run_job(job: Job, at: datetime, results: Results, settings: conf.Layers, say: texts.Texts) -> None:
    match job.action:
        case "message":
            shown = window(settings.get("TITLE"), job.text, "OK:0", 900)
            unit = f"openthinrdp-message-{os.getpid()}-{job.id}"
            started = shell.apart(unit, *shown, options=["--expand-environment=no"])
            results.put(job, at, "done" if started else "failed")
        case "update":
            work.GITHUB_ANSWERED.unlink(missing_ok=True)  # the check does not wait
            work.forget_attempts()  # asked by hand: also a version given up after 3 failures
            work.NOW.touch()
            asked = shell.done("systemctl", "start", "--no-block", "openthinrdp-report.service")
            results.put(job, at, "done" if asked else "failed")
        case "restart" | "poweroff":
            heading = say.show("JOB_RESTART" if job.action == "restart" else "JOB_POWEROFF")
            if cancelled(say, heading, job.text or say.show("JOB_IN60")):
                results.put(job, at, "cancelled")
            elif job.forced or device.session() is None:  # a session may have started during the warning
                results.put(job, at, "done")
                switch_off("reboot" if job.action == "restart" else "poweroff")
        case "script":
            started = scripts.launch("job", job.text.strip())
            results.put(job, at, "done" if started else "failed")
        case _:
            results.put(job, at, "failed")


def run_jobs(now: datetime, booted: datetime, settings: conf.Layers, say: texts.Texts) -> None:
    """What fails (a run not written down, a full disk) is said once (this runs every minute); the schedule goes on, the
    power off too."""
    failed = ""
    try:
        _run_due(now, booted, settings, say)
    except OSError as why:
        failed = f"jobs: not read or not written down ({why})"
    except Exception as why:  # noqa: BLE001 - said once, and the schedule and the power off go on
        failed = f"jobs: stopped ({why})"
    events.once(paths.RUN / "openthinrdp-jobs-failed", failed)


def _run_due(now: datetime, booted: datetime, settings: conf.Layers, say: texts.Texts) -> None:
    if not FILE.exists():
        return
    text = files.old(FILE)  # there and not read is said (run_jobs)
    lines = (line for line in text.removeprefix("\ufeff").split("\n") if not line.lstrip().startswith(("#", ";")))
    jobs = [job for job in map(Job.parse, lines) if job]
    name, group = socket.gethostname(), files.old(paths.STATE / "central-group-name").strip()
    results = Results()
    for job in jobs:
        if not job.is_for(name, group) or (at := job.run_at(now)) is None:
            continue
        state = Moment(now, booted, device.session() is not None)
        match decide(job, at, results.of(job, at), state):
            case "run":
                run_job(job, at, results, settings, say)
            case "":
                pass
            case result:
                results.put(job, at, result)
    results.keep({job.id for job in jobs})
