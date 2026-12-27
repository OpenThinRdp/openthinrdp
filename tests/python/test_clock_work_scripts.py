"""What runs by the clock and at the events: the jobs of the manager, the power schedule, the scripts of the site."""

import contextlib
import io
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from clock_work_room import Room
from otr import scripts
from recorder import settings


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
            scripts.Asked("e", "n", "", "", "").name = "x"  # type: ignore[misc]  # frozen: that it refuses is the test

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
