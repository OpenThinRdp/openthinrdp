"""The Bluetooth page, with a bluetoothctl that says what the test wants."""

import contextlib
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import bluetooth, files

LISTED = (
    "Device AA:BB:CC:DD:EE:01 Speaker\t1\nDevice AA:BB:CC:DD:EE:02 Mouse\n"
    "Device AA:BB:CC:DD:EE:03 AA-BB-CC-DD-EE-03\nDevice AA:BB:CC:DD:EE:04 Key\x1bboard\nDevice nonsense Bad\n"
)
MAC = "AA:BB:CC:DD:EE:09"


class Page(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        (self.dir / "hci0").mkdir()
        self.asked: list[str] = []
        self.ran: list[str] = []
        self.said: list[str] = []
        self.says = {
            "devices": (0, LISTED),
            "devices Paired": (0, "Device AA:BB:CC:DD:EE:02 Mouse\n"),
            "info": (0, "\tName: Headset\n"),
        }
        fakes.patch_all(
            self,
            (
                (bluetooth, "ADAPTERS", self.dir),
                (bluetooth, "LOCK", self.dir / "lock"),
                (bluetooth, "LOCK_WAIT", 0),
                (bluetooth, "bluetoothctl", self.ctl),
                (bluetooth, "started_by_kiosk", lambda: False),
                (bluetooth.shell, "succeeds", lambda *c: self.ran.append(" ".join(c)) or True),
                (bluetooth.need, "install", lambda _: True),
                (bluetooth.shutil, "which", lambda _: "/usr/bin/bluetoothctl"),
                (bluetooth.events, "event", self.said.append),
            ),
        )

    def ctl(self, *arguments: str) -> tuple[int, str]:
        self.asked.append(" ".join(arguments))
        word = next((w for w in ("pair", "remove", "info") if w in arguments), " ".join(arguments))
        return self.says.get(word, (0, ""))

    def run_it(self, *arguments: str) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            return bluetooth.main(list(arguments)), out.getvalue()

    def test_scan(self) -> None:
        self.assertEqual(
            self.run_it("scan"),
            (0, "AA:BB:CC:DD:EE:01\tSpeaker1\t0\nAA:BB:CC:DD:EE:02\tMouse\t1\nAA:BB:CC:DD:EE:04\tKeyboard\t0\n"),
        )

    def test_a_name_cannot_turn_the_line_around(self) -> None:
        self.says["devices"] = (0, "Device AA:BB:CC:DD:EE:05 Pad\u202e1\u200b\u2028x\n")
        self.assertEqual(self.run_it("scan"), (0, "AA:BB:CC:DD:EE:05\tPad1x\t0\n"))

    def test_a_bad_address_is_not_asked(self) -> None:
        for arguments in (("pair", "AA:BB;id"), ("pair", "zz"), ("remove", ""), ("forget", MAC)):
            with self.subTest(arguments):
                self.assertEqual(self.run_it(*arguments)[0], 2)
        self.assertEqual(self.asked, [])

    def test_pair(self) -> None:
        self.says["pair"] = (0, "Pairing successful\n")
        self.assertEqual(self.run_it("pair", MAC.lower())[0], 0)
        self.assertIn(f"trust {MAC}", self.asked)
        self.assertIn(f"--timeout 10 connect {MAC}", self.asked)
        self.assertEqual(self.said, [f"Bluetooth: Headset ({MAC}) paired"])
        self.asked.clear()
        self.says["pair"] = (0, "Failed to pair: org.bluez.Error.AuthenticationFailed\n")
        self.assertEqual(self.run_it("pair", MAC), (1, ""))
        self.assertNotIn(f"trust {MAC}", self.asked)

    def test_remove(self) -> None:
        for code, words, result in ((0, "", 0), (1, "Failed to remove device", 1), (0, "removed but Failed to x", 1)):
            with self.subTest(words=words):
                self.says["remove"] = (code, words)
                found, shown = self.run_it("remove", MAC)
                self.assertEqual((found, bool(shown)), (result, bool(result)))
        self.assertEqual(self.said[0], f"Bluetooth: {MAC} removed")

    def test_a_list_not_given_is_not_an_empty_one(self) -> None:
        self.says["devices Paired"] = (1, "")
        self.assertEqual(self.run_it("remove", MAC)[0], 0)
        self.assertNotIn("systemctl disable bluetooth", self.ran)
        self.assertEqual(self.run_it("scan"), (1, ""))
        self.says["devices Paired"] = (0, "")
        self.run_it("remove", MAC)
        self.assertIn("systemctl disable bluetooth", self.ran)

    def test_busy_no_adapter_and_wrong_pin(self) -> None:
        with files.locked(self.dir / "lock", 0):
            self.assertEqual(self.run_it("scan")[0], 6)
        with (
            mock.patch.object(bluetooth, "started_by_kiosk", lambda: True),
            mock.patch.object(bluetooth.pin, "check", lambda *_: bluetooth.pin.Verdict.WRONG),
            mock.patch.object(bluetooth.sys, "stdin", mock.Mock(buffer=io.BytesIO(b"9999\n"))),
        ):
            code, shown = self.run_it("pair", MAC)
        self.assertEqual(code, 5)
        self.assertIn("PIN", shown)
        (self.dir / "hci0").rmdir()
        self.assertEqual(self.run_it("scan")[0], 3)


class Mute(unittest.TestCase):
    def test_a_bluetoothctl_that_does_not_answer_is_left(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "hci0").mkdir()
            program = Path(folder) / "bluetoothctl"
            program.write_text("#!/bin/sh\nexec sleep 8\n")
            program.chmod(0o755)
            with (
                mock.patch.object(bluetooth, "ADAPTERS", Path(folder)),
                mock.patch.object(bluetooth, "LOCK", Path(folder) / "lock"),
                mock.patch.object(bluetooth, "CTL_MOST", 0.3, create=True),
                mock.patch.object(bluetooth.shell, "succeeds", lambda *_: True),
                mock.patch.object(bluetooth.shell, "active", lambda _: True),
                mock.patch.object(bluetooth.events, "event", lambda _: None),
                mock.patch.dict(os.environ, PATH=f"{folder}:{os.environ['PATH']}"),
            ):
                started = time.monotonic()
                self.assertEqual(bluetooth.main(["scan"]), 1)
            self.assertLess(time.monotonic() - started, 4)


if __name__ == "__main__":
    unittest.main()
