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
    """tpm2-tools and OpenSSL with the provider of the TPM."""

    def __init__(self) -> None:
        self.lockout, self.cleared, self.limits = "", False, ""
        self.endorsement = False
        self.start = "usual"  # PCR 7
        self.ran: list[tuple[str, ...]] = []

    def output(self, *said: str | Path, **more: object) -> str:
        if said[0] == "tpm2_getcap":
            sets = {"owner": False, "endorsement": self.endorsement, "lockout": bool(self.lockout)}
            return "".join(f"  {name}AuthSet:  {int(is_set)}\n" for name, is_set in sets.items())
        if said[0] == "tpm2_pcrread":
            return "  sha256:\n    7 : 0x00AB\n" if "sha256:7" in said else ""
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

    startauthsession = flushcontext = lambda self, words: None

    def policypcr(self, words: list[str]) -> None:
        if "-L" in words:
            Path(self.after(words, "-L")).write_text(self.start)

    def create(self, words: list[str]) -> None:
        private = Path(self.after(words, "-r"))
        if "-i" in words:
            private.write_bytes(self.secret(self.after(words, "-p")) + b"\n" + self.secret(self.after(words, "-i")))
        else:
            private.write_bytes(self.secret(self.after(words, "-L")))
        Path(self.after(words, "-u")).write_text("public")

    def load(self, words: list[str]) -> None:
        shutil.copy(self.after(words, "-r"), self.after(words, "-c"))

    def unseal(self, words: list[str]) -> None:
        asked, _, data = Path(self.after(words, "-c")).read_bytes().partition(b"\n")
        if asked != self.secret(self.after(words, "-p")):
            raise tpm.Failed("ERROR: 0x98e authorization failure, DA counter incremented")
        Path(self.after(words, "-o")).write_bytes(data)

    def hmac(self, words: list[str]) -> None:
        if Path(self.after(words, "-c")).read_text() != self.start:
            raise tpm.Failed("ERROR: Esys_HMAC(0x99D)\npolicy check failed")
        tag = hmac.new(b"of the TPM", Path(words[-1]).read_bytes(), "sha256").digest()
        Path(self.after(words, "-o")).write_bytes(tag)

    def dictionarylockout(self, words: list[str]) -> None:
        if "-s" in words:
            self.limits = " ".join(words[words.index("-n") :])
        elif self.secret(self.after(words, "-p")).decode() != self.lockout:
            raise tpm.Failed("ERROR: 0x98e")
        else:
            self.cleared = True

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
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="station", DEFAULT_USER="PESA-1")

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

    def enrol(self, ident: str, secret: str, user: str = "PESA-1", password: str = "Password.Pesa1") -> int:
        return self.ask("enroll", ident, "password", user, typed=f"{secret}\n{password}\n")[0]

    def find(self, secret: str, *user: str) -> tuple[int, str]:
        return self.ask("find", *user, typed=f"{secret}\n")

    def status(self) -> list[str]:
        return self.ask("status")[1].splitlines()

    def wrong(self, times: int) -> None:
        self.fails.write_text(f"{times} 0\n")

    def counted(self) -> str:
        return next(line for line in self.status() if line.startswith("fails=")).removeprefix("fails=")

    @staticmethod
    def mode(path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)


class Enrolled(Room):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual((self.enrol("mario", "482691735204"), self.enrol("anna", "7731")), (0, 0))

    def test_each_secret_opens_the_password_of_its_person(self) -> None:
        self.assertEqual(self.find("7731", "PESA-1"), (0, "password anna PESA-1\nPassword.Pesa1\n"))
        self.assertRegex(self.status()[-1], r"\Aperson=mario password PESA-1 \d{4}-\d\d-\d\dT\d\d:\d\d\Z")

    def test_a_password_comes_out_as_it_went_in(self) -> None:
        self.assertEqual(self.enrol("bea", "8899", password="  pàss wörd\\ "), 0)
        self.assertEqual(self.find("8899")[1], "password bea PESA-1\n  pàss wörd\\ \n")

    def test_the_same_secret_is_of_one_person_only(self) -> None:
        self.assertEqual(self.enrol("luca", "482691735204"), 8)
        self.assertFalse((self.signin / "p/luca").exists())
        self.assertEqual(self.enrol("anna", "7731"), 0)  # enrolled again: her own is not somebody else's
        (self.signin / "p/anna").rename(self.signin / "p/zeta.new")  # one waiting for the certificate counts too
        self.assertEqual(self.enrol("luca", "7731"), 8)

    def test_what_root_keeps_and_what_the_kiosk_reads(self) -> None:
        for name in (
            "fp.priv",
            "fp.pub",
            "fp.bank",
            "p/mario/tag",
            "p/mario/user",
            "p/mario/pw.priv",
            "p/mario/pw.pub",
        ):
            with self.subTest(name):
                self.assertEqual(self.mode(self.signin / name), 0o600)
        for name in ("", "p", "p/mario"):
            with self.subTest(name):
                self.assertEqual(self.mode(self.signin / name), 0o755)

    def test_the_secret_is_nowhere(self) -> None:
        secret = "482691735204"
        kept = b"".join(file.read_bytes() for file in self.folder.rglob("*") if file.is_file())
        self.assertNotIn(secret.encode(), kept)
        self.assertNotIn(hashlib.sha256(secret.encode()).hexdigest().encode(), kept)
        self.assertFalse([words for words in self.tpm.ran if secret in " ".join(words)])
        self.assertEqual(list(self.run_folder.iterdir()), [])  # the work folder is gone

    def test_a_station_is_for_its_own_user_whatever_is_asked(self) -> None:
        self.assertEqual(self.find("7731", "SOMEONE-ELSE")[1].splitlines()[0], "password anna PESA-1")
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="station")
        self.assertEqual(self.find("7731", "PESA-1")[0], 7)

    def test_a_desktop_of_their_own(self) -> None:
        """The PIN opens the one typed, in any case; with nobody typed (a badge) the secret says who."""
        self.settings(SIGNIN="badge", SIGNIN_DESKTOP="personal")
        self.enrol("rossi", "5555", "ROSSI", "Pw")
        self.assertEqual(self.find("5555", "rossi"), (0, "password rossi ROSSI\nPw\n"))
        self.assertEqual(self.find("5555"), (0, "password rossi ROSSI\nPw\n"))
        self.assertEqual(self.find("5555", "BIANCHI")[0], 3)

    def test_another_start_of_the_device(self) -> None:
        """Nothing is found, nothing counted; the manager is told, and enrols everybody again."""
        self.tpm.start = "Secure Boot off"
        self.assertEqual(self.find("7731"), (6, ""))
        self.assertIn("fp=broken", self.status())
        self.assertEqual(self.counted(), "0")
        self.assertIn("answers no more on this start", self.events())
        self.assertEqual(self.enrol("eva", "9999"), 6)
        self.assertIn("forget all, then enrol everybody again", self.why)
        self.assertEqual(self.ask("forget", "all")[0], 0)
        self.assertIn("fp=none", self.status())
        self.assertEqual((self.enrol("eva", "9999"), self.find("9999")[0]), (0, 0))
        self.assertIn("fp=ok", self.status())

    def test_a_session_that_does_not_close_hides_nothing(self) -> None:
        with mock.patch.object(self.tpm, "flushcontext", side_effect=tpm.Failed("no such session")):
            self.assertEqual(self.find("7731")[0], 0)
            self.tpm.start = "Secure Boot off"
            self.assertIn("fp=broken", self.status())

    def test_the_tpm_does_not_answer(self) -> None:
        with mock.patch.object(self.tpm, "createprimary", side_effect=tpm.Failed("busy\nnow")):
            self.assertEqual(self.find("7731")[0], 6)
            self.assertIn("fp=unknown", self.status())
        with mock.patch.object(self.tpm, "unseal", side_effect=tpm.Failed("busy")):
            self.assertEqual(self.find("7731"), (6, ""))
        self.assertIn("the TPM did not answer (busy now)", self.events())
        self.assertEqual(self.counted(), "0")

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

        with mock.patch.object(enrol.shutil, "rmtree", refused), self.assertRaises(OSError):
            self.ask("forget", "all")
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
        self.assertEqual([line for line in self.status() if line.startswith("person=mario")].__len__(), 1)

    def test_only_root_asks(self) -> None:
        with mock.patch.object(os, "geteuid", return_value=1000):
            self.assertEqual(self.find("7731"), (2, ""))
        self.assertEqual(self.ask("find", "rossi", "extra", typed="7731\n")[0], 2)
        self.assertEqual(self.find("7731", "a b")[0], 2)


class Counted(Room):
    def setUp(self) -> None:
        super().setUp()
        self.enrol("mario", "4826")

    def test_a_wait_from_the_fifth_on_for_the_right_one_too(self) -> None:
        for _ in range(4):
            self.assertEqual(self.find("0000"), (3, "0\n"))
        self.assertEqual(self.find("0000"), (3, "60\n"))
        code, seconds = self.find("4826")
        self.assertEqual(code, 4)
        self.assertTrue(50 < int(seconds) <= 60)
        self.assertEqual(self.counted(), "5")

    def test_the_wait_doubles_to_a_day_at_most(self) -> None:
        waits = []
        for times in range(5, 19):
            self.wrong(times)
            waits.append(int(self.find("0000")[1]))
        self.assertEqual(waits[:4], [120, 240, 480, 960])
        self.assertEqual(waits[-1], 86400)

    def test_at_twenty_nothing_opens_until_the_manager_says(self) -> None:
        self.wrong(19)
        self.assertEqual((self.find("0000"), self.find("4826")), ((5, ""), (5, "")))
        self.assertIn("blocked=yes", self.status())
        self.assertIn("20 wrong in a row, this device takes no more", self.events())
        self.assertEqual(self.ask("unlock", typed="\n")[0], 0)
        self.assertEqual(self.find("4826")[0], 0)
        self.assertFalse(self.fails.exists())

    def test_what_is_no_secret_counts_as_a_wrong_one(self) -> None:
        self.assertEqual((self.find("")[0], self.find("12")[0], self.find("ABCD EF")[0]), (3, 3, 3))
        self.assertEqual((self.counted(), self.mode(self.fails)), ("3", 0o600))

    def test_what_cannot_be_counted_is_not_tried(self) -> None:
        """On a full disk every wrong one would be free."""
        with mock.patch.object(files, "write", side_effect=OSError(28, "No space left on device")):
            self.assertEqual((self.find("0000"), self.find("4826")), ((6, ""), (6, "")))
        self.assertIn("cannot be counted ([Errno 28] No space left on device)", self.events())
        self.assertEqual(self.find("4826")[0], 0)

    def test_who_gets_in_forgets_their_own_wrong_ones_only(self) -> None:
        self.settings(SIGNIN="pin", SIGNIN_DESKTOP="personal")
        self.enrol("rossi", "5555", "ROSSI")
        self.enrol("verdi", "6666", "VERDI")
        for user in ("Rossi", "nobody-here", "verdi"):
            self.find("0000", user)
        self.find("0000")
        self.find("6666", "verdi")
        self.assertEqual(self.counted(), "2")  # of rossi, and the one for no name
        self.find("5555", "rossi")
        self.assertEqual(self.counted(), "1")
        self.settings(SIGNIN="badge-pin", SIGNIN_DESKTOP="personal")
        self.enrol("bea", "04a1b2c3+2468", "BEA")
        self.find("04a1b2c3+2468")
        self.assertEqual(self.counted(), "0")

    def test_two_at_the_same_moment_are_two(self) -> None:
        """The TPM takes its time between the count read and the count written."""
        slow = self.tpm.hmac

        def hmac_slow(words: list[str]) -> None:
            time.sleep(0.1)
            slow(words)

        def one() -> None:
            with files.locked(command.LOCK, 5), tempfile_folder() as work, contextlib.suppress(find.Refused):
                find.find("", "0000", work)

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


@contextlib.contextmanager
def tempfile_folder():
    with command.tempfile.TemporaryDirectory() as folder:
        yield Path(folder)


class Refusals(Room):
    def test_what_is_no_id_no_user_and_no_secret(self) -> None:
        for ident, kind, user in (
            ("../x", "password", "u"),
            ("p1", "other", "u"),
            ("p1", "password", "a b"),
            ("", "", ""),
        ):
            with self.subTest((ident, kind, user)):
                self.assertEqual(self.ask("enroll", ident, kind, user, typed="1234\npw\n")[0], 2)
        for secret in ("123", "04A1B2C3", "04a1 b2", "04a1b2+12ab", "04a1b2+123", "#1234", "", "1" * 65):
            with self.subTest(secret):
                self.assertEqual(self.enrol("p1", secret), 2)
                self.assertIn("a PIN of 4 to 12 digits, a badge of 4 to 64", self.why)
        self.assertEqual(self.enrol("p1", "1234", password=""), 2)
        self.assertFalse((self.signin / "p").is_dir() and list((self.signin / "p").iterdir()))

    def test_without_a_tpm_of_ours(self) -> None:
        self.tpm.endorsement = True
        self.assertEqual((self.enrol("p1", "1234"), self.status()[0]), (7, "tpm=foreign"))
        self.version.write_text("1\n")
        self.assertEqual((self.enrol("p1", "1234"), self.find("1234")[0], self.status()[0]), (7, 7, "tpm=no"))
        self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 7)

    def test_an_enrolment_that_fails_leaves_nothing(self) -> None:
        with mock.patch.object(self.tpm, "create", side_effect=tpm.Failed("no room\nin the TPM")):
            self.assertEqual(self.enrol("p1", "1234"), 6)
            self.assertIn("no room\nin the TPM", self.why)
        self.enrol("p1", "1234")
        with mock.patch.object(tpm, "seal", side_effect=tpm.Failed("no")):
            self.assertEqual(self.enrol("p2", "5678"), 6)
        self.assertEqual([p.name for p in (self.signin / "p").iterdir()], ["p1"])

    def test_the_commands_there_are(self) -> None:
        for arguments in ((), ("enrol",), ("enroll", "p1"), ("status", "now")):
            self.assertEqual(self.ask(*arguments)[0], 2)
            self.assertIn("usage: signin-key.sh status | enroll", self.why)


class Lockout(Room):
    def test_the_password_of_the_manager_once(self) -> None:
        self.assertEqual(self.ask("lockout", typed="short\n")[0], 2)
        self.assertIn("lockout=open", self.status())
        self.assertEqual(self.ask("lockout", typed=f"{PASSWORD}\n")[0], 0)
        self.assertEqual((self.tpm.lockout, self.tpm.limits), (PASSWORD, "-n 32 -t 7200 -l 86400"))
        self.assertIn("lockout=ours", self.status())
        self.assertEqual(self.ask("lockout", typed="another-password-of-it\n")[0], 0)
        self.assertEqual(self.tpm.lockout, PASSWORD)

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
    def certificate(self, key: Path) -> bytes:
        words = ("openssl", "req", "-x509", "-new", "-key", key, "-subj", "/CN=anybody", "-days", "2")
        return subprocess.run(words, check=True, capture_output=True).stdout

    def test_from_the_request_to_the_certificate(self) -> None:
        code, request = self.ask("enroll", "p1", "cert", "PESA-1", typed="4826\n")
        self.assertEqual((code, request.splitlines()[0]), (0, "-----BEGIN CERTIFICATE REQUEST-----"))
        waiting = self.signin / "p/p1.new"
        self.assertEqual(self.tpm.typed, signin.authorization("4826"))
        self.assertEqual(len(self.tpm.typed), 32)
        self.assertFalse([words for words in self.tpm.ran if self.tpm.typed in " ".join(words)])
        self.assertEqual((self.mode(waiting / "key.tss"), (waiting / "key.tss").group()), (0o640, "kiosk"))
        self.assertFalse([line for line in self.status() if line.startswith("person=")])

        other = self.folder / "other.key"
        subprocess.run(["openssl", "genrsa", "-out", other], check=True, capture_output=True)
        for wrong in (self.certificate(other), b"not a certificate", b""):
            self.assertEqual(self.ask("install", "p1", typed=wrong)[0], 2)
        self.assertEqual(self.ask("install", "p1", typed=self.certificate(waiting / "key.tss"))[0], 0)
        self.assertEqual(self.mode(self.signin / "p/p1/cert.pem"), 0o644)
        self.assertRegex(self.events(), r"certificate of p1 installed \(valid until .+ GMT\)")
        self.assertRegex(self.status()[-1], r"\Aperson=p1 cert PESA-1 ")
        self.assertEqual(self.find("4826"), (0, f"cert p1 PESA-1\n{self.tpm.typed}\n"))

    def test_without_a_request(self) -> None:
        self.assertEqual((self.ask("install", "p1")[0], self.ask("install", "../x")[0]), (5, 2))


class Program(unittest.TestCase):
    """tpm.run and the program that makes the key, as they are."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(command.tempfile.TemporaryDirectory()))

    def test_the_tools_find_the_tpm_and_openssl_its_provider(self) -> None:
        tpm.run("sh", "-c", f"cat >{self.folder}/typed; env >{self.folder}/env", typed="on the input")
        self.assertEqual((self.folder / "typed").read_text(), "on the input")
        for line in ("TPM2TOOLS_TCTI=device:/dev/tpmrm0", "TPM2OPENSSL_TCTI=device:/dev/tpmrm0"):
            self.assertIn(line, (self.folder / "env").read_text().splitlines())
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

    def test_what_openssl_has_is_called_as_it_is(self) -> None:
        """The key itself needs a TPM: here every function is found, and the errors of OpenSSL are read."""
        library = tpm_key.ctypes.CDLL("libcrypto.so.3")
        for name in tpm_key.FUNCTIONS:
            self.assertTrue(getattr(library, name))


if __name__ == "__main__":
    unittest.main()
