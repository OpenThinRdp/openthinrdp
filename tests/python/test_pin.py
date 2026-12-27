"""The PIN of the settings: where its hash is, how it is compared, counted and moved to the file of root."""

import hashlib
import io
import os
import unittest
from unittest import mock

import fakes
from otr import files, paths
from otr.settings import pin

PLAIN = hashlib.sha256(b"1234").hexdigest()
OTHER = hashlib.sha256(b"9999").hexdigest()
LINE = "SETTINGS_PIN_SHA256="


def salted(typed: str) -> str:
    salt = b"s" * 16
    return f"pbkdf2-sha256:1000:{salt.hex()}:{hashlib.pbkdf2_hmac('sha256', typed.encode(), salt, 1000).hex()}"


class Kept(fakes.Device):
    """A device with its files of root and its two settings files in a folder of its own."""

    def setUp(self) -> None:
        super().setUp()
        for owner, name in ((pin, "OWN"), (pin, "SITE"), (pin, "FAILS"), (pin, "LOCK"), (pin, "HANDBACK")):
            self.patch(owner, name, self.folder / "root" / name)
        (self.folder / "root").mkdir()
        self.patch(paths, "CONF", self.folder / "conf")
        self.patch(paths, "SITE", self.folder / "site")
        self.patch(pin, "ROUNDS", 1000)
        self.patch(pin.device, "updating", lambda: None)


class Where(Kept):
    def test_the_file_of_the_device_then_of_the_organization_then_the_settings(self) -> None:
        settings = fakes.layers(SETTINGS_PIN_SHA256="in-settings")
        self.assertEqual((pin.saved(settings), pin.is_set(settings)), ("in-settings", True))
        self.assertEqual((pin.saved(fakes.layers()), pin.is_set(fakes.layers())), ("", False))
        pin.SITE.write_text("site\n")
        self.assertEqual((pin.saved(settings), pin.base(settings)), ("site", "site"))
        pin.OWN.write_text("own\n")
        self.assertEqual((pin.saved(settings), pin.base(settings)), ("own", "site"))
        pin.OWN.write_text("")  # an empty one: no PIN
        self.assertEqual((pin.saved(settings), pin.is_set(settings)), ("", False))

    def test_a_pin_like_the_organization_s_leaves_no_file_of_the_device(self) -> None:
        pin.SITE.write_text("site")
        pin.store("mine", fakes.layers())
        self.assertEqual((pin.OWN.read_text(), pin.OWN.stat().st_mode & 0o777), ("mine", 0o600))
        pin.store("site", fakes.layers())
        self.assertFalse(pin.OWN.exists())
        pin.store("site", fakes.layers())


class Typed(Kept):
    def test_the_salted_form_and_the_plain_one(self) -> None:
        for stored in (PLAIN, salted("1234")):
            self.assertEqual((pin.matches(stored, "1234"), pin.matches(stored, "1235")), (True, False), stored)
        self.assertFalse(pin.matches("pbkdf2-sha256:x", "1234"))

    def test_a_pin_saved_while_the_old_one_is_salted_stays(self) -> None:
        pin.OWN.write_text(PLAIN)
        derived = pin._derived

        def meanwhile(typed: str, salt: bytes, rounds: int) -> str:
            pin.OWN.write_text(OTHER)
            return derived(typed, salt, rounds)

        with mock.patch.object(pin, "_derived", meanwhile):
            pin._upgrade(PLAIN, "1234")
        self.assertEqual(pin.OWN.read_text(), OTHER)

    def test_the_right_one_puts_the_salted_form_where_the_plain_one_was(self) -> None:
        for where in (pin.OWN, pin.SITE):
            with self.subTest(where.name):
                pin.OWN.unlink(missing_ok=True)
                where.write_text(PLAIN)
                self.assertIs(pin.check("1234", "a test"), pin.Verdict.RIGHT)
                stored = where.read_text()
                self.assertTrue(stored.startswith("pbkdf2-sha256:1000:"))
                self.assertEqual(where.stat().st_mode & 0o777, 0o600)
                self.assertIs(pin.check("1234", "a test"), pin.Verdict.RIGHT)
                self.assertEqual(where.read_text(), stored)  # not salted again
                self.assertEqual(pin.OWN.exists(), where == pin.OWN)
        self.assertIn("salted form", self.events())

    def test_without_a_pin_anything_is_right_and_an_empty_one_never_counts(self) -> None:
        self.assertIs(pin.check("", "a test"), pin.Verdict.RIGHT)
        pin.OWN.write_text(PLAIN)
        said = [pin.check("", "a test") for _ in range(pin.TRIES + 1)]
        self.assertEqual(set(said), {pin.Verdict.WRONG})
        self.assertIs(pin.check("1234", "a test"), pin.Verdict.RIGHT)

    def test_the_lock_doubles_from_a_minute_to_an_hour(self) -> None:
        pin.OWN.write_text(PLAIN)
        self.patch(pin.time, "time", lambda: 100_000.0)
        for rounds, seconds in ((0, 60), (1, 120), (6, 3600), (20, 3600)):
            for ago, locked in ((seconds - 1, True), (seconds, False)):
                with self.subTest(rounds=rounds, ago=ago):
                    pin.FAILS.write_text(f"5 {100_000 - ago} {rounds}\n")
                    self.assertEqual(pin.check("0", "a test") is pin.Verdict.LOCKED, locked)
        pin.FAILS.write_text("5 0 0\n")
        pin.check("0", "a test")
        self.assertEqual(files.value(pin.FAILS), "1 100000 1")  # a new round

    def test_counted_from_the_first_wrong_one_in_a_folder_made_for_it(self) -> None:
        pin.OWN.write_text(PLAIN)
        self.patch(pin, "FAILS", self.folder / "new/fails")
        self.assertIs(pin.check("0", "the kiosk"), pin.Verdict.WRONG)
        self.assertTrue(pin.FAILS.is_file())
        self.assertIn("wrong PIN (the kiosk for the kiosk account)", self.events())

    def test_the_hash_of_a_settings_file_is_moved_before_it_is_compared(self) -> None:
        paths.CONF.write_text(f"{LINE}{PLAIN}\n")
        self.assertIs(pin.check("0", "a test"), pin.Verdict.WRONG)
        self.assertTrue(pin.OWN.exists())

    def test_the_command(self) -> None:
        pin.OWN.write_text(PLAIN)
        for typed, said in (("1234\n", "ok"), ("1\n", "wrong")):
            stdin = mock.Mock(buffer=io.BytesIO(typed.encode()))
            with mock.patch.object(pin.sys, "stdin", stdin), mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                self.assertEqual(pin.main(["check"]), 0)
            self.assertEqual(out.getvalue(), f"{said}\n")
        pin.FAILS.write_text("5 32000000000 0\n")
        with (
            mock.patch.object(pin.sys, "stdin", mock.Mock(buffer=io.BytesIO(b"1234\n"))),
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            pin.main(["check"])
        self.assertEqual(out.getvalue(), "locked\n")
        paths.CONF.write_text(f"{LINE}{OTHER}\n")
        self.assertEqual(pin.main(["migrate"]), 0)
        self.assertEqual(pin.OWN.read_text(), OTHER)
        with mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(pin.main(["else"]), 2)


class Moved(Kept):
    def test_from_both_settings_files_and_the_rest_stays_as_it_was(self) -> None:
        paths.CONF.write_text(f"TITLE=a\n{LINE} {PLAIN} \r\nSSH=on\n")
        paths.SITE.write_text(f"{LINE}{OTHER}\n")
        paths.CONF.chmod(0o640)
        pin.migrate()
        self.assertEqual((pin.OWN.read_text(), pin.SITE.read_text()), (PLAIN, OTHER))
        self.assertEqual((pin.OWN.stat().st_mode & 0o777, pin.SITE.stat().st_mode & 0o777), (0o600, 0o600))
        self.assertEqual((paths.CONF.read_text(), paths.SITE.read_text()), ("TITLE=a\nSSH=on\n", ""))
        self.assertEqual(paths.CONF.stat().st_mode & 0o777, 0o640)

    def test_only_by_root_and_not_while_an_older_version_is_installed(self) -> None:
        paths.CONF.write_text(f"{LINE}{PLAIN}\n")
        with mock.patch.object(os, "getuid", lambda: 1000):
            pin.migrate()
        self.assertFalse(pin.OWN.exists())
        pin.HANDBACK.touch()
        with mock.patch.object(pin.device, "updating", lambda: 40):
            pin.migrate()
        self.assertFalse(pin.OWN.exists())
        pin.migrate()  # that install is over
        self.assertTrue(pin.OWN.exists())

    def test_handed_back_to_an_older_version(self) -> None:
        paths.CONF.write_text("TITLE=a\n")
        pin.OWN.write_text(PLAIN)
        pin.SITE.write_text(OTHER)
        pin.hand_back()
        self.assertEqual(paths.CONF.read_text(), f"TITLE=a\n{LINE}{PLAIN}\n")
        self.assertEqual(paths.SITE.read_text(), f"{LINE}{OTHER}\n")
        self.assertEqual(paths.SITE.stat().st_mode & 0o777, 0o644)
        self.assertFalse(pin.OWN.exists() or pin.SITE.exists())
        self.assertTrue(pin.HANDBACK.exists())


class NotReadable(Kept):
    def test_a_hash_that_cannot_be_read_is_not_no_pin(self) -> None:
        pin.OWN.mkdir()  # there, and reading it fails
        with mock.patch.object(pin, "LOCK_WAIT", 0), mock.patch.object(pin.events, "event"):
            self.assertEqual(pin.check("", "test"), pin.Verdict.LOCKED)


if __name__ == "__main__":
    unittest.main()
