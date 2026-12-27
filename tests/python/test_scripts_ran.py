"""The scripts of the site: what is taken from the folder, what runs, as whom and for how long, and who may ask."""

import contextlib
import hashlib
import io
import os
import pwd
import time
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from otr import paths, scripts
from otr.report import site_scripts as taken
from otr.report.trust import Mode
from scripts_room import Room, Share, Trust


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
        def taken(path: Path, wait: float) -> Iterator[bool]:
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
        taken.sync(trust)  # type: ignore[arg-type]  # only what sync uses of the folder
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
