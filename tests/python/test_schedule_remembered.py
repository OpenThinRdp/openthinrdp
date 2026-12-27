"""What the device does by the clock, asked with a given now; the effects stood in for."""

import contextlib
import unittest
from datetime import datetime
from datetime import time as Time
from pathlib import Path
from unittest import mock

import fakes
from fakes import layers
from otr import asking, jobs, schedule
from recorder import noted
from schedule_room import StoodIn, at, job


class Remembered(StoodIn):
    """What a second look, a minute later, finds of the first."""

    def state(self) -> str:
        return (self.dir / "off").read_text()

    def off(self, moment: str) -> None:
        with contextlib.suppress(SystemExit):
            schedule.power_off(at(moment), at("2027-03-01 08:00"), Time(18), self.say)

    def test_cancelled_and_postponed(self) -> None:
        for name, users, answer, after, state in (
            ("cancelled by hand", [None], asking.CANCELLED, "2027-03-01 cancelled\n", "cancelled"),
            ("a session open", ["ann"], 0, "2027-03-01 postponed\n", "postponed"),
            ("opened during the warning", [None, "ann"], 0, "2027-03-01 postponed\n", "during the warning"),
        ):
            with self.subTest(name):
                (self.dir / "off").unlink(missing_ok=True)
                self.users, self.answer = list(users), answer
                self.events.clear()
                self.off("2027-03-01 18:00:05")
                self.assertEqual(self.state(), after)
                self.assertIn(state, self.events[-1])
        self.users = [None]
        (self.dir / "off").write_text("2027-03-01 cancelled\n")
        self.ran.clear()
        self.off("2027-03-01 18:01")
        self.assertEqual(self.ran, [])

    def test_the_day_is_written_before_the_warning(self) -> None:
        """Cut off during the warning, the next look knows the time has come."""
        written: list[str] = []
        with mock.patch.object(schedule, "cancelled", lambda *_: noted(written, self.state(), True)):
            self.off("2027-03-01 18:00:05")
        self.assertEqual(written, ["2027-03-01 due\n"])

    def test_the_start_outside_the_hours(self) -> None:
        hours, now = schedule.Hours(Time(8), Time(18)), at("2027-03-01 03:00")
        for uptime, off in ((899, True), (900, False)):
            with self.subTest(uptime=uptime):
                (self.dir / "boot").unlink(missing_ok=True)
                self.ran.clear()
                waited: list[float] = []
                with mock.patch.object(schedule.time, "sleep", waited.append), contextlib.suppress(SystemExit):
                    schedule.boot_warning(now, uptime, hours, self.say)
                self.assertEqual(("systemctl", "poweroff") in self.ran, off)
                self.assertEqual(10 in waited, off)
                self.ran.clear()
                with contextlib.suppress(SystemExit):
                    schedule.boot_warning(now, uptime, hours, self.say)
                self.assertEqual(self.ran, [])  # once a start

    def test_what_the_timer_does(self) -> None:
        did: list[str] = []
        said = {
            name: (schedule, name, lambda *args, name=name: did.append(name))
            for name in ("set_alarm", "run_jobs", "boot_warning", "power_off")
        }
        fakes.patch_all(self, said.values())
        for arguments, off, steps in (
            (["alarm"], "18:00", ["set_alarm"]),
            ([], "18:00", ["set_alarm", "run_jobs", "boot_warning", "power_off"]),
            ([], "", ["set_alarm", "run_jobs", "boot_warning"]),
        ):
            with self.subTest(arguments=arguments, off=off):
                did.clear()
                settings = layers(POWER_OFF_TIME=off)
                with mock.patch.object(schedule.conf, "Layers", lambda settings=settings: settings):
                    schedule.main(arguments)
                self.assertEqual(did, steps)

    def test_what_the_clock_chip_does_not_take(self) -> None:
        rtc, wanted = self.dir / "rtc", at("2027-03-27 07:00")

        def alarm(moment: datetime | None) -> None:
            schedule.set_alarm(moment, lambda: False)

        with mock.patch.object(schedule.os, "access", lambda *_: False):
            alarm(None)
            self.assertEqual(self.events, [])
            alarm(wanted)
            alarm(wanted)
            self.assertEqual(self.events, ["ERROR: scheduled power on impossible, this device has no RTC alarm (rtc0)"])
        (self.dir / "err").unlink()
        rtc.write_text("5")
        self.events.clear()
        with mock.patch.object(Path, "write_text", autospec=True) as refused:  # the chip keeps what it has
            alarm(wanted)
            alarm(wanted)
            alarm(None)
        written = [call.args[1] for call in refused.call_args_list if call.args[0] == rtc]
        self.assertEqual(written[:2], ["0", str(int(wanted.timestamp()))])
        self.assertEqual(
            self.events, ["ERROR: the RTC does not accept the alarm for 27/03 07:00", "ERROR: the RTC keeps its alarm"]
        )

    def test_a_clock_chip_in_local_time(self) -> None:
        adjtime = self.dir / "adjtime"
        with mock.patch.object(schedule, "ADJTIME", adjtime):
            for text, local in ((None, False), ("0.0 0 0.0\n0\nLOCAL\n", True), ("0.0 0 0.0\n0\nUTC\n", False)):
                if text:
                    adjtime.write_text(text)
                self.assertEqual(schedule.rtc_is_local(), local, text)


class Jobs(StoodIn):
    def test_at_the_very_moment_and_when_forced_alone_over_a_session(self) -> None:
        run = at("2027-03-01 09:00")
        line = job("a|09:00|daily||poweroff|*|0|")
        self.assertEqual(jobs.decide(line, run, "", jobs.Moment(run, run, False)), "run")
        self.assertEqual(jobs.decide(line, run, "", jobs.Moment(run, run, True)), "waiting")

    def test_an_update_does_not_wait_for_github(self) -> None:
        with mock.patch.object(jobs.work, "GITHUB_ANSWERED", self.dir / "answered"):
            (self.dir / "answered").touch()
            self.jobs("u|09:00|daily||update|*|0|")
            self.assertFalse((self.dir / "answered").exists())

    def test_a_restart_says_its_text_or_the_usual_one(self) -> None:
        with mock.patch.object(jobs, "cancelled", return_value=True) as asked:
            self.jobs("a|09:00|daily||restart|*|0|", "b|09:00|daily||restart|*|0|Now")
        self.assertEqual([call.args[2] for call in asked.call_args_list], [self.say.show("JOB_IN60"), "Now"])

    def test_comments_are_no_jobs(self) -> None:
        self.jobs("#a|09:00|daily||update|*|0|", " ;b|09:00|daily||update|*|0|")
        self.assertEqual(self.last(), "")

    def test_the_runs_do_not_grow_for_ever(self) -> None:
        (self.dir / "jobs-state").write_text("".join(f"x@{n} done\n" for n in range(2000)))
        self.jobs("u|09:00|daily||update|*|0|")
        self.assertEqual(len((self.dir / "jobs-state").read_text().splitlines()), 1000)

    def test_a_message_that_does_not_start_is_failed(self) -> None:
        with mock.patch.object(jobs.shell, "apart", return_value=False):
            self.jobs("m|09:00|daily||message|*|0|x")
        self.assertEqual(self.last(), "m=failed@2027-03-01T09:00\n")

    def test_what_stops_the_jobs_is_said_once(self) -> None:
        with mock.patch.object(jobs, "_run_due", side_effect=OSError(28, "No space left on device")):
            for _ in range(3):
                jobs.run_jobs(at("2027-03-01 09:01"), at("2027-03-01 08:00"), layers(), self.say)
        self.assertEqual(len(self.events), 1)


if __name__ == "__main__":
    unittest.main()
