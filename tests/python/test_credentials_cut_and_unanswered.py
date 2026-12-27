"""Signing in with a PIN or a badge: who is enrolled, whose a secret is, how many wrong ones. The TPM is a stand-in that
seals and opens with the authorization as a TPM does; the key it makes for a certificate is one of OpenSSL."""

import contextlib
import os
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from credentials_room import PASSWORD, PowerCut, Room
from otr import files, shell
from otr.signin import __main__ as command
from otr.signin import enrol, tpm


class CutAndUnanswered(Room):
    def test_a_power_cut_while_the_lockout_is_set_leaves_it_ours(self) -> None:
        set_it = self.tpm.changeauth

        def cut_after(words: list[str]) -> None:
            set_it(words)
            raise PowerCut

        with mock.patch.object(self.tpm, "changeauth", cut_after), self.assertRaises(PowerCut):
            self.ask("lockout", typed=f"{PASSWORD}\n")
        self.assertIn("lockout=ours", self.status())
        self.tpm.wrong = 5
        self.assertEqual(self.ask("unlock", typed=f"{PASSWORD}\n")[0], 0)
        self.assertEqual(self.tpm.wrong, 0)

    def test_the_mark_of_the_lockout_is_on_the_disk_before_the_tpm_has_the_password(self) -> None:
        synced: list[str] = []
        before: list[str] = []
        set_it = self.tpm.changeauth

        def change(words: list[str]) -> None:
            before.extend(synced)
            set_it(words)

        with self.disk(synced), mock.patch.object(self.tpm, "changeauth", change):
            self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 0)
        self.assertIn(str(self.signin), before)

    def test_what_the_tpm_programs_wrote_is_on_the_disk_before_it_counts_as_enrolled(self) -> None:
        synced: list[str] = []
        with self.disk(synced):
            self.assertEqual(self.enrol("mario", "482691"), 0)
        self.assertIn("fingerprint key made in the TPM", self.events())
        new = self.signin / "p/mario.new"
        for name in ("opens.priv", "opens.pub"):
            self.assertIn(str(new / name), synced)
        self.assertIn(str(new), synced)
        self.assertEqual(synced[-1], str(self.signin / "p"))  # after the rename

    @contextlib.contextmanager
    def disk(self, synced: list[str]) -> Iterator[None]:
        real = os.fsync

        def fsync(fd: int) -> None:
            synced.append(os.readlink(f"/proc/self/fd/{fd}"))
            real(fd)

        with mock.patch.object(os, "fsync", fsync):
            yield

    def test_a_tpm_that_does_not_answer_is_not_taken_for_one_without_a_password(self) -> None:
        def mute(*said: str | Path, **more: object) -> str:
            return "" if said[0] == "tpm2_getcap" else self.tpm.output(*said, **more)

        self.tpm.lockout = "of somebody else"
        with mock.patch.object(shell, "output", mute):
            said = self.status()
            self.assertEqual(said[:2], ["tpm=yes", "lockout=unknown"])
            self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 6)
            self.assertEqual(self.enrol("mario", "482691"), 6)
        self.assertEqual((self.tpm.lockout, self.tpm.ran), ("of somebody else", []))

    def test_the_people_are_changed_one_command_at_a_time(self) -> None:
        self.enrol("mario", "482691")
        self.patch(command, "LOCK_WAIT", 0)
        with files.locked(command.LOCK, 0):
            self.assertEqual(self.enrol("anna", "773195"), 6)
            self.assertEqual(self.ask("forget", "mario")[0], 6)
            self.assertEqual(self.ask("forget", "all")[0], 6)
            self.assertEqual(self.ask("install", "mario", typed="x")[0], 6)
            self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 6)
        self.assertEqual([line.split()[0] for line in self.status() if line.startswith("person=")], ["person=mario"])


class Refusals(Room):
    def test_what_is_no_id_no_user_and_no_secret(self) -> None:
        for ident, kind, user in (
            ("../x", "password", "u"),
            ("p1", "other", "u"),
            ("p1", "password", "a b"),
            ("", "", ""),
        ):
            with self.subTest((ident, kind, user)):
                self.assertEqual(self.ask("enroll", ident, kind, user, typed="482691\npw\n")[0], 2)
                self.assertIn("usage: enroll ID cert|password USER", self.why)
                self.assertEqual(list(self.signin.rglob("x*")), [])
        for secret in ("4826", "04A1B2C3", "04a1 b2", "04a1b2+12ab", "04a1b2+123", "#123456", "", "1" * 65):
            with self.subTest(secret):
                self.assertEqual(self.enrol("p1", secret), 2)
                self.assertIn("the PIN of a station (6 to 12 digits), a badge alone (6 to 64", self.why)
        self.assertEqual(self.enrol("p1", "482691", password=""), 2)
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        self.assertEqual((self.enrol("p1", "482"), self.enrol("p1", "04a1b2c3")), (2, 2))
        self.assertFalse((self.signin / "p").is_dir() and list((self.signin / "p").iterdir()))

    def test_no_certificate_while_the_lockout_has_no_password(self) -> None:
        """Without it the counter of the wrong ones is cleared by anybody who is root on a stolen device."""
        code, request = self.ask("enroll", "p1", "cert", "SCALE-1", typed="482691\n")
        self.assertEqual((code, request), (7, ""))
        self.assertIn("the lockout of the TPM has no password yet", self.why)
        self.assertFalse((self.signin / "p/p1.new").exists())
        self.assertEqual(self.enrol("p2", "517392"), 0)  # a password sealed in the TPM does not wait for it

    def test_without_a_tpm_of_ours(self) -> None:
        self.tpm.endorsement = True
        self.assertEqual((self.enrol("p1", "482691"), self.status()[0]), (7, "tpm=foreign"))
        self.tpm.endorsement = False
        self.version.write_text("1\n")
        self.assertEqual((self.enrol("p1", "482691"), self.find("482691")[0], self.status()[0]), (7, 7, "tpm=no"))
        self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 7)

    def test_an_enrolment_that_fails_leaves_nothing(self) -> None:
        with mock.patch.object(self.tpm, "create", side_effect=tpm.Failed("no room\nin the TPM")):
            self.assertEqual(self.enrol("p1", "482691"), 6)
            self.assertIn("no room\nin the TPM", self.why)
        self.enrol("p1", "482691")
        with mock.patch.object(tpm, "seal", side_effect=tpm.Failed("no")):
            self.assertEqual(self.enrol("p2", "517392"), 6)
        self.assertEqual([p.name for p in (self.signin / "p").iterdir()], ["p1"])

    def test_nobody_enrolled_is_no_wrong_secret(self) -> None:
        self.assertEqual((self.find("773195")[0], self.counted()), (7, "0"))
        self.assertEqual(self.enrol("p1", "773195"), 0)
        self.assertEqual(self.ask("forget", "p1")[0], 0)
        self.assertEqual(self.find("773195")[0], 7)

    def test_a_password_the_tpm_does_not_seal_leaves_the_one_before(self) -> None:
        self.assertEqual(self.enrol("p1", "773195"), 0)
        with mock.patch.object(enrol.tpm, "seal", side_effect=tpm.Failed("ERROR: Esys_Create(0x1)")):
            self.assertEqual(self.enrol("p1", "889900"), 6)
        self.assertEqual(self.events().count("p1 enrolled"), 1)
        self.assertEqual([p.name for p in (self.signin / "p").iterdir()], ["p1"])
        self.assertEqual(self.find("773195")[0], 0)

    def test_all_goes_with_one_of_the_two_left(self) -> None:
        self.assertEqual(self.enrol("p1", "773195"), 0)
        (self.signin / "fp.priv").unlink()  # a power cut
        self.assertEqual(self.ask("forget", "all")[0], 0)
        self.assertFalse((self.signin / "p").exists())

    def test_the_commands_there_are(self) -> None:
        for arguments in ((), ("enrol",), ("enroll", "p1"), ("status", "now")):
            self.assertEqual(self.ask(*arguments)[0], 2)
            self.assertIn("usage: signin-key.sh status | enroll", self.why)


class Lockout(Room):
    def test_the_password_of_the_manager_once(self) -> None:
        self.assertEqual(self.ask("lockout", typed="short\n")[0], 2)
        self.assertIn("lockout=open", self.status())
        self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 0)
        self.assertEqual((self.tpm.lockout, self.tpm.limits), (PASSWORD, "-n 32 -t 3600 -l 86400"))
        self.assertIn("lockout=ours", self.status())
        self.assertEqual(self.ask("lockout", typed="another-password-of-it\n")[0], 0)
        self.assertEqual(self.tpm.lockout, PASSWORD)

    def test_sixteen_characters_are_enough(self) -> None:
        self.assertEqual(self.ask("lockout", typed="a" * 15 + "\n")[0], 2)
        self.assertEqual(self.ask("lockout", typed="a" * 16 + "\n")[0], 0)
        self.wrong(3)
        self.assertEqual(self.ask("unlock", typed="a" * 16 + "\n")[0], 0)
        self.assertTrue(self.tpm.cleared)

    def test_one_of_another_system_stays(self) -> None:
        self.tpm.lockout = "of somebody else"
        self.assertIn("lockout=foreign", self.status())
        self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 7)
        self.assertEqual(self.tpm.lockout, "of somebody else")

    def test_unblocked_with_it_and_without(self) -> None:
        """What is too short to be the password is not tried: a wrong one closes the lockout for a day."""
        self.ask("lockout", typed=f"{PASSWORD}\n")
        for typed, code, cleared in (("-", 0, False), ("wrongpassword123456", 6, False), (PASSWORD, 0, True)):
            with self.subTest(typed):
                self.wrong(3)
                self.assertEqual(self.ask("unlock", typed=f"{typed}\n")[0], code)
                self.assertEqual((self.fails.exists(), self.tpm.cleared), (False, cleared))


if __name__ == "__main__":
    unittest.main()
