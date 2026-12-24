"""The management folder tried from the settings, with a stand-in for mount."""

import subprocess
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from otr import conf, paths
from otr.report import probe, share

SAVED = {"username": "thin", "password": "p|w=x y", "domain": "corp.example"}


class Who(unittest.TestCase):
    def test_account(self) -> None:
        saved = probe.Account("thin", "p|w=x y", "corp.example")
        for name, form, same, found in (
            ("the saved one", {}, True, saved),
            (
                "typed before Save",
                {"MGMT_USER": "EXAMPLE\\new", "MGMT_PASSWORD": "n"},
                True,
                probe.Account("new", "n", "EXAMPLE"),
            ),
            (
                "its domain wins",
                {"MGMT_USER": "a@d.example", "DOMAIN": "x", "MGMT_PASSWORD": "n"},
                False,
                probe.Account("a", "n", "d.example"),
            ),
            ("a new user without password", {"MGMT_USER": "someone"}, True, None),
            ("another folder without password", {}, False, None),
        ):
            with self.subTest(name):
                self.assertEqual(probe.account(form, SAVED, same), found)

    def test_same_share(self) -> None:
        self.assertTrue(probe.same_share("\\\\NAS\\otr\\", "//nas/otr"))
        self.assertFalse(probe.same_share("//nas/otr", "//attacker.example/otr"))


class Test(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_dir = Path(folder.name)
        self.said, self.mounted = [], []
        self.settings = conf.Layers(())
        self.settings.layers = [{"MGMT_SHARE": "\\\\nas\\otr"}]
        for target, name, value in (
            (paths, "RUN", self.run_dir),
            (probe, "started_by_kiosk", lambda: False),
            (probe.events, "event", self.said.append),
            (probe.shell, "succeeds", lambda *_: False),
            (probe, "Device", lambda: mock.Mock(folder_login="username=thin\npassword=pw\n")),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def mount(self, code: int, said: str, made: str = "") -> Callable[..., subprocess.CompletedProcess[str]]:
        def stand_in(unc: str, where: Path, credentials: Path, *options: str) -> subprocess.CompletedProcess[str]:
            self.mounted.append((unc, options, credentials.read_text(), credentials.stat().st_mode & 0o777))
            if made:
                (where / made).mkdir()
            return subprocess.CompletedProcess([], code, said)

        return stand_in

    def test_the_reasons(self) -> None:
        for name, code, said, made, key, detail in (
            ("read", 0, "", "config", "SHARE_TEST_OK", ""),
            ("no config", 0, "", "", "SHARE_TEST_NOCONFIG", ""),
            ("password", 32, "mount error(13): Permission denied", "", "SHARE_TEST_AUTH", None),
            ("folder", 32, "mount error(2): No such file or directory", "", "SHARE_TEST_PATH", None),
            ("name", 32, "mount error: could not resolve address for nas", "", "SHARE_TEST_NAME", None),
            ("server", 32, "mount error(112): Host is down", "", "SHARE_TEST_HOST", None),
            ("no answer", 124, "", "", "SHARE_TEST_HOST", None),
            (
                "another",
                32,
                "x\nmount error(95): Operation not supported",
                "",
                "SHARE_TEST_OTHER",
                "mount error(95): Operation not supported",
            ),
        ):
            with self.subTest(name), mock.patch.object(share, "mount", self.mount(code, said, made)):
                found = probe.test({"MGMT_SHARE": "//nas/otr"}, self.settings)
                self.assertEqual(found[0], key)
                if detail is not None:
                    self.assertEqual(found[1], detail)
        self.assertEqual(self.mounted[0], ("//nas/otr", ("ro",), "username=thin\npassword=pw\n", 0o600))
        self.assertEqual(list(self.run_dir.iterdir()), [])
        self.assertIn("management folder tested from the settings: //nas/otr read", self.said)

    def test_nothing_mounted(self) -> None:
        with mock.patch.object(share, "mount", self.mount(0, "")):
            for form, key in (
                ({}, "SHARE_TEST_NONE"),
                ({"MGMT_SHARE": "nas"}, "SHARE_TEST_NONE"),
                ({"MGMT_SHARE": "//attacker.example/x"}, "SHARE_TEST_NOACCOUNT"),
            ):
                with self.subTest(form=form):
                    self.assertEqual(probe.test(form, self.settings)[0], key)
            with (
                mock.patch.object(probe, "started_by_kiosk", lambda: True),
                mock.patch.object(probe.pin, "check", lambda *_: probe.pin.Verdict.LOCKED),
            ):
                self.assertEqual(probe.test({"MGMT_SHARE": "//nas/otr"}, self.settings)[0], "BAD_PIN_LOCKED")
        self.assertEqual(self.mounted, [])


class Mount(unittest.TestCase):
    def test_for_root_alone(self) -> None:
        with mock.patch.object(share.subprocess, "run") as run:
            share.mount("//s/h", Path("/mnt/x"), Path("/c"), "ro")
        command = run.call_args.args[0]
        self.assertEqual(command[:5], ["timeout", "20", "mount", "-t", "cifs"])
        self.assertIn("ro,credentials=/c,", command[-1])
        self.assertIn("uid=0,gid=0,file_mode=0600,dir_mode=0700", command[-1])
        self.assertNotIn("noperm", command[-1])


if __name__ == "__main__":
    unittest.main()
