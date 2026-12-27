"""The settings: values, kinds, the rules between them, what the kiosk may save."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import files, texts
from otr.net import eap
from otr.secret import Secret
from otr.settings import apply, central, folder, kiosk, pin, save
from settings_room import SCHEMA, SettingsDevice, check, layers, said


class Kiosk(unittest.TestCase):
    def test_the_first_start_asks_no_pin_later_everything_does(self) -> None:
        with (
            mock.patch.object(pin, "check", return_value=pin.Verdict.WRONG),
            mock.patch.object(central, "managed", return_value=False),
        ):
            self.assertFalse(kiosk.pin_given({"LANGUAGE": "it", "KEYBOARD": "it"}, layers()))
            for given, saved in (
                ({"LANGUAGE": "it", "TITLE": "a"}, {}),
                ({"LANGUAGE": "it"}, {"BROKER": "pc1"}),
                ({}, {}),
            ):
                with self.assertRaises(kiosk.Refused):
                    kiosk.pin_given(given, layers(saved))

    def pending(self, given: dict[str, str], *, with_pin: bool) -> list[str]:
        with (
            mock.patch.object(central, "keys", return_value={"TITLE", "WIFI_PSK"}),
            mock.patch.object(kiosk.events, "event"),
        ):
            c = check(given)
            with mock.patch.object(pin, "saved", return_value="hash"):
                return kiosk.pending(c, with_pin=with_pin)

    def test_with_a_folder(self) -> None:
        self.assertEqual(self.pending({"TITLE": "a", "SHUTDOWN_SECS": "5"}, with_pin=True), ["TITLE"])
        for given, with_pin in (
            ({"TITLE": "a"}, False),
            ({"SSH": "on"}, True),
            ({"WIFI_PSK": "password1"}, True),
            ({"HOSTNAME": "b"}, True),
        ):
            with self.assertRaises(kiosk.Refused, msg=str(given)):
                self.pending(given, with_pin=with_pin)

    def test_the_scripts_are_not_the_kiosk_s_to_choose(self) -> None:
        kiosk.scripts_locked(check({"SCRIPT_START": ""}))
        with mock.patch.object(kiosk.events, "event"):
            for key in ("SCRIPT_START", "SCRIPT_SESSION", "SCRIPT_END"):
                with self.assertRaises(kiosk.Refused, msg=key):
                    kiosk.scripts_locked(check({key: "a"}))

    def test_a_save_of_the_kiosk_with_a_script_is_refused_even_with_the_pin(self) -> None:
        with (
            mock.patch.object(pin, "check", return_value=pin.Verdict.RIGHT),
            mock.patch.object(save, "store") as store,
            mock.patch.object(central, "keys", return_value=None),
            self.assertRaises(kiosk.Refused),
        ):
            given, device = check({"SCRIPT_END": "a"}), SettingsDevice(from_kiosk=True)
            save._run(given, device, texts.Texts("en"), only_check=False)
        store.assert_not_called()

    def test_the_name_of_a_script(self) -> None:
        for good in ("a", "set-volume_2", "x" * 40, ""):
            self.assertEqual(said(check({"SCRIPT_START": good})), [], good)
        for bad in ("a.sh", "../a", "a b", "x" * 41):
            self.assertEqual(said(check({"SCRIPT_START": bad})), ["BAD_SCRIPT"], bad)


class Texts(unittest.TestCase):
    def test_a_value_is_never_a_format(self) -> None:
        t = texts.Texts("en")
        t.texts = {"A": "one %s two %s.", "B": "none"}
        self.assertEqual(
            [t.say("A", "%s", "x"), t.say("A", "x"), t.say("B", "x"), t.say("B")],
            ["one %s two x.", "one x two %s.", "none", "none"],
        )

    def test_a_translation_keeps_the_shape_of_english(self) -> None:
        for text, good in (
            ("a %s <b>x</b>", True),
            ("a", False),
            ("%s %b", False),
            ("%s 50%%", True),
            ("%s <img>", False),
        ):
            self.assertEqual(texts.fits(text, "in %s"), good, text)


class FolderFiles(unittest.TestCase):
    def test_the_last_line_wins_and_the_spaces_go(self) -> None:
        self.assertEqual(central.parse("\ufeffTITLE = a\r\n# x\n  TITLE=b c \r\nSSH=\n"), {"TITLE": "b c", "SSH": ""})

    def test_what_is_of_one_device_comes_only_from_its_file(self) -> None:
        copies = {
            "common": "WAKE_MAC=aa:bb:cc:dd:ee:ff\nTITLE=site",
            "group": "HOSTNAME=x\nTITLE=group\nOTHER=1",
            "host": "HOSTNAME=pc1",
        }
        with mock.patch.object(folder.files, "read", side_effect=lambda f: copies.get(f.stem.removeprefix("central-"))):
            taken = folder.Folder({"WAKE_MAC", "TITLE", "HOSTNAME"}, set(SCHEMA.lists["hostonly"]))
        self.assertEqual(taken.given, {"TITLE": "group", "HOSTNAME": "pc1"})
        taken.given["MGMT_PASSWORD"] = "hunter2"
        self.assertEqual(taken.hide("- bad: hunter2"), "- bad: (hidden)")


class Patterns(unittest.TestCase):
    def test_the_identity_of_802_1x_is_what_the_network_takes(self) -> None:
        self.assertEqual(SCHEMA.patterns["eapid"].pattern, f"^{eap.IDENTITY.pattern}$")


class Apply(unittest.TestCase):
    def test_a_save_that_waits_too_long_is_said_and_saves_nothing(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        lock = Path(folder.name) / "lock"
        with (
            mock.patch.object(save, "LOCK", lock),
            mock.patch.object(save, "LOCK_WAIT", 0),
            mock.patch.object(save, "store") as store,
            files.locked(lock, 0),
        ):
            done, said = save.save({"TITLE": "a"}, mock.Mock())
        self.assertEqual((done, len(said)), (False, 1))
        store.assert_not_called()

    def test_the_domain_of_the_account_wins(self) -> None:
        self.assertEqual(apply.split_account("AD\\u", "other"), ("u", "AD"))
        self.assertEqual(apply.split_account("u@ad.example", ""), ("u", "ad.example"))
        self.assertEqual(apply.account_file("u", "p", "AD"), "username=u\npassword=p\ndomain=AD\n")
        self.assertEqual(apply.account_file("u", "p", ""), "username=u\npassword=p\n")

    @unittest.skipUnless(os.path.exists("/dev/full") and os.geteuid() == 0, "root on Linux")
    def test_a_secret_not_written_is_told_and_the_old_one_stays(self) -> None:
        old = Path("/etc/openthinrdp/smb.cred")
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_text("username=before\n", encoding="ascii")
        full = OSError(28, "No space left on device")
        try:
            with mock.patch.object(files.os, "replace", side_effect=full):
                self.assertFalse(Secret("smb.cred").keep("username=after\n"))
            self.assertEqual(old.read_text(encoding="ascii"), "username=before\n")
        finally:
            old.unlink()


class PinGiven(unittest.TestCase):
    def test_what_needs_the_pin_says_whether_it_was_given_right(self) -> None:
        with mock.patch.object(pin, "check", lambda *_: pin.Verdict.RIGHT):
            self.assertIs(kiosk.pin_given({"TITLE": "a", "SETTINGS_PIN": "1"}, fakes.layers()), True)
        with mock.patch.object(pin, "check", lambda *_: pin.Verdict.WRONG):
            self.assertRaises(kiosk.Refused, kiosk.pin_given, {"TITLE": "a"}, fakes.layers())
        self.assertIs(kiosk.pin_given({"LANGUAGE": "it"}, fakes.layers()), False)


if __name__ == "__main__":
    unittest.main()
