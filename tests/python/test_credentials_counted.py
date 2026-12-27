"""Signing in with a PIN or a badge: who is enrolled, whose a secret is, how many wrong ones. The TPM is a stand-in that
seals and opens with the authorization as a TPM does; the key it makes for a certificate is one of OpenSSL."""

import contextlib
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from credentials_room import Room
from otr import files
from otr.signin import __main__ as command
from otr.signin import find, lockout, tpm


class Counted(Room):
    def setUp(self) -> None:
        super().setUp()
        self.enrol("mario", "482691")

    def test_a_wait_from_the_fifth_on_for_the_right_one_too(self) -> None:
        for _ in range(4):
            self.assertEqual(self.find("000000"), (3, "0\n"))
        self.assertEqual(self.find("000000"), (3, "60\n"))
        code, seconds = self.find("482691")
        self.assertEqual(code, 4)
        self.assertTrue(50 < int(seconds) <= 60)
        self.assertEqual(self.counted(), "5")

    def test_the_wait_doubles_to_a_day_at_most(self) -> None:
        waits = []
        for times in range(5, 19):
            self.wrong(times)
            waits.append(int(self.find("000000")[1]))
        self.assertEqual(waits[:4], [120, 240, 480, 960])
        self.assertEqual(waits[-1], 86400)

    def test_at_twenty_nothing_opens_until_the_manager_says(self) -> None:
        self.wrong(19)
        self.assertEqual((self.find("000000"), self.find("482691")), ((5, ""), (5, "")))
        self.assertIn("blocked=yes", self.status())
        self.assertIn("wait=0", self.status())  # no wait ends it
        self.assertIn("20 wrong in all, this device takes no more", self.events())
        self.assertEqual(self.ask("unlock", typed="\n")[0], 0)
        self.assertEqual(self.find("482691")[0], 0)
        self.assertFalse(self.fails.exists())

    def test_what_is_no_secret_counts_as_a_wrong_one(self) -> None:
        self.assertEqual((self.find("")[0], self.find("12")[0], self.find("ABCD EF")[0]), (3, 3, 3))
        self.assertEqual((self.counted(), self.mode(self.fails)), ("3", 0o600))

    def test_what_cannot_be_counted_is_not_tried(self) -> None:
        """On a full disk every wrong one would be free."""
        with mock.patch.object(files, "write", side_effect=OSError(28, "No space left on device")):
            self.assertEqual((self.find("000000"), self.find("482691")), ((6, ""), (6, "")))
        self.assertIn("cannot be counted ([Errno 28] No space left on device)", self.events())
        self.assertEqual(self.find("482691")[0], 0)

    def test_ones_own_pin_does_not_pay_for_guesses_without_end(self) -> None:
        """A PIN alone at a station: who knows one tries four others, gets in with it, and starts again."""
        for _ in range(4):
            self.assertEqual([self.find("000000")[0] for _ in range(4)], [3] * 4)
            self.assertEqual(self.find("482691")[0], 0)
        self.assertEqual(self.counted(), "16")
        self.assertEqual([self.find("000000")[0] for _ in range(4)], [3, 3, 3, 5])
        self.assertEqual(self.find("482691"), (5, ""))

    def test_who_gets_in_ends_the_row_but_not_the_count(self) -> None:
        for _ in range(2):
            self.assertEqual([self.find("000000") for _ in range(4)], [(3, "0\n")] * 4)
            self.assertEqual(self.find("482691")[0], 0)
        self.assertEqual(self.counted(), "8")
        self.assertIn("wait=0", self.status())

    def test_an_hour_is_3600_seconds_and_a_new_count_starts_at_nothing(self) -> None:
        with mock.patch.object(time, "time", return_value=1_000_000):
            self.assertEqual(self.counted(), "0")
            self.find("000000")
        self.assertIn("(1 wrong in a row, 1 in all)", self.events())
        for seconds, counted in ((3599, "1"), (3600, "0")):
            with mock.patch.object(time, "time", return_value=1_000_000 + seconds):
                self.assertEqual(self.counted(), counted)

    def test_one_wrong_one_is_forgiven_every_hour(self) -> None:
        start = time.time()
        for _ in range(3):
            self.find("000000")
        for hours, counted in ((0.9, "3"), (1.1, "2"), (2.1, "1"), (9, "0")):
            with self.subTest(hours), mock.patch.object(time, "time", return_value=start + hours * 3600):
                self.assertEqual(self.counted(), counted)

    def test_a_blocked_device_is_not_forgiven(self) -> None:
        self.wrong(19)
        self.find("000000")
        with mock.patch.object(time, "time", return_value=time.time() + 100 * 3600):
            self.assertEqual((self.find("482691"), self.counted()), ((5, ""), "20"))

    def test_a_clock_put_back_never_makes_a_wait_longer_than_its_own(self) -> None:
        """A wrong one counted with the clock years ahead: the wait is the one of the fifth, from now."""
        self.fails.write_text("5 5 32000000000 32000000000\n-\n")
        code, seconds = self.find("482691")
        self.assertEqual(code, 4)
        self.assertLessEqual(int(seconds), 60)
        with mock.patch.object(time, "time", return_value=time.time() + 61):
            self.assertEqual(self.find("482691")[0], 0)

    def test_the_manager_unblocks_both_counts(self) -> None:
        self.wrong(20)
        self.assertEqual(self.ask("unlock", typed="\n")[0], 0)
        self.assertEqual((self.counted(), self.status().count("blocked=no")), ("0", 1))

    def test_two_at_the_same_moment_are_two(self) -> None:
        """The TPM takes its time between the count read and the count written."""
        slow = self.tpm.hmac

        def hmac_slow(words: list[str]) -> None:
            time.sleep(0.1)
            slow(words)

        def one() -> None:
            with (
                files.locked(command.LOCK, 5),
                command.tempfile.TemporaryDirectory() as work,
                contextlib.suppress(find.Refused),
            ):
                find.find("", "000000", Path(work))

        with mock.patch.object(self.tpm, "hmac", hmac_slow):
            tries = [threading.Thread(target=one) for _ in range(4)]
            for each in tries:
                each.start()
            for each in tries:
                each.join()
        self.assertEqual(self.counted(), "4")

    def test_nothing_is_done_while_another_secret_is_looked_at(self) -> None:
        """The manager that unblocks the device waits too: the count of a wrong one written after would undo it."""
        self.wrong(3)
        self.patch(command, "LOCK_WAIT", 0)
        with files.locked(command.LOCK, 0):
            self.assertEqual((self.find("0000")[0], self.ask("unlock", typed="\n")[0]), (6, 6))
        self.assertEqual(self.counted(), "3")


class CountedByTheTpm(Room):
    """The PIN of somebody known is tried on what the TPM keeps for them, and there only: started from a stick by who
    took it away, the device says no more than the TPM does."""

    def test_the_wrong_pin_of_a_badge(self) -> None:
        self.settings(SIGNIN="badge-pin", SIGNIN_DESKTOP="personal")
        self.enrol("bea", "04a1b2c3+2468", "BEA", "Pw")
        self.assertEqual((self.find("04a1b2c3+2469")[0], self.find("ffffffff+2468")[0]), (3, 3))
        self.assertEqual((self.tpm.wrong, self.counted()), (1, "2"))
        self.assertIn("wrong secret for BEA (1 wrong in a row", self.events())
        self.assertEqual(self.find("04a1b2c3+2468"), (0, "password bea BEA\nPw\n"))
        self.assertEqual(self.enrol("luca", "04a1b2c3+9753", "LUCA"), 8)  # the badge says whose it is

    def test_the_wrong_pin_of_a_user(self) -> None:
        """Two may have the same one, and nothing on the device is made of it."""
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        self.assertEqual((self.enrol("rossi", "5555", "ROSSI", "Pw"), self.enrol("verdi", "5555", "VERDI")), (0, 0))
        self.assertEqual((self.signin / "p/rossi/tag").read_text(), "\n")
        self.assertEqual(self.find("5555", "rossi"), (0, "password rossi ROSSI\nPw\n"))
        self.assertEqual((self.find("5556", "Rossi")[0], self.find("5555")[0]), (3, 3))
        self.assertEqual(self.tpm.wrong, 1)

    def test_two_people_of_one_windows_user_each_with_their_own_pin(self) -> None:
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        for ident, pin in (("first", "1111"), ("second", "2222")):
            self.assertEqual(self.enrol(ident, pin, "SHARED", f"Pw.{ident}"), 0)
        self.assertEqual(self.find("2222", "shared"), (0, "password second SHARED\nPw.second\n"))
        self.assertEqual(self.find("1111", "SHARED"), (0, "password first SHARED\nPw.first\n"))
        self.assertEqual((self.find("3333", "shared")[0], self.counted()), (3, "1"))  # tried on both, counted once

    def test_the_last_tries_are_for_the_secrets_of_the_device(self) -> None:
        """A TPM that reached its limit does not open the password of the folder either."""
        self.enrol("mario", "482691")
        self.tpm.wrong = lockout.MOST - lockout.KEPT
        self.assertEqual(self.find("482691"), (4, "3600\n"))
        self.assertIn("blocked=yes", self.status())
        self.assertIn("the TPM counted too many wrong ones", self.events())
        self.tpm.wrong -= 1
        self.assertEqual(self.find("482691")[0], 0)

    def test_a_tpm_as_it_comes_with_three_tries_still_takes_the_pin(self) -> None:
        """No password of the lockout: the limit is the one of the maker, three on many."""
        self.enrol("mario", "482691")
        self.tpm.most = 3
        self.assertEqual(self.find("482691")[0], 0)
        self.tpm.wrong = 1
        self.assertEqual(self.find("482691")[0], 0)
        self.tpm.wrong = 2
        self.assertEqual(self.find("482691")[0], 4)

    def test_a_tpm_that_does_not_say_how_many_tries_nothing(self) -> None:
        self.enrol("mario", "482691")
        with mock.patch.object(tpm, "_properties", return_value=""):
            self.assertEqual(self.find("482691"), (6, ""))
            self.assertIn("blocked=no", self.status())


if __name__ == "__main__":
    unittest.main()
