"""What the device does by the clock, asked with a given now; the effects stood in for."""

import contextlib
import os
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from datetime import time as Time
from pathlib import Path
from unittest import mock

import fakes
from fakes import layers
from otr import asking, device, jobs, paths, schedule, shell, texts


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def job(line: str) -> jobs.Job:
    found = jobs.Job.parse(line)
    assert found
    return found


class Clock(unittest.TestCase):
    def test_hours(self) -> None:
        # 2027-03-01 is a Monday
        for name, on, off, days, moment, inside in (
            ("in the day", "08:00", "18:00", "1", "2027-03-01 08:00", True),
            ("at the off time", "08:00", "18:00", "1", "2027-03-01 18:00", False),
            ("a day not chosen", "08:00", "18:00", "2", "2027-03-01 09:00", False),
            ("over midnight, the evening", "22:00", "06:00", "1", "2027-03-01 23:00", True),
            ("over midnight, the morning after", "22:00", "06:00", "1", "2027-03-02 05:59", True),
            ("over midnight, the morning's end", "22:00", "06:00", "1", "2027-03-02 06:00", False),
            ("over midnight, the next evening", "22:00", "06:00", "1", "2027-03-02 23:00", False),
            ("the same time", "08:00", "08:00", "1", "2027-03-02 03:00", True),
        ):
            with self.subTest(name):
                hours = schedule.Hours(Time.fromisoformat(on), Time.fromisoformat(off), days)
                self.assertEqual(hours.contains(at(moment)), inside)

    def test_next_on(self) -> None:
        for name, days, now, found in (
            ("later today", "1234567", "2027-03-01 06:00", "2027-03-01 07:00"),
            ("too close: tomorrow", "1234567", "2027-03-01 06:58", "2027-03-02 07:00"),
            ("a week ahead", "1", "2027-03-01 08:00", "2027-03-08 07:00"),
        ):
            with self.subTest(name):
                self.assertEqual(schedule.Hours(Time(7), None, days).next_on(at(now)), at(found))

    def test_hours_of_the_settings(self) -> None:
        settings = layers(POWER_ON_TIME="7:00", POWER_OFF_TIME="24:00", POWER_ON_DAYS="1, 5 9")
        self.assertEqual(schedule.Hours.of(settings), schedule.Hours(None, None, "15"))

    def test_a_job_of_the_file(self) -> None:
        for name, line, now, run in (
            ("once, passed", "a|2027-03-01 09:00|once||restart|*|0|", "2027-03-01 10:00", "2027-03-01 09:00"),
            ("once, to come", "a|2027-03-01 11:00|once||restart|*|0|", "2027-03-01 10:00", None),
            ("daily, today", "a|09:00|daily||restart|*|0|", "2027-03-01 10:00", "2027-03-01 09:00"),
            ("daily, before midnight", "a|23:30|daily||restart|*|0|", "2027-03-01 00:10", "2027-02-28 23:30"),
            ("weekly, its day", "a|09:00|weekly|1|restart|*|0|", "2027-03-01 10:00", "2027-03-01 09:00"),
            ("weekly, another", "a|09:00|weekly|2|restart|*|0|", "2027-03-01 10:00", None),
            ("a time that is none", "a|soon|once||restart|*|0|", "2027-03-01 10:00", None),
        ):
            with self.subTest(name):
                self.assertEqual(job(line).run_at(at(now)), run and at(run))
        self.assertIsNone(jobs.Job.parse("bad;id|09:00|daily||restart|*|0|"))

    def test_targets(self) -> None:
        cases = (("*", True), ("other,Thin1", True), ("g:SHOP", True), ("g:office", False), ("other", False))
        for targets, mine in cases:
            with self.subTest(targets):
                self.assertEqual(job(f"a|09:00|daily||restart|{targets}|0|").is_for("thin1", "shop"), mine)

    def test_decide(self) -> None:
        run = at("2027-03-01 09:00")
        # action, forced, minutes after its time, switched on after it, written before, session open -> what
        for name, case in (
            ("at its time", ("restart", "0", 1, False, "", False, "run")),
            ("done once", ("restart", "0", 1, False, "done", False, "")),
            ("a session open", ("restart", "0", 1, False, "", True, "waiting")),
            ("still open", ("restart", "0", 2, False, "waiting", True, "")),
            ("the session ended", ("restart", "0", 60, False, "waiting", False, "run")),
            ("forced", ("poweroff", "1", 1, False, "", True, "run")),
            ("a message over the session", ("message", "0", 1, False, "", True, "run")),
            ("3 hours of waiting", ("restart", "0", 180, False, "waiting", True, "skipped")),
            ("3 hours, never seen", ("restart", "0", 240, False, "", False, "")),
            ("switched on after", ("poweroff", "0", 10, True, "", False, "off")),
            ("an update, switched on after", ("update", "0", 10, True, "", False, "run")),
        ):
            with self.subTest(name):
                self.assertEqual(self.decided(run, *case[:4], case[4], case[5]), case[6])

    def decided(self, run: datetime, *case: object) -> str:
        action, forced, minutes, up_after, before, busy = case
        booted = run + timedelta(minutes=1 if up_after else -60)
        state = jobs.Moment(run + timedelta(minutes=int(str(minutes))), booted, bool(busy))
        return jobs.decide(job(f"a|09:00|daily||{action}|*|{forced}|"), run, str(before), state)

    def test_power_off_state(self) -> None:
        booted = at("2027-03-01 08:00")
        for name, before, now, found in (
            ("just passed", "", "2027-03-01 18:01", ("2027-03-01", "due")),
            ("timer very late", "", "2027-03-01 18:05", ("", "")),
            ("cancelled today", "2027-03-01 cancelled", "2027-03-01 18:01", ("2027-03-01", "cancelled")),
            ("waiting past midnight", "2027-02-28 postponed", "2027-03-01 00:30", ("2027-02-28", "postponed")),
            ("a new day", "2027-02-28 done", "2027-03-01 18:00", ("2027-03-01", "due")),
        ):
            with self.subTest(name):
                self.assertEqual(schedule.off_state(before, at(now), booted, Time(18)), found)
        self.assertEqual(schedule.off_state("", at("2027-03-01 18:01"), at("2027-03-01 18:00:30"), Time(18)), ("", ""))


class StoodIn(unittest.TestCase):
    """The clock chip, the state and the programs stood in for."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.events: list[str] = []
        self.ran: list[tuple[str, ...]] = []
        self.answer, self.users = 0, [None]
        fakes.patch_all(
            self,
            (
                (paths, "STATE", self.dir),
                (schedule, "OFF_STATE", self.dir / "off"),
                (schedule, "BOOT_SEEN", self.dir / "boot"),
                (schedule, "ALARM_FAILED", self.dir / "err"),
                (schedule, "RTC", self.dir / "rtc"),
                (jobs, "FILE", self.dir / "jobs.conf"),
                (jobs.work, "DIR", self.dir),
                (jobs.work, "NOW", self.dir / "now"),
                (paths, "RUN", self.dir),
                (schedule.events, "event", self.events.append),
                (shell, "succeeds", self.succeeds),
                (asking.shell, "code", lambda *_, **__: self.answer),
                (device, "session", lambda: self.users[0] if len(self.users) == 1 else self.users.pop(0)),
                (device, "updating", lambda: None),
                (schedule.time, "sleep", lambda _: None),
                (jobs.socket, "gethostname", lambda: "thin1"),
            ),
        )
        self.say = texts.Texts("en")

    def succeeds(self, *command: str) -> bool:
        self.ran.append(command)
        return True

    def jobs(self, *lines: str, now: str = "2027-03-01 09:01") -> None:
        (self.dir / "jobs.conf").write_text("\ufeff# comment\r\n" + "".join(f"{line}\r\n" for line in lines))
        self.ran.clear()
        jobs.run_jobs(at(now), at("2027-03-01 08:00"), layers(), self.say)

    def last(self) -> str:
        return (self.dir / "jobs-last").read_text()


class Effects(StoodIn):
    def test_waiting_then_run_then_forgotten(self) -> None:
        self.users = ["ann"]
        self.jobs("a|09:00|daily||restart|*|0|")
        self.assertEqual(self.last(), "a=waiting@2027-03-01T09:00\n")
        self.assertIn("job a (restart): waiting, remote session open", self.events)
        self.users = [None]
        with self.assertRaises(SystemExit):
            self.jobs("a|09:00|daily||restart|*|0|")
        self.assertEqual(self.ran[-1], ("systemctl", "reboot"))
        self.assertEqual(self.last(), "a=done@2027-03-01T09:00\n")
        self.jobs("a|09:00|daily||restart|*|0|")
        self.assertNotIn(("systemctl", "reboot"), self.ran)
        self.jobs("b|09:00|daily||update|g:x|0|")
        self.assertEqual(self.last(), "")

    def test_nothing_is_written_when_nothing_changed(self) -> None:
        self.jobs("a|03:00|daily||message|nobody|0|x")
        with mock.patch.object(jobs.files, "write") as write:
            self.jobs("a|03:00|daily||message|nobody|0|x")
        write.assert_not_called()

    def test_jobs_that_cannot_be_written_down_stop_nothing_else(self) -> None:
        """A full disk: said, and the rest of the schedule (the power off) goes on."""
        with mock.patch.object(jobs.files, "update", side_effect=OSError(28, "No space left on device")):
            self.jobs("a|09:00|daily||update|*|0|")
        self.assertIn("jobs: not read or not written down ([Errno 28] No space left on device)", self.events)

    def test_cancel(self) -> None:
        self.answer = asking.CANCELLED
        self.jobs("a|09:00|daily||poweroff|thin1|0|")
        self.assertEqual(self.last(), "a=cancelled@2027-03-01T09:00\n")
        self.assertNotIn(("systemctl", "poweroff"), self.ran)

    def test_message_and_update(self) -> None:
        message = "m|09:00|daily||message|*|0|Lunch at $5|sharp"
        self.jobs(message, "u|09:00|daily||update|*|0|", "x|09:00|daily||format|*|0|")
        shown = next(command for command in self.ran if command[0] == "systemd-run")
        self.assertIn("--expand-environment=no", shown)
        self.assertIn("--text=Lunch at $5|sharp", shown)
        self.assertIn(("systemctl", "start", "--no-block", "openthinrdp-report.service"), self.ran)
        self.assertTrue((self.dir / "now").exists())
        self.assertEqual([line.split("=")[0] for line in self.last().split()], ["m", "u", "x"])
        self.assertIn("job x (format): failed, an action or a script this device cannot run", self.events)

    def test_a_time_with_a_zone_stops_no_other_job(self) -> None:
        zoned = datetime(2027, 3, 1, 9, 0, tzinfo=UTC).astimezone().replace(tzinfo=None)
        self.assertEqual(job("z|2027-03-01T09:00:00Z|once||update|*|0|").run_at(datetime(2027, 3, 2)), zoned)
        self.jobs(
            "a|2027-03-01T08:00:00+01:00|once||update|*|0|",
            "b|0001-01-01T00:00:00+14:00|once||update|*|0|",
            "u|09:00|daily||update|*|0|",
        )
        self.assertEqual([line.split("=")[0] for line in self.last().split()], ["a", "u"])

    def test_outside_the_hours(self) -> None:
        now = at("2027-03-01 03:00")
        for name, uptime, answer, users, said, seen in (
            ("warned, off", 120, 0, [None], "switched off, on again Mon 01/03 08:00", True),
            ("kept by hand", 120, asking.CANCELLED, [None], "kept on by the user", True),
            ("a session open", 120, 0, ["ann"], "a session is open", True),
            ("opened meanwhile", 120, 0, [None, "ann"], "opened during the warning", True),
            ("long after the start", 1000, 0, [None], "", True),
        ):
            with self.subTest(name):
                self.events.clear()
                (self.dir / "boot").unlink(missing_ok=True)
                self.answer, self.users = answer, list(users)
                try:
                    schedule.boot_warning(now, uptime, schedule.Hours(Time(8), Time(18)), self.say)
                except SystemExit:
                    pass
                self.assertIn(said, " ".join(self.events))
                self.assertEqual((self.dir / "boot").exists(), seen)
        (self.dir / "boot").unlink()
        with mock.patch.object(schedule, "screen_on", lambda: False):
            schedule.boot_warning(now, 120, schedule.Hours(Time(8), Time(18)), self.say)
        self.assertFalse((self.dir / "boot").exists())

    def test_the_day_it_comes_back_is_written_as_the_language_writes_it(self) -> None:
        for language, day in (("en", "01/03"), ("zh", "03/01")):
            said: list[str] = []
            (self.dir / "boot").unlink(missing_ok=True)
            with mock.patch.object(
                schedule, "cancelled", lambda _say, _title, text, said=said: said.append(text) or True
            ):
                schedule.boot_warning(
                    at("2027-03-01 03:00"), 120, schedule.Hours(Time(8), Time(18)), schedule.texts.Texts(language)
                )
            self.assertIn(day, said[0], language)

    def test_power_off_waits_for_the_session(self) -> None:
        booted = at("2027-03-01 08:00")
        self.users = ["ann"]
        schedule.power_off(at("2027-03-01 18:00:05"), booted, Time(18), self.say)
        self.assertEqual((self.dir / "off").read_text(), "2027-03-01 postponed\n")
        self.users = [None]
        with self.assertRaises(SystemExit):
            schedule.power_off(at("2027-03-02 00:30"), booted, Time(18), self.say)
        self.assertEqual((self.dir / "off").read_text(), "2027-03-01 done\n")
        self.assertEqual(self.ran[-1], ("systemctl", "poweroff"))

    def test_alarm(self) -> None:
        zone = os.environ.get("TZ")
        os.environ["TZ"] = "CET-1CEST,M3.5.0,M10.5.0/3"
        time.tzset()

        def restore() -> None:
            if zone is None:
                del os.environ["TZ"]
            else:
                os.environ["TZ"] = zone
            time.tzset()

        self.addCleanup(restore)
        rtc = self.dir / "rtc"
        for name, moment, local, written in (
            ("winter", "2027-03-27 07:00", False, "1806127200"),
            ("summer time the day after", "2027-03-28 07:00", False, "1806210000"),
            ("a clock in local time", "2027-03-28 07:00", True, "1806217200"),
        ):
            with self.subTest(name):
                rtc.write_text("")
                schedule.set_alarm(at(moment), lambda local=local: local)
                self.assertEqual(rtc.read_text(), written)
        schedule.set_alarm(None, lambda: False)
        self.assertEqual((rtc.read_text(), self.events[-1]), ("0", "scheduled power on removed"))


class Session(unittest.TestCase):
    def test_the_kiosk_file_is_data(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(paths, "KIOSK_RUN", Path(folder)):
            user = Path(folder) / "kiosk.user"
            user.write_bytes(b"al\x1b]0;x\x07ice\nsecond\n")
            self.assertEqual(device.session(), "al]0;xice")  # no control character goes on
            self.assertEqual(device.kiosk_file("kiosk.user", 4), "ond\n")
            user.unlink()
            user.symlink_to("/etc/hostname")
            self.assertEqual(device.kiosk_file("kiosk.user", 100), "")
            self.assertIsNone(device.session())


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
        with mock.patch.object(schedule, "cancelled", lambda *_: written.append(self.state()) or True):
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
