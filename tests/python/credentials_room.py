"""What the tests of test_credentials*.py share."""

import contextlib
import hmac
import io
import os
import stat
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from unittest import mock

from fakes import Device
from otr import licensing, paths, shell, signin
from otr.signin import __main__ as command
from otr.signin import attempts, enrol, fingerprint, lockout, people, tpm
from recorder import keywords

PASSWORD = "0123456789abcdef0123"  # of the lockout


class Tpm:
    """tpm2-tools and OpenSSL with the provider of the TPM. It counts the wrong authorizations as a TPM does, and what
    another one made, or it itself before it was cleared, does not load."""

    def __init__(self) -> None:
        self.lockout, self.cleared, self.limits = "", False, ""
        self.endorsement = False
        self.seed = "first"
        self.wrong, self.most = 0, 32
        self.ran: list[tuple[str, ...]] = []

    def output(self, *said: str | Path, **more: object) -> str:
        if said[0] == "tpm2_getcap":
            sets = {"owner": False, "endorsement": self.endorsement, "lockout": bool(self.lockout)}
            numbers = {"LOCKOUT_COUNTER": self.wrong, "MAX_AUTH_FAIL": self.most, "LOCKOUT_INTERVAL": 3600}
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
            (licensing, "until", lambda: date.max),  # a licence for good (test_licensing.py has the others)
        ):
            self.patch(module, name, where)
        self.access: list[str] = []  # what the kiosk account was given on the TPM, in turn
        real_run = shell.run

        def run(*command: str | Path, stdin: str | None = None, **more: object) -> object:
            if command[0] != "systemd-tmpfiles":
                return real_run(*command, stdin=stdin, **keywords(more))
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
        return code, out.buffer.getvalue().decode()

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


class PowerCut(BaseException):
    """The device goes off: nothing after it runs."""
