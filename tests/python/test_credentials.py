"""Signing in with a PIN or a badge: who is enrolled, whose a secret is, how many wrong ones. The TPM is a stand-in that
seals and opens with the authorization as a TPM does; the key it makes for a certificate is one of OpenSSL."""

import contextlib
import hashlib
import hmac
import io
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fakes import Device
from otr import files, paths, shell, signin
from otr.signin import __main__ as command
from otr.signin import attempts, enrol, find, fingerprint, lockout, people, tpm, tpm_key

PASSWORD = "0123456789abcdef0123"  # of the lockout


class Tpm:
    """tpm2-tools and OpenSSL with the provider of the TPM. It counts the wrong authorizations as a TPM does, and what
    another one made, or it itself before it was cleared, does not load."""

    def __init__(self) -> None:
        self.lockout, self.cleared, self.limits = "", False, ""
        self.endorsement = False
        self.seed = "first"
        self.wrong = 0
        self.ran: list[tuple[str, ...]] = []

    def output(self, *said: str | Path, **more: object) -> str:
        if said[0] == "tpm2_getcap":
            sets = {"owner": False, "endorsement": self.endorsement, "lockout": bool(self.lockout)}
            numbers = {"LOCKOUT_COUNTER": self.wrong, "MAX_AUTH_FAIL": 32, "LOCKOUT_INTERVAL": 3600}
            return "".join(f"  {name}AuthSet:  {int(is_set)}\n" for name, is_set in sets.items()) + "".join(
                f"TPM2_PT_{name}: 0x{number:X}\n" for name, number in numbers.items()
            )
        return shell_output(*said)

    def run(self, *words: str | Path, typed: str = "") -> None:
        said = tuple(map(str, words))
        self.ran.append(said)
        if said[0].startswith("tpm2_"):
            tool, *rest = said
            getattr(self, tool.removeprefix("tpm2_"))(rest)
        elif said[0] == "openssl":
            ours = [word for word in said if word not in ("-provider", "tpm2", "default")]
            subprocess.run(ours, check=True, capture_output=True)
        else:
            self.typed = typed
            subprocess.run(["openssl", "genrsa", "-out", said[-1]], check=True, capture_output=True)

    @staticmethod
    def after(words: list[str], option: str) -> str:
        return words[words.index(option) + 1]

    @staticmethod
    def secret(word: str) -> bytes:
        return Path(word.removeprefix("file:")).read_bytes()

    def createprimary(self, words: list[str]) -> None:
        Path(self.after(words, "-c")).touch()

    def create(self, words: list[str]) -> None:
        private = Path(self.after(words, "-r"))
        parts = [self.seed.encode()]
        if "-i" in words:
            parts += [self.secret(self.after(words, "-p")), self.secret(self.after(words, "-i"))]
        private.write_bytes(b"\n".join(parts))
        Path(self.after(words, "-u")).write_text("public")

    def load(self, words: list[str]) -> None:
        kept = Path(self.after(words, "-r")).read_bytes()
        if kept.partition(b"\n")[0] != self.seed.encode():
            raise tpm.Failed("ERROR: Esys_Load(0x1DF)\nintegrity check failed")
        Path(self.after(words, "-c")).write_bytes(kept)

    def unseal(self, words: list[str]) -> None:
        if self.wrong >= 32:
            raise tpm.Failed("ERROR: 0x921 the TPM is in DA lockout mode")
        _, asked, data = Path(self.after(words, "-c")).read_bytes().split(b"\n", 2)
        if asked != self.secret(self.after(words, "-p")):
            self.wrong += 1
            raise tpm.Failed("ERROR: Esys_Unseal(0x98E)\nauthorization failure, DA counter incremented")
        Path(self.after(words, "-o")).write_bytes(data)

    def hmac(self, words: list[str]) -> None:
        tag = hmac.new(self.seed.encode(), Path(words[-1]).read_bytes(), "sha256").digest()
        Path(self.after(words, "-o")).write_bytes(tag)

    def dictionarylockout(self, words: list[str]) -> None:
        if "-s" in words:
            self.limits = " ".join(words[words.index("-n") :])
        elif self.secret(self.after(words, "-p")).decode() != self.lockout:
            raise tpm.Failed("ERROR: 0x98e")
        else:
            self.cleared, self.wrong = True, 0

    def changeauth(self, words: list[str]) -> None:
        self.lockout = self.secret(words[-1]).decode()


shell_output = shell.output


class Room(Device):
    def setUp(self) -> None:
        super().setUp()
        self.tpm = Tpm()
        folder = self.folder / "etc/signin"
        for module, name, where in (
            (signin, "FOLDER", folder),
            (enrol, "FOLDER", folder),
            (lockout, "FOLDER", folder),
            (lockout, "OURS", folder / "lockout"),
            (fingerprint, "KEY", folder / "fp"),
            (people, "PEOPLE", folder / "p"),
            (attempts, "FILE", self.folder / "signin-fails"),
            (command, "LOCK", self.folder / "lock"),
            (tpm, "DEVICE", Path("/dev/null")),
            (paths, "RUN", self.run_folder),
        ):
            self.patch(module, name, where)
        self.access: list[str] = []  # what the kiosk account was given on the TPM, in turn
        real_run = shell.run

        def run(*command: str | Path, stdin: str | None = None, **more: object) -> object:
            if command[0] != "systemd-tmpfiles":
                return real_run(*command, stdin=stdin, **more)
            self.access.append(str(stdin).split()[-1])
            return subprocess.CompletedProcess(command, 0, "", "")

        self.patch(shell, "run", run)
        self.signin, self.fails = folder, self.folder / "signin-fails"
        self.patch(shell, "output", self.tpm.output)
        self.patch(tpm, "run", self.tpm.run)
        self.patch(tpm.shutil, "which", lambda name: f"/usr/bin/{name}")
        version = self.folder / "sys/class/tpm/tpm0/tpm_version_major"
        version.parent.mkdir(parents=True)
        version.write_text("2\n")
        self.version = version
        self.station()
        self.addCleanup(os.umask, os.umask(0o022))

    def station(self) -> None:
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="station", DEFAULT_USER="SCALE-1")

    def ask(self, *arguments: str, typed: str | bytes = "") -> tuple[int, str]:
        """The exit code, and what the output says; what goes to the other is in self.why."""
        given = typed if isinstance(typed, bytes) else typed.encode()
        out = io.TextIOWrapper(io.BytesIO(), write_through=True)
        with (
            mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(given))),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()) as why,
        ):
            code = command.main(list(arguments))
        self.why = why.getvalue()
        return code, out.buffer.getvalue().decode()  # type: ignore[attr-defined]

    # the made-up password of the test
    # nosemgrep: python.lang.security.audit.hardcoded-password-default-argument.hardcoded-password-default-argument
    def enrol(self, ident: str, secret: str, user: str = "SCALE-1", password: str = "Password.Scale1") -> int:
        return self.ask("enroll", ident, "password", user, typed=f"{secret}\n{password}\n")[0]

    def find(self, secret: str, *user: str) -> tuple[int, str]:
        return self.ask("find", *user, typed=f"{secret}\n")

    def status(self) -> list[str]:
        return self.ask("status")[1].splitlines()

    def wrong(self, times: int) -> None:
        self.fails.write_text(f"{times} {times} 0 {int(time.time())}\n")

    def counted(self) -> str:
        return next(line for line in self.status() if line.startswith("fails=")).removeprefix("fails=")

    @staticmethod
    def mode(path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)


class Enrolled(Room):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual((self.enrol("mario", "482691735204"), self.enrol("anna", "773195")), (0, 0))

    def test_each_secret_opens_the_password_of_its_person(self) -> None:
        self.assertEqual(self.find("773195", "SCALE-1"), (0, "password anna SCALE-1\nPassword.Scale1\n"))
        self.assertIn("anna for SCALE-1", self.events())  # who got in
        self.assertRegex(self.status()[-1], r"\Aperson=mario password SCALE-1 \d{4}-\d\d-\d\dT\d\d:\d\d\Z")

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

    def test_a_tpm_that_does_not_say_how_many_tries_nothing(self) -> None:
        self.enrol("mario", "482691")
        with mock.patch.object(tpm, "_properties", return_value=""):
            self.assertEqual(self.find("482691"), (6, ""))
            self.assertIn("blocked=no", self.status())


class PowerCut(BaseException):
    """The device goes off: nothing after it runs."""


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
    def disk(self, synced: list[str]):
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


class Certificate(Room):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 0)  # the manager does it first

    def test_the_kiosk_reaches_the_tpm_only_while_somebody_has_a_key_there(self) -> None:
        self.assertEqual(self.enrol("anna", "773195"), 0)
        self.assertNotIn("u:kiosk:rw", self.access)  # a password in the TPM is opened by root
        code, _request = self.ask("enroll", "mario", "cert", "mario", typed="482691\n")[:2]
        self.assertEqual((code, "u:kiosk:rw" in self.access), (0, False))  # still waiting for its certificate
        issued = self.certificate(self.signin / "p/mario.new/key.tss")
        self.assertEqual(self.ask("install", "mario", typed=issued)[0], 0)
        self.assertEqual(self.access[-1], "u:kiosk:rw")
        self.assertEqual(self.ask("forget", "anna")[0], 0)
        self.assertEqual(self.access[-1], "u:kiosk:rw")
        self.assertEqual(self.ask("forget", "mario")[0], 0)
        self.assertEqual(self.access[-1], "u:kiosk:---")

    def test_no_certificate_of_anybody_left_and_the_kiosk_leaves_the_tpm(self) -> None:
        def with_key() -> None:
            self.ask("enroll", "mario", "cert", "mario", typed="482691\n")
            issued = self.certificate(self.signin / "p/mario.new/key.tss")
            self.assertEqual(self.ask("install", "mario", typed=issued)[0], 0)
            self.assertEqual(self.access[-1], "u:kiosk:rw")

        with_key()
        self.assertEqual(self.enrol("mario", "773195", user="mario"), 0)  # a password in its place
        self.assertEqual(self.access[-1], "u:kiosk:---")
        with_key()
        self.assertEqual(self.ask("forget", "all")[0], 0)
        self.assertEqual(self.access[-1], "u:kiosk:---")

    def certificate(self, key: Path) -> bytes:
        words = ("openssl", "req", "-x509", "-new", "-key", key, "-subj", "/CN=anybody", "-days", "2")
        return subprocess.run(words, check=True, capture_output=True).stdout

    def test_from_the_request_to_the_certificate(self) -> None:
        code, request = self.ask("enroll", "p1", "cert", "SCALE-1", typed="482691\n")
        self.assertEqual((code, request.splitlines()[0]), (0, "-----BEGIN CERTIFICATE REQUEST-----"))
        waiting = self.signin / "p/p1.new"
        self.assertRegex(self.tpm.typed, r"\A[0-9a-f]{32}\Z")
        self.assertNotEqual(self.tpm.typed, signin.authorization("482691"))  # Windows gets it
        self.assertFalse([words for words in self.tpm.ran if self.tpm.typed in " ".join(words)])
        self.assertEqual(self.mode(waiting / "opens.priv"), 0o600)
        self.assertEqual((self.mode(waiting / "key.tss"), (waiting / "key.tss").group()), (0o640, "kiosk"))
        self.assertFalse([line for line in self.status() if line.startswith("person=")])

        other = self.folder / "other.key"
        subprocess.run(["openssl", "genrsa", "-out", other], check=True, capture_output=True)
        for wrong in (self.certificate(other), b"not a certificate", b""):
            self.assertEqual(self.ask("install", "p1", typed=wrong)[0], 2)
        self.assertEqual(self.ask("install", "p1", typed=self.certificate(waiting / "key.tss"))[0], 0)
        self.assertEqual(self.mode(self.signin / "p/p1/cert.pem"), 0o644)
        self.assertRegex(self.events(), r"certificate of p1 installed \(valid until .+ GMT\)")
        self.assertRegex(self.status()[-1], r"\Aperson=p1 cert SCALE-1 ")
        self.assertEqual(self.find("482691"), (0, f"cert p1 SCALE-1\n{self.tpm.typed}\n"))
        self.assertEqual((self.find("482692")[0], self.tpm.wrong), (3, 0))

    def test_a_password_in_place_of_a_certificate_still_waited_for(self) -> None:
        self.ask("enroll", "p1", "cert", "SCALE-1", typed="482691\n")
        self.assertEqual(self.enrol("p1", "773195"), 0)
        self.assertEqual(self.find("773195"), (0, "password p1 SCALE-1\nPassword.Scale1\n"))
        self.assertFalse((self.signin / "p/p1/key.tss").exists())

    def test_without_a_request(self) -> None:
        self.assertEqual((self.ask("install", "p1")[0], self.ask("install", "../x")[0]), (5, 2))


class Program(unittest.TestCase):
    """tpm.run and the program that makes the key, as they are."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(command.tempfile.TemporaryDirectory()))

    def test_the_tools_find_the_tpm_and_openssl_its_provider(self) -> None:
        tpm.run("sh", "-c", f"cat >{self.folder}/typed; env >{self.folder}/env", typed="on the input")
        self.assertEqual((self.folder / "typed").read_text(), "on the input")
        provider = f"OPENSSL_CONF={paths.HOME}/lib/openssl-tpm2.cnf"
        path = f"PATH={os.environ['PATH']}"  # the rest of the environment stays
        for line in ("TPM2TOOLS_TCTI=device:/dev/tpmrm0", "TPM2OPENSSL_TCTI=device:/dev/tpmrm0", provider, path):
            self.assertIn(line, (self.folder / "env").read_text().splitlines())
        with mock.patch.object(tpm, "LONGEST", 1), self.assertRaisesRegex(tpm.Failed, "did not answer in 1 seconds"):
            tpm.run("sleep", "10")
        with self.assertRaises(tpm.Failed) as why:
            tpm.run("sh", "-c", "echo 'one\n two' >&2; exit 3")
        self.assertEqual((str(why.exception), why.exception.args[0]), ("one two", "one\n two\n"))

    def test_ended_before_its_time_it_leaves_no_secret_behind(self) -> None:
        there = set(paths.RUN.glob("signin.*"))
        program = subprocess.Popen([paths.HOME / "run", "signin", "lockout"], stdin=subprocess.PIPE)
        self.addCleanup(program.communicate)
        end = time.monotonic() + 10
        while not (work := set(paths.RUN.glob("signin.*")) - there) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertTrue(work)
        program.terminate()
        self.assertNotEqual(program.wait(10), 0)
        self.assertFalse(any(folder.exists() for folder in work))

    def key(self, file: str, authorization: str = "7" * 32) -> str:
        with self.assertRaises(tpm.Failed) as why:
            tpm.run(paths.HOME / "run", "signin.tpm_key", self.folder / file, typed=f"{authorization}\n")
        self.assertFalse((self.folder / file).exists())
        return str(why.exception)

    def test_a_key_that_cannot_be_made_leaves_no_file_and_says_why(self) -> None:
        for wrong in ("1234", "A" * 32, ""):
            self.assertIn("32 hexadecimal", self.key("k", wrong))
        self.assertIn("cannot write", self.key("no/k"))
        self.assertRegex(self.key("k"), "provider tpm2 is missing|did not make the key: .")

    def library(self, fails: str = "") -> mock.Mock:
        """OpenSSL with a TPM, stood in for; FAILS: the function that does not work."""
        library = mock.Mock()
        for name in tpm_key.FUNCTIONS:
            getattr(library, name).return_value = 0 if name == fails else 1
        return library

    def test_the_key_is_asked_of_the_tpm_with_its_authorization(self) -> None:
        """Without user-auth anybody with the device would sign in with it."""
        library, key = self.library(), self.folder / "k"
        with mock.patch.object(tpm_key, "openssl", lambda: library):
            tpm_key.make(key, b"7" * 32)
        asked = dict(call.args[1:] for call in library.EVP_PKEY_CTX_ctrl_str.call_args_list)
        self.assertEqual((asked[b"user-auth"], asked[b"parent"], asked[b"bits"]), (b"7" * 32, b"0x4000000B", b"2048"))
        self.assertEqual(stat.S_IMODE(key.stat().st_mode) & 0o077, 0)

    def test_a_step_of_openssl_that_fails_leaves_no_key(self) -> None:
        for step in (
            "EVP_PKEY_CTX_new_from_name",
            "EVP_PKEY_keygen_init",
            "EVP_PKEY_CTX_ctrl_str",
            "EVP_PKEY_generate",
            "BIO_new_file",
            "PEM_write_bio_PrivateKey",
        ):
            key = self.folder / step
            with self.subTest(step), mock.patch.object(tpm_key, "openssl", lambda step=step: self.library(step)):
                with self.assertRaisesRegex(tpm_key.Failed, "did not make the key"):
                    tpm_key.make(key, b"7" * 32)
                self.assertFalse(key.exists())

    def test_what_openssl_has_is_called_as_it_is(self) -> None:
        """The key itself needs a TPM: here every function is found, and the errors of OpenSSL are read."""
        library = tpm_key.ctypes.CDLL("libcrypto.so.3")
        for name in tpm_key.FUNCTIONS:
            self.assertTrue(getattr(library, name))


if __name__ == "__main__":
    unittest.main()
