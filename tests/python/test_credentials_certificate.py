"""Signing in with a PIN or a badge: who is enrolled, whose a secret is, how many wrong ones. The TPM is a stand-in that
seals and opens with the authorization as a TPM does; the key it makes for a certificate is one of OpenSSL."""

import os
import stat
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from credentials_room import PASSWORD, Room
from otr import paths, signin
from otr.signin import __main__ as command
from otr.signin import tpm, tpm_key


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
