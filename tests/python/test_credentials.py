"""Signing in with a PIN or a badge: who is enrolled, whose a secret is, how many wrong ones. The TPM is a stand-in that
seals and opens with the authorization as a TPM does; the key it makes for a certificate is one of OpenSSL."""

import hashlib
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from credentials_room import Room
from otr.signin import enrol, people, tpm


class Enrolled(Room):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual((self.enrol("mario", "482691735204"), self.enrol("anna", "773195")), (0, 0))

    def test_each_secret_opens_the_password_of_its_person(self) -> None:
        self.assertEqual(self.find("773195", "SCALE-1"), (0, "password anna SCALE-1\nPassword.Scale1\n"))
        self.assertIn("anna for SCALE-1", self.events())  # who got in
        self.assertRegex(self.status()[-1], r"\Aperson=mario password SCALE-1 \d{4}-\d\d-\d\dT\d\d:\d\d\Z")

    def test_a_pin_alone_at_a_station_has_four_digits_at_least(self) -> None:
        self.assertEqual(self.enrol("dino", "4826"), 0)
        self.assertEqual(self.find("4826")[1], "password dino SCALE-1\nPassword.Scale1\n")

    def test_a_password_comes_out_as_it_went_in(self) -> None:
        self.assertEqual(self.enrol("bea", "889900", password="  pàss wörd\\ "), 0)
        self.assertEqual(self.find("889900")[1], "password bea SCALE-1\n  pàss wörd\\ \n")

    def test_the_manager_reads_who_was_enrolled_and_removed(self) -> None:
        self.assertIn("anna enrolled for SCALE-1 (password sealed in the TPM)", self.events())
        self.assertEqual(self.ask("forget", "all")[0], 0)
        self.assertIn("every person and the fingerprint key removed from this device", self.events())

    def test_the_same_secret_is_of_one_person_only(self) -> None:
        self.assertEqual(self.enrol("luca", "482691735204"), 8)
        self.assertFalse((self.signin / "p/luca").exists())
        self.assertEqual(self.enrol("anna", "773195"), 0)  # enrolled again: theirs is not somebody else's
        (self.signin / "p/anna").rename(self.signin / "p/zeta.new")  # one waiting for the certificate counts too
        self.assertEqual(self.enrol("luca", "773195"), 8)

    def test_what_root_keeps_and_what_the_kiosk_reads(self) -> None:
        for name in (
            "fp.priv",
            "fp.pub",
            "p/mario/tag",
            "p/mario/user",
            "p/mario/opens.priv",
            "p/mario/opens.pub",
        ):
            with self.subTest(name):
                self.assertEqual(self.mode(self.signin / name), 0o600)
        for name in ("", "p", "p/mario"):
            with self.subTest(name):
                self.assertEqual(self.mode(self.signin / name), 0o755)

    def test_what_the_tpm_programs_write_is_of_root(self) -> None:
        create, masks = self.tpm.create, []

        def created(words: list[str]) -> None:
            masks.append(os.umask(0o077))
            create(words)

        with mock.patch.object(self.tpm, "create", created):
            self.assertEqual(self.enrol("bea", "889900"), 0)
        self.assertEqual(set(masks), {0o077})

    def test_the_secret_is_nowhere(self) -> None:
        secret = "482691735204"
        kept = b"".join(file.read_bytes() for file in self.folder.rglob("*") if file.is_file())
        self.assertNotIn(secret.encode(), kept)
        self.assertNotIn(hashlib.sha256(secret.encode()).hexdigest().encode(), kept)
        self.assertFalse([words for words in self.tpm.ran if secret in " ".join(words)])
        self.assertEqual(list(self.run_folder.iterdir()), [])  # the work folder is gone

    def test_a_station_is_for_its_own_user_whatever_is_asked(self) -> None:
        self.assertEqual(self.find("773195", "SOMEONE-ELSE")[1].splitlines()[0], "password anna SCALE-1")
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="station")
        self.assertEqual(self.find("773195", "SCALE-1")[0], 7)

    def test_a_badge_for_a_desktop_of_their_own(self) -> None:
        """The badge says who; a user typed has to be theirs."""
        self.settings(SIGNIN="badge", SIGNIN_DESKTOP="personal")
        self.enrol("rossi", "04a1b2c3", "ROSSI", "Pw")
        self.assertEqual(self.find("04a1b2c3", "rossi"), (0, "password rossi ROSSI\nPw\n"))
        self.assertEqual(self.find("04a1b2c3"), (0, "password rossi ROSSI\nPw\n"))
        self.assertEqual(self.find("04a1b2c3", "BIANCHI")[0], 3)

    def test_a_tpm_cleared_or_another_one(self) -> None:
        """Nothing is found, nothing counted; the manager is told, and enrols everybody again."""
        self.tpm.seed = "second"
        self.assertEqual(self.find("773195"), (6, ""))
        self.assertIn("fp=lost", self.status())
        self.assertEqual(self.counted(), "0")
        self.assertIn("the TPM was cleared, or is another one", self.events())
        self.assertEqual(self.enrol("eva", "999001"), 6)
        self.assertIn("forget all, then enrol everybody again", self.why)
        self.assertEqual(self.ask("forget", "all")[0], 0)
        self.assertIn("fp=none", self.status())
        self.assertEqual((self.enrol("eva", "999001"), self.find("999001")[0]), (0, 0))
        self.assertIn("fp=ok", self.status())

    def test_the_tpm_does_not_answer(self) -> None:
        with mock.patch.object(self.tpm, "createprimary", side_effect=tpm.Failed("busy\nnow")):
            self.assertEqual(self.find("773195")[0], 6)
            self.assertIn("fp=unknown", self.status())
        with mock.patch.object(self.tpm, "unseal", side_effect=tpm.Failed("busy")):
            self.assertEqual(self.find("773195"), (6, ""))
        self.assertIn("the TPM did not answer (busy now)", self.events())
        self.assertEqual(self.counted(), "0")

    def test_a_device_whose_tpm_is_gone_says_so_and_not_lost(self) -> None:
        self.version.write_text("1\n")
        with mock.patch.object(self.tpm, "createprimary", side_effect=AssertionError("no TPM to ask")):
            self.assertIn("fp=unknown", self.status())

    def test_what_a_power_cut_left_of_an_enrolment(self) -> None:
        """Half a person is nobody, and the folder set aside does not stop the next enrolment."""
        people_folder = self.signin / "p"
        (people_folder / "mario.old").mkdir()
        (people_folder / "mario.old/user").write_text("SCALE-1\n")
        self.assertEqual(self.enrol("mario", "550055"), 0)
        self.assertEqual(sorted(p.name for p in people_folder.iterdir()), ["anna", "mario"])
        (people_folder / "mario/opens.priv").write_bytes(b"")
        (people_folder / "anna/user").write_text("")
        self.assertEqual([line for line in self.status() if line.startswith("person=")], [])

    def test_one_person_goes(self) -> None:
        """A name that is a path takes nothing away."""
        beside, inside = self.folder / "etc/canary", self.signin / "canary"
        beside.mkdir()
        inside.mkdir()
        self.assertEqual(self.ask("forget", "anna")[0], 0)
        for name in ("../../canary", "../canary", str(beside), ""):
            with self.subTest(name):
                self.assertEqual(self.ask("forget", name)[0], 2)
        self.assertEqual(self.ask("forget", "nobody")[0], 0)
        self.assertEqual(sorted(p.name for p in (self.signin / "p").iterdir()), ["mario"])
        self.assertTrue(beside.is_dir() and inside.is_dir())

    def test_what_cannot_be_removed_is_not_said_as_removed(self) -> None:
        def refused(path: Path, ignore_errors: bool = False, **more: object) -> None:
            if not ignore_errors:
                raise OSError("read-only file system")

        with mock.patch.object(enrol.shutil, "rmtree", refused):
            self.assertEqual(self.ask("forget", "all")[0], 6)
        self.assertIn("read-only file system", self.why)
        self.assertNotIn("removed from this device", self.events())

    def test_an_error_while_the_old_enrolment_goes_leaves_the_new_one(self) -> None:
        real = shutil.rmtree

        def breaks(path: Path, ignore_errors: bool = False, **more: object) -> None:
            if (path / "user").exists() and path.suffix != ".new":  # the enrolment before: half of it goes
                (path / "user").unlink()
                if not ignore_errors:
                    raise OSError("input/output error")
                return
            real(path, ignore_errors=ignore_errors)

        with mock.patch.object(people.shutil, "rmtree", breaks):
            self.assertEqual(self.enrol("mario", "550055"), 0)
        self.assertEqual(self.find("550055")[1].split()[:2], ["password", "mario"])
        self.assertEqual(len([line for line in self.status() if line.startswith("person=mario")]), 1)

    def test_only_root_asks(self) -> None:
        with mock.patch.object(os, "geteuid", return_value=1000):
            self.assertEqual(self.find("773195"), (2, ""))
        self.assertEqual(self.ask("find", "rossi", "extra", typed="773195\n")[0], 2)
        self.assertEqual(self.find("773195", "a b")[0], 2)


if __name__ == "__main__":
    unittest.main()
