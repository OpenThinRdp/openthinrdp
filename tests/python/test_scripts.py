"""The scripts of the site: what is taken from the folder, what runs, as whom and for how long, and who may ask."""

import json
import os
import unittest

from otr import conf, jobs, paths, scripts
from scripts_room import HEADS, Room


class Found(Room):
    def test_the_folder_wins_and_root_s_own_serves_without(self) -> None:
        own = self.script("a", "true\n", "etc")
        self.assertEqual(scripts.find("a"), own)
        kept = self.script("a", "true\n")
        self.assertEqual(scripts.find("a"), kept)

    def test_refused(self) -> None:
        big = "#" * (scripts.LARGEST + 1)
        for name, prepare, why in (
            ("missing", lambda: None, "not on this device"),
            ("../x", lambda: None, "name"),
            ("a b", lambda: None, "name"),
            ("x" * 41, lambda: None, "name"),
            ("big", lambda: self.script("big", big, "etc"), "64 KB"),
            ("link", lambda: self.link("link"), "symbolic link"),
            ("loose", lambda: self.script("loose", "true\n", "etc").chmod(0o664), "others can write"),
            ("theirs", lambda: os.chown(self.script("theirs", "true\n", "etc"), 65534, 0), "not of root"),
        ):
            with self.subTest(name):
                prepare()
                with self.assertRaisesRegex(scripts.Refused, why):
                    scripts.find(name)

    def link(self, name: str) -> None:
        real = self.script("real", "true\n", "etc")
        real.with_name(f"{name}.sh").symlink_to(real)

    def test_a_folder_others_can_write_is_refused(self) -> None:
        self.script("a", "true\n", "etc").parent.chmod(0o777)
        with self.assertRaisesRegex(scripts.Refused, "others can write"):
            scripts.find("a")

    def test_the_head_of_a_script(self) -> None:
        for case in json.loads(HEADS.read_text(encoding="ascii")):
            with self.subTest(case["case"]):
                self.assertEqual(scripts.head(case["text"]), (case["root"], case["seconds"]))


class Launched(Room):
    def test_a_unit_of_its_own_with_its_limits(self) -> None:
        self.script("a", "# timeout: 100\n")
        self.assertTrue(scripts.launch("session", "a", "ann@example.test", "vm1", ""))
        unit, options, command = self.units[0]
        self.assertEqual(unit, "openthinrdp-script-session")
        self.assertEqual(command, ["scripts", "run", "session", "a", "ann@example.test", "vm1", ""])
        self.assertIn("--expand-environment=no", options)
        for limit in ("RuntimeMaxSec=130", "MemoryMax=", "TasksMax=", "OOMPolicy=continue"):
            self.assertTrue(any(limit in option for option in options), limit)

    def test_the_same_event_not_twice(self) -> None:
        self.script("a", "true\n")
        self.free = False
        self.assertFalse(scripts.launch("end", "a"))
        self.assertIn("still running", self.heard())

    def test_jobs_of_two_scripts_do_not_block_each_other(self) -> None:
        for name in ("a", "b"):
            self.script(name, "true\n")
            scripts.launch("job", name)
        self.assertEqual([u[0] for u in self.units], ["openthinrdp-script-job-a", "openthinrdp-script-job-b"])

    def test_refused_is_said_once_and_not_started(self) -> None:
        for _ in range(2):
            self.assertFalse(scripts.launch("session", "gone"))
        self.assertEqual((len(self.units), len(self.said)), (0, 1))
        self.assertIn("gone", self.said[0])

    def test_the_job_of_the_manager(self) -> None:
        job = jobs.Job.parse("j1|2027-03-01 09:00|once||script|*|0|a")
        assert job
        self.script("a", "true\n")
        results = jobs.Results()
        for name, free, result in (("a", True, "done"), ("a", False, "failed"), ("gone", True, "failed")):
            with self.subTest(name=name, free=free):
                self.free = free
                changed = jobs.Job.parse(f"j1|2027-03-01 09:00|once||script|*|0|{name}")
                assert changed
                at = changed.run_at(jobs.datetime(2027, 3, 1, 10))
                # no share: the job does not use one
                jobs.run_job(changed, at, results, conf.Layers(), None)  # type: ignore[arg-type]
                assert at
                self.assertEqual(results.of(changed, at), result)


class Events(Room):
    def names(self) -> list[tuple[str, str]]:
        return [(command[2], command[3]) for _, _, command in self.units]

    def test_session_and_end_once_each(self) -> None:
        self.script("in", "true\n")
        self.script("out", "true\n")
        self.settings = {"SCRIPT_SESSION": "in", "SCRIPT_END": "out"}
        scripts.session_ended("0")  # no session yet: nothing
        scripts.session_opened("ann", "vm1")
        scripts.session_opened("ann", "vm1")  # a reconnection
        scripts.session_ended("12")
        scripts.session_ended("12")
        scripts.session_opened("ann", "vm1")  # a new session
        self.assertEqual(self.names(), [("session", "in"), ("end", "out"), ("session", "in")])
        self.assertEqual(self.units[1][2][4:], ["ann", "vm1", "12"])

    def test_the_end_without_a_script_at_the_start(self) -> None:
        self.script("out", "true\n")
        self.settings = {"SCRIPT_END": "out"}
        scripts.session_opened("ann", "vm1")
        scripts.session_ended("")
        self.assertEqual(self.names(), [("end", "out")])

    def test_what_the_kiosk_says_is_taken_in_a_strict_form_only(self) -> None:
        self.script("in", "true\n")
        self.settings = {"SCRIPT_SESSION": "in"}
        for user, computer, kept_user, kept_computer in (
            ("Ann Smith", "vm1.example.test", "Ann Smith", "vm1.example.test"),
            ("CORP\\ann", "[fd00::1]", "CORP\\ann", "[fd00::1]"),
            ("-rf", "-x", "", ""),
            ("a;reboot", "a b", "", ""),
            ("$(id)", "`id`", "", ""),
        ):
            with self.subTest(user):
                self.units.clear()
                paths.SCRIPT_SESSION_MARK.unlink(missing_ok=True)
                scripts.session_opened(user, computer)
                self.assertEqual(self.units[0][2][4:6], [kept_user, kept_computer])

    def test_ready_once_a_start(self) -> None:
        self.script("a", "true\n")
        self.settings = {"SCRIPT_START": "a", "MGMT_SHARE": ""}
        scripts.start()
        scripts.start()
        self.assertEqual(self.names(), [("start", "a")])

    def test_ready_waits_for_what_is_not_there_yet(self) -> None:
        self.settings = {"MGMT_SHARE": "//server.example.test/thin"}
        scripts.start()  # a new device, its settings not taken yet: not the last word
        self.settings["SCRIPT_START"] = "a"
        scripts.start()  # its script not copied yet
        self.script("a", "true\n")
        scripts.start()
        self.assertEqual(self.names(), [("start", "a")])

    def test_ready_without_a_script_does_not_run_one_given_later(self) -> None:
        for settings, central in (({}, False), ({"MGMT_SHARE": "//server.example.test/thin"}, True)):
            with self.subTest(settings):
                (paths.RUN / scripts.STARTED).unlink(missing_ok=True)
                if central:
                    (paths.STATE / "central-common.conf").write_text("TITLE=a\n")
                self.settings = dict(settings)
                scripts.start()
                self.script("a", "true\n")
                self.settings["SCRIPT_START"] = "a"
                scripts.start()
                self.assertEqual(self.units, [])


if __name__ == "__main__":
    unittest.main()
