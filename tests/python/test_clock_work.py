"""What runs by the clock and at the events: the jobs of the manager, the power schedule, the scripts of the site."""

import contextlib
import io
import os
import stat
import tempfile
import unittest
from datetime import datetime, timedelta
from datetime import time as Time
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import jobs, schedule, scripts
from recorder import settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.events: list[str] = []
        self.done: list[str] = []
        self.patch((jobs.events, "event", self.events.append))

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)


NOW = datetime(2026, 12, 28, 10, 0)  # a Monday


def job(**more: Any) -> jobs.Job:
    made = {"id": "a", "when": "10:00", "repeat": "daily", "days": "", "action": "message", "targets": frozenset("*")}
    return jobs.Job(**{**made, "forced": False, "text": "hi", **more})


class Jobs(Room):
    def setUp(self) -> None:
        super().setUp()
        self.started, self.asked, self.cancel, self.session = True, True, False, None
        self.patch(
            (jobs.paths, "STATE", self.room),
            (jobs.paths, "RUN", self.room),
            (jobs, "FILE", self.room / "jobs.conf"),
            (jobs, "window", lambda *a: list(a)),
            (jobs.shell, "apart", lambda *a, **_: self.done.append(f"apart {a}") or self.started),
            (jobs.shell, "done", lambda *a: self.done.append(" ".join(a)) or self.asked),
            (jobs.work, "GITHUB_ANSWERED", self.room / "github"),
            (jobs.work, "NOW", self.room / "now"),
            (jobs, "cancelled", lambda *a: self.done.append(f"ask {a[1:]}") or self.cancel),
            (jobs.device, "session", lambda: self.session),
            (jobs, "switch_off", self.done.append),
            (jobs.scripts, "launch", lambda *a: self.done.append(f"launch {a}") or self.started),
            (jobs.os, "getpid", lambda: 5),
        )
        self.say = mock.Mock(show=lambda key, *a: key)

    def test_a_job_is_a_fixed_thing(self) -> None:
        with self.assertRaises(AttributeError):
            job().id = "b"  # type: ignore[misc]

    def test_why_it_was_not_done(self) -> None:
        self.assertEqual(sorted(jobs.WHY), ["cancelled", "failed", "off", "skipped", "waiting"])

    def test_its_time(self) -> None:
        once = job(repeat="once", when="2026-12-28T10:00")
        self.assertEqual((once.run_at(NOW), once.run_at(NOW - timedelta(seconds=1))), (NOW, None))
        moment = jobs.Moment(NOW + timedelta(hours=3), NOW - timedelta(days=1), False)
        self.assertEqual(jobs.decide(job(), NOW, "", moment), "")
        self.assertEqual(jobs.decide(job(), NOW, "waiting", moment), "skipped")
        almost = jobs.Moment(NOW + timedelta(hours=3, seconds=-1), moment.booted, False)
        self.assertEqual(jobs.decide(job(), NOW, "", almost), "run")

    def run_one(self, action: str, **more: Any) -> str:
        self.done.clear()
        results = jobs.Results()
        jobs.run_job(job(action=action, **more), NOW, results, settings({"TITLE": "T"}), self.say)
        return results.of(job(action=action, **more), NOW)

    def test_each_action_and_what_came_of_it(self) -> None:
        self.assertEqual(self.run_one("message"), "done")
        self.assertEqual(len(self.done), 1)
        self.assertIn("'openthinrdp-message-5-a', 'T', 'hi', 'OK:0', 900", self.done[0])
        (self.room / "github").write_text("")
        self.assertEqual(self.run_one("update"), "done")
        self.assertEqual(self.done, ["systemctl start --no-block openthinrdp-report.service"])
        self.assertEqual(((self.room / "github").exists(), (self.room / "now").exists()), (False, True))
        self.assertEqual(self.run_one("script", text=" s "), "done")
        self.assertEqual(self.done, ["launch ('job', 's')"])
        self.started, self.asked = False, False
        for action in ("message", "update", "script", "unknown"):
            self.assertEqual(self.run_one(action), "failed", action)

    def test_restart_and_power_off(self) -> None:
        for action, verb, heading in (("restart", "reboot", "JOB_RESTART"), ("poweroff", "poweroff", "JOB_POWEROFF")):
            self.assertEqual(self.run_one(action), "done")
            self.assertEqual(self.done, [f"ask ('{heading}', 'hi')", verb])
        self.session = "anna"
        self.assertEqual((self.run_one("restart", id="b"), self.done[1:]), ("", []))
        self.assertEqual(self.run_one("restart", forced=True), "done")
        self.cancel = True
        self.assertEqual((self.run_one("restart"), self.done[1:]), ("cancelled", []))

    def test_what_is_written_of_the_runs(self) -> None:
        (self.room / "jobs-last").write_text("junk\nb=done@x\na=done@y\n")
        results = jobs.Results()
        results.put(job(), NOW, "failed")
        stamp = NOW.strftime(jobs.events.STAMP)
        self.assertEqual((self.room / "jobs-last").read_text(), f"b=done@x\na=failed@{stamp}\n")
        self.assertEqual(self.events, ["job a (message): failed, an action or a script this device cannot run"])
        results.runs = [str(n) for n in range(2000)]
        results.keep({"a"})
        self.assertEqual((len(results.runs), list(results.last)), (2000, ["a"]))
        results.runs.append("2000")
        results.keep({"a"})
        self.assertEqual((len(results.runs), results.runs[0]), (1000, "1001"))

    def test_the_file_of_the_folder(self) -> None:
        jobs.run_jobs(NOW, NOW - timedelta(days=1), settings({}), self.say)
        self.assertFalse((self.room / "jobs-state").exists())
        line = "a|10:00|daily||message|*|0|hi\n"
        (self.room / "jobs.conf").write_text(f"\ufeff# {line};{line}  #{line}b{line[1:]}")
        jobs.run_jobs(NOW, NOW - timedelta(days=1), settings({}), self.say)
        self.assertEqual([line.split("@")[0] for line in jobs.Results().runs], ["b"])


class Schedule(Room):
    def setUp(self) -> None:
        super().setUp()
        self.patch((schedule, "ALARM_FAILED", self.room / "failed"))

    def test_the_next_power_on(self) -> None:
        hours = schedule.Hours(Time(10, 3), None)
        with self.assertRaises(AttributeError):
            hours.days = "1"  # type: ignore[misc]
        self.assertEqual(hours.next_on(NOW), NOW + timedelta(days=1, minutes=3))
        self.assertEqual(hours.next_on(NOW - timedelta(minutes=1)), NOW + timedelta(minutes=3))
        weekly = schedule.Hours(Time(10, 0), None, "1")
        self.assertEqual(weekly.next_on(NOW), NOW + timedelta(days=7))

    def test_inside_the_hours(self) -> None:
        day = schedule.Hours(Time(8, 0), Time(18, 0), "1")
        for hour, inside in ((8, True), (17, True), (18, False), (7, False)):
            self.assertIs(day.contains(NOW.replace(hour=hour)), inside, hour)
        night = schedule.Hours(Time(22, 0), Time(6, 0), "1")
        self.assertTrue(night.contains(NOW.replace(hour=23)))
        self.assertTrue(night.contains(NOW.replace(hour=5) + timedelta(days=1)))
        self.assertFalse(night.contains(NOW.replace(hour=5)))
        self.assertTrue(schedule.Hours(Time(8, 0), Time(8, 0), "2").contains(NOW))
        self.assertRaises(AssertionError, schedule.Hours(Time(8, 0), None).contains, NOW)

    def test_due_only_on_one_that_was_on(self) -> None:
        off = Time(10, 0)
        for booted, state in ((NOW - timedelta(seconds=1), "due"), (NOW, ""), (NOW + timedelta(seconds=1), "")):
            self.assertEqual(schedule.off_state("", NOW, booted, off)[1], state, booted)

    def alarm(self, at: datetime | None, holds: str | None, takes: bool = True) -> list[str]:
        rtc = self.room / "wakealarm"
        rtc.unlink(missing_ok=True)
        if holds is not None:
            rtc.write_text(holds)
        self.patch((schedule, "RTC", rtc), (schedule.os, "access", lambda *_: True))
        self.events.clear()
        written: list[str] = []
        real = Path.write_text

        def write(path: Path, text: str, *more: Any) -> int:
            if path != rtc:
                return real(path, text, *more)
            written.append(text)
            return real(path, text) if takes else 0

        with mock.patch.object(Path, "write_text", write):
            schedule.set_alarm(at, lambda: False)
        return written

    def test_the_alarm_written_only_when_it_differs(self) -> None:
        at = datetime(2030, 1, 1, 8, 0)
        value = str(int(at.timestamp()))
        self.assertEqual(self.alarm(at, f"{value}\n"), [])
        self.assertEqual(self.alarm(at, "1\n"), ["0", value])
        self.assertEqual(self.events, [f"power on scheduled: {at:%a %d/%m %H:%M}"])
        self.assertEqual(self.alarm(None, "1"), ["0"])
        self.assertEqual(self.events, ["scheduled power on removed"])
        self.assertEqual(self.alarm(at, None, takes=False), ["0", value])
        self.assertEqual(self.events, ["ERROR: the RTC cannot be read: the alarm is not confirmed"])

    def test_every_minute(self) -> None:
        seen: list[Any] = []
        read = [settings({"POWER_OFF_TIME": "20:00", "LANGUAGE": "it"})]
        self.patch(
            (schedule.conf, "for_a_program", lambda: read[0]),
            (schedule, "set_alarm", lambda at, _: seen.append(("alarm", at))),
            (schedule, "run_jobs", lambda now, booted, *_: seen.append(("jobs", now - booted))),
            (schedule, "boot_warning", lambda now, up, *_: seen.append(("warning", up))),
            (schedule, "power_off", lambda now, booted, off, _: seen.append(("off", off))),
            (schedule.texts, "Texts", lambda language: language),
        )
        real = schedule.files.read
        self.patch((schedule.files, "read", lambda p, *a: "120.5 9\n" if str(p) == "/proc/uptime" else real(p, *a)))
        schedule.main(["alarm"])
        self.assertEqual(seen, [("alarm", None)])
        seen.clear()
        schedule.main([])
        up = [("jobs", timedelta(seconds=120.5)), ("warning", 120.5), ("off", Time(20, 0))]
        self.assertEqual(seen[1:], up)
        self.patch((schedule.files, "read", lambda p, *a: None))
        read[0] = settings({})
        seen.clear()
        schedule.main([])
        self.assertEqual(seen[1:], [("jobs", timedelta()), ("warning", 0.0)])
        read[0] = None
        seen.clear()
        schedule.main([])
        self.assertEqual(seen, [])


class Scripts(Room):
    def setUp(self) -> None:
        super().setUp()
        self.kept = self.room / "kept"
        self.kept.mkdir(mode=0o755)
        self.patch(
            (scripts.paths, "STATE", self.room),
            (scripts.paths, "ETC", self.room / "etc"),
            (scripts.paths, "SCRIPT_SESSION_MARK", self.room / "mark"),
            (scripts, "kept", lambda: self.kept),
        )

    def script(self, name: str, text: str) -> Path:
        path = self.kept / f"{name}.sh"
        path.write_text(text)
        path.chmod(0o644)
        return path

    def test_the_limits(self) -> None:
        self.assertEqual((scripts.LARGEST, scripts.LOCK_WAIT, scripts.LINES, scripts.OUTPUT), (65536, 30, 20, 2048))
        with self.assertRaises(AttributeError):
            scripts.Asked("e", "n", "", "", "").name = "x"  # type: ignore[misc]

    def test_what_is_run(self) -> None:
        big = self.script("a", "#" * 65536)
        self.assertEqual(scripts.find("a"), big)
        self.script("a", "#" * 65537)
        self.assertRaisesRegex(scripts.Refused, "larger", scripts.find, "a")
        (self.kept / "b.sh").mkdir(mode=0o755)
        self.assertRaisesRegex(scripts.Refused, "not a file", scripts.find, "b")

    def test_a_refusal_said_again_after_a_run(self) -> None:
        for text in (None, None, "x", None):
            if text:
                self.script("s", text)
            else:
                (self.kept / "s.sh").unlink(missing_ok=True)
            scripts._located("start", "s")
        self.assertEqual(len(self.events), 2)

    def test_the_mark_of_the_session(self) -> None:
        launched: list[tuple[str, ...]] = []
        self.patch((scripts, "launch", lambda *a: launched.append(a)))
        self.patch((scripts.conf, "Layers", lambda: settings({"SCRIPT_SESSION": "in", "SCRIPT_END": "out"})))
        self.assertEqual(scripts.main(["session", "anna", "pc1"]), 0)
        self.assertEqual(stat.S_IMODE((self.room / "mark").stat().st_mode), 0o600)
        self.assertEqual(scripts.main(["end", "3"]), 0)
        self.assertEqual(launched, [("session", "in", "anna", "pc1"), ("end", "out", "anna", "pc1", "3")])

    def test_how_it_was_called(self) -> None:
        ran: list[tuple[str, ...]] = []
        self.patch((scripts, "run", lambda *a: ran.append(a)))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(scripts.main(["run", "e", "n", "u", "c", "1"]), 0)
            self.assertEqual(scripts.main(["nothing"]), 2)
        self.assertEqual(ran, [("e", "n", "u", "c", "1")])

    def test_what_it_is_given(self) -> None:
        account = mock.Mock(pw_dir="/h", pw_name="k", pw_uid=5)
        with mock.patch.dict(os.environ, {"PATH": "/x", "LANG": "it_IT", "SECRET": "1"}):
            given = scripts._environment(account, scripts.Asked("start", "n", "u", "c", "4"))
        self.assertEqual(
            given,
            {"PATH": "/x", "LANG": "it_IT", "HOME": "/h", "USER": "k", "LOGNAME": "k", "OTR_EVENT": "start",
             "OTR_USER": "u", "OTR_COMPUTER": "c", "XDG_RUNTIME_DIR": "/run/user/5"},
        )  # fmt: skip

    def test_the_code_of_its_end(self) -> None:
        for code, said in ((0, 0), (7, 7), (-9, 137)):
            process = mock.MagicMock(returncode=code)
            with (
                mock.patch.object(scripts.script, "chunks", lambda *_: [b"a"]),
                mock.patch.object(scripts.script, "stop"),
            ):
                self.assertEqual(scripts._wait(process, 1), (said, False, b"a"), code)

    def test_run_from_its_start_as_who_it_asks(self) -> None:
        for head, who in (("", "the kiosk account"), ("# run-as: root\n", "root")):
            path = self.script("x", f"{head}echo from $(id -u)\n")
            account = scripts.pwd.getpwnam("root")
            self.events.clear()
            with mock.patch.object(scripts.pwd, "getpwnam", return_value=account) as asked:
                scripts._execute(path, scripts.Asked("start", "x", "", "", ""))
            asked.assert_called_once_with("root" if head else scripts.paths.KIOSK_USER)
            self.assertEqual(self.events[0], f"script x (start): started as {who}")
            self.assertIn("script x (start) | from 0", self.events)


if __name__ == "__main__":
    unittest.main()
