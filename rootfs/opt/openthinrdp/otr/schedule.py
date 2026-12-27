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
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import time as Time
from pathlib import Path

from . import conf, device, events, files, paths, shell, texts
from .asking import cancelled, screen_on, switch_off
from .daytime import clock, latest
from .jobs import run_jobs

RTC = Path("/sys/class/rtc/rtc0/wakealarm")
OFF_STATE = paths.RUN / "openthinrdp-schedule-off"  # "<day of the power off> due|postponed|cancelled|done"
BOOT_SEEN = paths.RUN / "openthinrdp-schedule-boot"  # the start has been looked at
# said once: the alarm the clock refused (its value), or that this device has no alarm (empty)
ALARM_FAILED = paths.RUN / "openthinrdp-schedule-err"
ADJTIME = Path("/etc/adjtime")  # its third line: the time the clock chip keeps
ON_TIME = timedelta(minutes=5)  # a timer this late still switches off
JUST_STARTED = 900  # seconds: the warning outside the hours comes within them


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
        return  # whoever pressed the button must see the warning: asked again in a minute
    BOOT_SEEN.touch()
    time.sleep(10)
    seen = f"switched on outside the hours ({hours.on:%H:%M}-{hours.off:%H:%M})"
    day = f"{at:%m/%d}" if say.show("DATE_ORDER").startswith("month") else f"{at:%d/%m}"
    if device.session() is not None:
        events.event(f"{seen}: a session is open, it stays on")
    elif cancelled(say, say.show("SCHED_OUT_TITLE"), say.show("SCHED_OUT_TEXT", f"{at:%H:%M}", day)):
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

    def keep(new: str) -> None:
        files.write(OFF_STATE, f"{day} {new}\n")

    at = f"{off:%H:%M}"
    keep(state)
    if device.session() is not None:
        keep("postponed")
        if state == "due":
            events.event(f"power off at {at} postponed: remote session open, switching off when it ends")
    elif cancelled(say, say.show("SCHED_TITLE", at), say.show("SCHED_TEXT")):
        keep("cancelled")
        events.event(f"power off at {at} cancelled by the user")
    elif device.session() is not None:
        keep("postponed")
        events.event(f"power off at {at} postponed: session opened during the warning")
    else:
        keep("done")
        events.event(f"scheduled power off ({at})")
        switch_off()


def set_alarm(at: datetime | None, local_clock: Callable[[], bool]) -> None:
    """The clock chip wakes the device at AT (None: no alarm). It keeps UTC, or local time where LOCAL_CLOCK says so."""
    value = "" if at is None else str(calendar.timegm(at.timetuple()) if local_clock() else int(at.timestamp()))
    if not os.access(RTC, os.W_OK):
        if value and not ALARM_FAILED.exists():
            events.event("ERROR: scheduled power on impossible, this device has no RTC alarm (rtc0)")
            ALARM_FAILED.touch()
        return
    current = files.read(RTC)
    if current is not None and current.strip() == value:  # not read is not "no alarm": written all the same
        return
    for new in ("0", value) if value else ("0",):
        with contextlib.suppress(OSError):
            RTC.write_text(new)
    if (taken := files.read(RTC)) is None:
        events.once(ALARM_FAILED, "unread", "ERROR: the RTC cannot be read: the alarm is not confirmed")
        return
    taken = taken.strip()
    if at is None:
        events.event("scheduled power on removed" if taken in ("", "0") else "ERROR: the RTC keeps its alarm")
    elif taken == value:
        events.event(f"power on scheduled: {at:%a %d/%m %H:%M}")
    elif files.read(ALARM_FAILED) != value:
        events.event(f"ERROR: the RTC does not accept the alarm for {at:%d/%m %H:%M}")
        with contextlib.suppress(OSError):  # a full disk: said again, the jobs and the power off go on
            files.write(ALARM_FAILED, value)


def rtc_is_local() -> bool:
    # read as systemd does (timedatectl would start a service, every minute)
    return files.lines(files.read(ADJTIME))[2:3] == ["LOCAL"]


def main(arguments: list[str]) -> None:
    if (settings := conf.for_a_program()) is None:
        return  # the alarm and the jobs stay as they are
    now = datetime.now()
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
