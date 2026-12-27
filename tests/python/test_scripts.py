"""The scripts of the site: what is taken from the folder, what runs, as whom and for how long, and who may ask."""

import contextlib
import hashlib
import io
import json
import os
import pwd
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fakes import patch_all
from otr import conf, events, jobs, paths, scripts, shell
from otr.report import site_scripts as taken
from otr.report.share import Share as RealShare
from otr.report.trust import Manifest, Mode
from otr.report.trust import Trust as Judge

# the same cases as the manager reads them by
HEADS = Path(__file__).resolve().parents[1] / "fixtures/script-heads.json"


class Room(unittest.TestCase):
    """A device of its own in a temporary folder: state, /etc, /run, the events and the units asked of systemd."""

    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.room.chmod(0o755)  # the kiosk account reads the scripts in it
        for name in ("state", "etc", "run"):
            (self.room / name).mkdir(mode=0o755)
        self.said: list[str] = []
        self.units: list[tuple[str, tuple[str, ...], list[str]]] = []
        self.free = True  # systemd takes a unit of this name
        self.settings: dict[str, str] = {}
        real = conf.Layers

        def read(*_: object) -> conf.Layers:
            made = real(())
            made.layers = [self.settings]
            return made

        patch_all(
            self,
            (
                (paths, "STATE", self.room / "state"),
                (paths, "ETC", self.room / "etc"),
                (paths, "RUN", self.room / "run"),
                (paths, "SCRIPT_SESSION_MARK", self.room / "run/session"),
                (events, "event", self.said.append),
                (shell, "apart", self.apart),
                (conf, "Layers", read),
            ),
        )

    def apart(self, unit: str, *command: object, options: tuple[str, ...] = ()) -> bool:
        if self.free:
            self.units.append((unit, tuple(options), [str(word) for word in command[1:]]))
        return self.free

    def script(self, name: str, text: str, folder: str = "state") -> Path:
        where = self.room / folder / "scripts"
        where.mkdir(mode=0o755, exist_ok=True)
        path = where / f"{name}.sh"
        path.write_text(text, encoding="utf-8")
        path.chmod(0o644)
        return path

    def heard(self) -> str:
        return "\n".join(self.said)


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
                jobs.run_job(changed, at, results, conf.Layers(), None)  # type: ignore[arg-type]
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


class Ran(Room):
    """The program of the unit, with real shells."""

    def run_script(self, text: str, event: str = "job", code: str = "") -> str:
        self.script("a", text)
        scripts.run(event, "a", "ann", "vm1", code)
        return self.heard()

    def test_the_account_of_the_kiosk_unless_root_is_asked(self) -> None:
        kiosk = pwd.getpwnam(paths.KIOSK_USER)
        said = self.run_script("id -un; echo $HOME $USER\n")
        self.assertIn(f"| {kiosk.pw_name}\n", said + "\n")
        self.assertIn(f"| {kiosk.pw_dir} {kiosk.pw_name}", said)
        self.assertIn("as the kiosk account", said)
        self.said.clear()
        self.assertIn("| root", self.run_script("# run-as: root\nid -un\n"))

    def test_what_it_is_given(self) -> None:
        os.environ["PASSWORD"] = "hunter2"
        self.addCleanup(os.environ.pop, "PASSWORD")
        said = self.run_script('echo "$OTR_EVENT/$OTR_USER/$OTR_COMPUTER/$OTR_CODE/${PASSWORD-none}"\n', "end", "12")
        self.assertIn("| end/ann/vm1/12/none", said)
        self.said.clear()
        said = self.run_script('echo "${OTR_CODE-unset} $XDG_RUNTIME_DIR"\n')
        self.assertIn(f"| unset /run/user/{pwd.getpwnam(paths.KIOSK_USER).pw_uid}", said)

    def test_the_end_and_what_it_wrote(self) -> None:
        said = self.run_script("echo one; echo two >&2; exit 3\n")
        self.assertIn("script a (job): finished with code 3 in ", said)
        self.assertIn("| one\n", said + "\n")
        self.assertIn("| two", said)
        last = (paths.STATE / "scripts-last").read_text()
        self.assertRegex(last, r"^job=a\|3\|\d{4}-\d\d-\d\dT\d\d:\d\d\n$")

    def test_the_last_lines_alone(self) -> None:
        said = self.run_script("seq 1 100; printf 'x\\033[31mred\\n'\n")
        self.assertNotIn("| 80\n", said + "\n")
        self.assertIn("| 82\n", said)
        self.assertNotIn("\033", said)
        self.said.clear()
        said = self.run_script("yes abcdefghij | head -c 100000000 | tr -d '\\n'; echo\n")
        self.assertLess(len(said), scripts.OUTPUT + 500)

    def test_stopped_at_its_time_even_while_it_writes(self) -> None:
        for text in ("# timeout: 1\nsleep 30\n", "# timeout: 1\nwhile :; do echo y; done\n"):
            with self.subTest(text):
                self.said.clear()
                began = time.monotonic()
                said = self.run_script(text)
                self.assertLess(time.monotonic() - began, 8)
                self.assertIn("stopped after 1 s", said)
                self.assertIn("job=a|124|", (paths.STATE / "scripts-last").read_text())

    def test_one_result_for_each_event(self) -> None:
        self.run_script("true\n", "start")
        self.run_script("exit 1\n", "end")
        self.run_script("exit 2\n", "start")
        kept = dict(line.split("=") for line in (paths.STATE / "scripts-last").read_text().splitlines())
        self.assertEqual(sorted(kept), ["end", "start"])
        self.assertTrue(kept["start"].startswith("a|2|"))

    def test_a_result_is_not_written_without_the_lock(self) -> None:
        """Else the line of the other script writing now would be lost."""

        @contextlib.contextmanager
        def taken(path: Path, wait: float):
            yield False

        with mock.patch.object(scripts.files, "locked", taken):
            self.run_script("true\n", "start")
        self.assertFalse((paths.STATE / "scripts-last").exists())
        self.assertIn("its result not kept", self.heard())

    def test_refused_when_it_runs(self) -> None:
        self.script("a", "true\n").chmod(0o666)
        scripts.run("job", "a", "", "", "")
        self.assertIn("others can write", self.heard())
        self.assertFalse((paths.STATE / "scripts-last").exists())


class Share:
    names = RealShare.names

    def __init__(self, root: Path) -> None:
        self.root = root

    def take(self, name: str) -> Path | None:
        copy = self.root.parent / name.replace("/", "_")
        try:
            copy.write_bytes((self.root / name).read_bytes())
        except OSError:
            return None
        return copy

    def has(self, name: str) -> bool:
        return (self.root / name).is_file()


class Trust:
    """What report.trust.Trust says of a file, from a manifest written here."""

    judged = Judge.judged

    def __init__(self, share: Share, mode: Mode, listed: dict[str, str]) -> None:
        self.share, self.mode, self.manifest = share, mode, Manifest(1, "required", listed)

    def refusal(self, name: str, copy: Path) -> str:
        sha = hashlib.sha256(copy.read_bytes()).hexdigest()
        return "" if self.manifest.files.get(name) == sha else "is not the file the signed manifest lists"


class Taken(Room):
    def setUp(self) -> None:
        super().setUp()
        self.folder = self.room / "share/config/scripts"
        self.folder.mkdir(parents=True)
        self.kept = self.room / "state/scripts"
        self.listed: dict[str, str] = {}

    def offer(self, name: str, text: str = "true\n", *, listed: bool = True) -> None:
        (self.folder / f"{name}.sh").write_text(text)
        if listed:
            self.listed[f"config/scripts/{name}.sh"] = hashlib.sha256(text.encode()).hexdigest()

    def sync(self, mode: Mode = Mode.MANIFEST) -> list[str]:
        trust = Trust(Share(self.room / "share"), mode, self.listed)
        taken.sync(trust)  # type: ignore[arg-type]
        return sorted(p.name for p in self.kept.glob("*.sh")) if self.kept.is_dir() else []

    def test_a_listed_script_is_copied_whole(self) -> None:
        self.offer("a", "echo a\n")
        self.assertEqual(self.sync(), ["a.sh"])
        self.assertEqual((self.kept / "a.sh").read_text(), "echo a\n")
        modes = tuple(path.stat().st_mode & 0o777 for path in (self.kept, self.kept / "a.sh"))
        self.assertEqual(modes, (0o755, 0o644))
        self.assertEqual(scripts.find("a"), self.kept / "a.sh")

    def test_refused(self) -> None:
        self.offer("strange name")
        self.offer("unlisted", listed=False)
        self.offer("big", "#" * (scripts.LARGEST + 1))
        (self.folder / "linked.sh").symlink_to(self.folder / "unlisted.sh")
        self.listed["config/scripts/linked.sh"] = hashlib.sha256(b"true\n").hexdigest()
        self.assertEqual(self.sync(), [])
        for name, why in (("strange", "name"), ("unlisted", "manifest"), ("big", "64 KB"), ("linked", "symbolic")):
            self.assertRegex(self.heard(), f"{name}[^\n]*REFUSED[^\n]*{why}")
        before = len(self.said)
        self.sync()
        self.assertEqual(len(self.said), before)  # said once

    def test_an_older_version_put_back_leaves_the_newer(self) -> None:
        self.offer("a", "new\n")
        self.sync()
        self.offer("a", "old\n", listed=False)
        self.sync()
        self.assertEqual((self.kept / "a.sh").read_text(), "new\n")

    def test_another_name_for_a_signed_script_is_refused(self) -> None:
        self.offer("a")
        (self.folder / "a.sh").rename(self.folder / "b.sh")
        self.assertEqual(self.sync(), [])

    def test_without_signed_configuration_nothing(self) -> None:
        for mode in (Mode.FREE, Mode.SIG):
            with self.subTest(mode):
                self.offer("a")
                self.sync()
                self.assertEqual(self.sync(mode), [])
                self.assertIn("signed configuration", self.heard())

    def test_hold_keeps_the_copies(self) -> None:
        self.offer("a")
        self.sync()
        (self.folder / "a.sh").unlink()
        self.listed.clear()
        self.assertEqual(self.sync(Mode.HOLD), ["a.sh"])

    def test_gone_from_the_folder_gone_from_the_device(self) -> None:
        self.offer("a")
        self.offer("b")
        self.sync()
        (self.folder / "a.sh").unlink()
        self.assertEqual(self.sync(), ["a.sh", "b.sh"])  # listed and not there: a folder copied in part
        del self.listed["config/scripts/a.sh"]
        self.assertEqual(self.sync(), ["b.sh"])

    def test_no_management_folder_no_copies(self) -> None:
        self.offer("a")
        self.sync()
        taken.forget()
        self.assertEqual(list(self.kept.glob("*.sh")), [])


class Usage(unittest.TestCase):
    def test_wrong_arguments_say_how_it_is_run(self) -> None:
        with mock.patch("sys.stderr", new_callable=io.StringIO) as said:
            self.assertEqual(scripts.main(["nope"]), 2)
        self.assertIn("run scripts run EVENT NAME USER COMPUTER CODE", said.getvalue())


if __name__ == "__main__":
    unittest.main()
