"""run schedule [alarm]: what the device does by the clock, as root, every minute (openthinrdp-schedule.timer).

The alarm of the clock chip that switches it on (POWER_ON_TIME on POWER_ON_DAYS; the firmware must let
it: Dell "Deep Sleep Control" off), the jobs of the manager (config/jobs.conf), the warning when it is
switched on outside the hours and the power off at POWER_OFF_TIME. "alarm" only sets the alarm again, for
new settings. Times are the local ones. Nothing switches off under an open session without saying so first.
"""
import calendar
import contextlib
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import time as Time
from pathlib import Path
from typing import NoReturn

from . import conf, device, events, files, paths, shell, texts
from .updates import work

RTC = Path("/sys/class/rtc/rtc0/wakealarm")
OFF_STATE = paths.RUN / "openthinrdp-schedule-off"        # "<day of the power off> due|postponed|cancelled|done"
BOOT_SEEN = paths.RUN / "openthinrdp-schedule-boot"       # the start has been looked at
ALARM_FAILED = paths.RUN / "openthinrdp-schedule-err"     # the alarm the clock refused, said once
NO_ANSWER, CANCELLED = 70, 1                              # exits of kiosk.screens.ask
ON_TIME = timedelta(minutes=5)                            # a timer this late still switches off
LATE = timedelta(hours=3)                                 # a job runs within this time of its own
JUST_STARTED = 900                                        # seconds: the warning outside the hours comes within them
WHY = {
    "skipped": "remote session open for 3 hours",
    "off": "switched on after the time",
    "waiting": "remote session open",
    "cancelled": "by the user of the device",
}


def clock(text: str) -> Time | None:
    """hh:mm as the settings and the daily jobs write it."""
    with contextlib.suppress(ValueError):
        return Time.fromisoformat(text) if re.fullmatch(r"[0-9]{2}:[0-9]{2}", text) else None
    return None


def latest(now: datetime, at: Time) -> datetime:
    """The last time the clock showed AT: today's, else yesterday's."""
    today = datetime.combine(now.date(), at)
    return today if today <= now else today - timedelta(days=1)


@dataclass(frozen=True)
class Hours:
    """When the device is meant to be on. Days: of the power on, 1 = Monday."""
    on: Time | None
    off: Time | None
    days: str = "1234567"

    @classmethod
    def of(cls, settings: conf.Layers) -> "Hours":
        days = "".join(re.findall("[1-7]", settings.get("POWER_ON_DAYS")))
        return cls(clock(settings.get("POWER_ON_TIME")), clock(settings.get("POWER_OFF_TIME")), days or "1234567")

    def next_on(self, now: datetime) -> datetime | None:
        """The next power on at least 3 minutes away."""
        if self.on is None:
            return None
        times = (datetime.combine(now.date() + timedelta(days=ahead), self.on) for ahead in range(8))
        return next((at for at in times if at > now + timedelta(minutes=3) and str(at.isoweekday()) in self.days), None)

    def contains(self, moment: datetime) -> bool:
        """Between on and off of a day of power on; hours over midnight end the day after."""
        assert self.on and self.off
        if self.on == self.off:
            return True
        start = latest(moment, self.on)
        end = datetime.combine(start.date() + timedelta(days=self.off < self.on), self.off)
        return str(start.isoweekday()) in self.days and moment.replace(second=0, microsecond=0) < end


@dataclass(frozen=True)
class Job:
    """A line of jobs.conf: id|when|once, daily or weekly|days|action|targets|force|text."""
    id: str
    when: str
    repeat: str
    days: str
    action: str
    targets: frozenset[str]        # "*", names of devices, "g:<group>", in small letters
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
            with contextlib.suppress(ValueError):
                at = datetime.fromisoformat(self.when)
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
    busy: bool          # a session is open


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
        self.runs = (files.read(paths.STATE / "jobs-state") or "").splitlines()
        report = (files.read(paths.STATE / "jobs-last") or "").splitlines()
        self.last = dict(line.split("=", 1) for line in report if "=" in line)

    def of(self, job: Job, at: datetime) -> str:
        run = f"{job.id}@{int(at.timestamp())} "
        return next((line.removeprefix(run) for line in reversed(self.runs) if line.startswith(run)), "")

    def put(self, job: Job, at: datetime, result: str) -> None:
        self.runs.append(f"{job.id}@{int(at.timestamp())} {result}")
        self.last.pop(job.id, None)
        self.last[job.id] = f"{result}@{at:%Y-%m-%dT%H:%M}"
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
        files.write(paths.STATE / "jobs-state", "".join(f"{line}\n" for line in self.runs))
        files.write(paths.STATE / "jobs-last", "".join(f"{name}={run}\n" for name, run in self.last.items()))


def window(heading: str, text: str, button: str, seconds: int) -> list[str]:
    """The question over whatever is on the screen, the session too (kiosk/screens/ask.py)."""
    as_kiosk = ["runuser", "-u", paths.KIOSK_USER, "--", "env", "DISPLAY=:0"]
    return [*as_kiosk, str(paths.HOME / "run"), "kiosk.screens.ask", "ask",
            f"--heading={heading}", f"--text={text}", f"--button={button}", f"--timeout={seconds}"]


def screen_on() -> bool:
    return shell.succeeds("pgrep", "-x", "Xorg")


def cancelled(say: texts.Texts, heading: str, text: str) -> bool:
    """Whoever is at the device has 60 seconds to say no; nobody there, or no screen: not cancelled."""
    if not screen_on():
        return False
    asked = subprocess.run(window(heading, text, f"{say.show('CANCEL')}:{CANCELLED}", 60), stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return asked.returncode == CANCELLED


def switch_off(verb: str = "poweroff") -> NoReturn:
    """Never in the middle of a software update: it is waited for, 15 minutes at most."""
    for _ in range(180):
        if device.updating() is None:
            break
        time.sleep(5)
    time.sleep(2)
    shell.succeeds("systemctl", verb)
    sys.exit(0)


def run_job(job: Job, at: datetime, results: Results, settings: conf.Layers, say: texts.Texts) -> None:
    match job.action:
        case "message":
            # a unit of its own: a child of this service would end with it, the window unseen
            if shell.succeeds("systemd-run", "--collect", "--no-block", "--quiet", "--expand-environment=no",
                              f"--unit=openthinrdp-message-{os.getpid()}-{job.id}",
                              *window(settings.get("TITLE"), job.text, "OK:0", 900)):
                results.put(job, at, "done")
        case "update":
            (work.DIR / "github-checked").unlink(missing_ok=True)      # the check does not wait
            work.NOW.touch()
            shell.succeeds("systemctl", "start", "--no-block", "openthinrdp-report.service")
            results.put(job, at, "done")
        case "restart" | "poweroff":
            heading = say.show("JOB_RESTART" if job.action == "restart" else "JOB_POWEROFF")
            if cancelled(say, heading, job.text or say.show("JOB_IN60")):
                results.put(job, at, "cancelled")
            elif job.forced or device.session() is None:            # a session may have started during the warning
                results.put(job, at, "done")
                switch_off("reboot" if job.action == "restart" else "poweroff")


def run_jobs(now: datetime, booted: datetime, settings: conf.Layers, say: texts.Texts) -> None:
    text = files.read(paths.STATE / "jobs.conf")
    if text is None:
        return
    lines = (line for line in text.removeprefix("\ufeff").split("\n") if not line.lstrip().startswith(("#", ";")))
    jobs = [job for job in map(Job.parse, lines) if job]
    name, group = socket.gethostname(), (files.read(paths.STATE / "central-group-name") or "").strip()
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


def boot_warning(now: datetime, uptime: float, hours: Hours, say: texts.Texts) -> None:
    """Started outside the hours (the power came back after a cut, firmware "AC Recovery" on, or by hand) and
    still outside them: the warning, then off; the alarm brings it back. Once a start."""
    at = hours.next_on(now)
    if BOOT_SEEN.exists() or at is None or hours.off is None:
        return
    if uptime >= JUST_STARTED or hours.contains(now - timedelta(seconds=uptime)) or hours.contains(now):
        BOOT_SEEN.touch()
        return
    if not screen_on():
        return                      # whoever pressed the button must see the warning: asked again in a minute
    BOOT_SEEN.touch()
    time.sleep(10)
    seen = f"switched on outside the hours ({hours.on:%H:%M}-{hours.off:%H:%M})"
    if device.session() is not None:
        events.event(f"{seen}: a session is open, it stays on")
    elif cancelled(say, say.show("SCHED_OUT_TITLE"), say.show("SCHED_OUT_TEXT", f"{at:%H:%M}", f"{at:%d/%m}")):
        events.event(f"{seen}: kept on by the user")
    elif device.session() is not None:
        events.event(f"{seen}: a session opened during the warning, it stays on")
    else:
        events.event(f"{seen}: switched off, on again {at:%a %d/%m %H:%M}")
        switch_off()


def off_state(before: str, now: datetime, booted: datetime, off: Time) -> tuple[str, str]:
    """The day of the power off and its state: due when the time has just passed on a device that was on at
    that time (switched on later by hand: it stays on). A power off waiting for a session stays of its day,
    past midnight too."""
    day, _, state = before.strip().partition(" ")
    at = latest(now, off)
    if now - at < ON_TIME and booted < at and day != str(at.date()):
        return str(at.date()), "due"
    return day, state


def power_off(now: datetime, booted: datetime, off: Time, say: texts.Texts) -> None:
    day, state = off_state(files.read(OFF_STATE) or "", now, booted, off)
    if state not in ("due", "postponed"):
        return

    def keep(new: str, event: str) -> None:
        files.write(OFF_STATE, f"{day} {new}\n")
        if event:
            events.event(event)

    at = f"{off:%H:%M}"
    keep(state, "")
    if device.session() is not None:
        said = f"power off at {at} postponed: remote session open, switching off when it ends"
        keep("postponed", said if state == "due" else "")
    elif cancelled(say, say.show("SCHED_TITLE", at), say.show("SCHED_TEXT")):
        keep("cancelled", f"power off at {at} cancelled by the user")
    elif device.session() is not None:
        keep("postponed", f"power off at {at} postponed: session opened during the warning")
    else:
        keep("done", f"scheduled power off ({at})")
        switch_off()


def set_alarm(at: datetime | None, local_clock: Callable[[], bool]) -> None:
    """The clock chip wakes the device at AT (None: no alarm). It keeps UTC, or local time where LOCAL_CLOCK says so."""
    value = "" if at is None else str(calendar.timegm(at.timetuple()) if local_clock() else int(at.timestamp()))
    if not os.access(RTC, os.W_OK):
        if value and not ALARM_FAILED.exists():
            events.event("ERROR: scheduled power on impossible, this device has no RTC alarm (rtc0)")
            ALARM_FAILED.touch()
        return
    current = (files.read(RTC) or "").strip()
    if current == value:
        return
    for new in ("0", value) if value else ("0",):
        with contextlib.suppress(OSError):
            RTC.write_text(new)
    if at is None:
        events.event("scheduled power on removed")
    elif (files.read(RTC) or "").strip() == value:
        events.event(f"power on scheduled: {at:%a %d/%m %H:%M}")
    elif files.read(ALARM_FAILED) != value:
        events.event(f"ERROR: the RTC does not accept the alarm for {at:%d/%m %H:%M}")
        files.write(ALARM_FAILED, value)


def rtc_is_local() -> bool:
    return shell.output("timedatectl", "show", "-p", "LocalRTC", "--value").strip() == "yes"


def main(arguments: list[str]) -> None:
    settings, now = conf.Layers(), datetime.now()
    hours = Hours.of(settings)
    set_alarm(hours.next_on(now), rtc_is_local)
    if arguments == ["alarm"]:
        return
    say = texts.Texts(settings.get("LANGUAGE"))
    uptime = float((files.read(Path("/proc/uptime")) or "0").split()[0])
    booted = now - timedelta(seconds=uptime)
    run_jobs(now, booted, settings, say)
    boot_warning(now, uptime, hours, say)
    if hours.off:
        power_off(now, booted, hours.off, say)


if __name__ == "__main__":
    main(sys.argv[1:])
