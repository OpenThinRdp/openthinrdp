"""The signatures: made here with OpenSSL and gpg, and one made by Windows (the manager)."""

import shutil
import subprocess
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import events, paths, signed
from otr.settings import central

WINDOWS = Path(__file__).parents[1] / "fixtures/mldsa"


def run(*command: object) -> None:
    subprocess.run([str(part) for part in command], check=True, capture_output=True)


class SignedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name in ("ETC", "STATE"):
            mock.patch.object(paths, name, self.dir).start()
        for name in ("CONF", "SITE", "DEFAULTS"):
            mock.patch.object(paths, name, self.dir / name).start()
        fakes.read_only_from(self, self.dir / "CONF")
        self.events = mock.patch.object(events, "event").start()
        self.addCleanup(mock.patch.stopall)
        self.gpg = ("gpg", "--homedir", self.dir / "gpg", "-q", "--batch", "--yes", "--passphrase", "")
        (self.dir / "gpg").mkdir(mode=0o700)
        self.keys = {name: self.key(name) for name in ("site", "stranger")}
        self.file = self.dir / "file"
        self.file.write_text("data\n")

    def key(self, name: str) -> signed.Key:
        run(*self.gpg, "--quick-gen-key", f"<{name}@example.invalid>", "ed25519", "sign", "never")
        key = signed.Key(name, self.dir / f"{name}.asc", self.dir / f"{name}.pem")
        run(*self.gpg, "--armor", "--export", "-o", key.openpgp, f"{name}@example.invalid")
        run("openssl", "genpkey", "-algorithm", "ML-DSA-65", "-out", self.dir / f"{name}.key")
        run("openssl", "pkey", "-in", self.dir / f"{name}.key", "-pubout", "-out", key.mldsa)
        return key

    def sign(self, openpgp: str = "site", mldsa: str = "") -> None:
        run(
            *self.gpg,
            "--local-user",
            f"{openpgp}@example.invalid",
            "--armor",
            "--detach-sign",
            "-o",
            f"{self.file}.sig",
            self.file,
        )
        Path(f"{self.file}.mldsa").unlink(missing_ok=True)
        if mldsa:
            run(
                "openssl",
                "pkeyutl",
                "-sign",
                "-inkey",
                self.dir / f"{mldsa}.key",
                "-rawin",
                "-in",
                self.file,
                "-out",
                self.dir / "raw",
            )
            text = signed.base64.b64encode((self.dir / "raw").read_bytes()).decode()
            Path(f"{self.file}.mldsa").write_text(f"OTR-MLDSA65 1\n{text}\n")

    def refused(self, *keys: signed.Key) -> str:
        """Why the file is not taken; "" when it is."""
        try:
            signed.verify("share", self.file, keys or (self.keys["site"],))
        except signed.Refused as why:
            return type(why).__name__ if isinstance(why, signed.NotSigned) else str(why)
        return ""

    def test_openpgp(self) -> None:
        self.sign("stranger")
        self.assertEqual(self.refused(), "NotSigned")
        self.assertEqual(self.refused(*self.keys.values()), "")
        self.file.write_text("other\n")
        self.assertEqual(self.refused(*self.keys.values()), "NotSigned")

    def test_post_quantum_is_required_once_seen(self) -> None:
        self.sign()
        self.assertEqual(self.refused(), "")
        self.sign(mldsa="stranger")
        self.assertIn("is not good", self.refused())
        self.assertEqual(signed.required(), [])
        self.sign(mldsa="site")
        self.assertEqual((self.refused(), signed.required()), ("", ["share"]))
        self.sign()
        self.assertIn("has had good ones", self.refused())
        self.assertEqual(self.events.call_count, 1)

    def test_every_channel_that_brought_one_is_named_to_the_manager(self) -> None:
        self.sign(mldsa="site")
        for channel in ("github", "share", "available", "config", "notice"):
            signed.verify(channel, self.file, (self.keys["site"],))
        self.assertEqual(signed.required(), ["github", "share", "available", "config", "notice"])

    def test_both_halves_of_one_signer(self) -> None:
        self.sign("site", mldsa="stranger")
        self.assertIn("is not good", self.refused(*self.keys.values()))

    def test_required_by_the_settings(self) -> None:
        (self.dir / "CONF").write_text("SIGN_PQ=required\n")
        self.sign()
        self.assertIn("SIGN_PQ=required", self.refused())
        self.keys["site"].mldsa.unlink()
        self.assertIn("has no post-quantum key", self.refused())

    def test_a_signature_not_as_it_must_be(self) -> None:
        self.sign(mldsa="site")
        file, site = Path(f"{self.file}.mldsa"), self.keys["site"]
        good = file.read_text()
        self.assertTrue(site.signed_mldsa(self.file))
        wrong = good.replace("1\n", "1\nAAAA"), good[:-9], "OTR-MLDSA65 1\nA\n", ""
        for bad in (good.split("\n")[1], good.replace(" 1\n", " 2\n"), *wrong):
            file.write_text(bad)
            self.assertFalse(site.signed_mldsa(self.file), bad[:40])

    def test_made_by_windows(self) -> None:
        key = signed.Key("", Path("/nonexistent"), WINDOWS / "windows-cng-test-only.pem")
        self.assertTrue(key.signed_mldsa(WINDOWS / "windows-cng-message"))
        self.assertEqual(key.fingerprints, ("", "31F60BB46E8A01132ACEAE28B75C07C821AF5C3DFE5D1376D21F2C331D48628C"))

    def test_fingerprints(self) -> None:
        key = self.keys["site"]
        listed = subprocess.run(
            [*map(str, self.gpg), "--with-colons", "--fingerprint", "site@example.invalid"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        fingerprint = next(line for line in listed.splitlines() if line.startswith("fpr")).split(":")[9]
        self.assertEqual(key.fingerprints[0], fingerprint)
        run(*self.gpg, "--dearmor", "-o", self.dir / "binary", key.openpgp)
        self.assertEqual(signed.openpgp_fingerprint((self.dir / "binary").read_bytes()), fingerprint)
        run("openssl", "genpkey", "-algorithm", "ed25519", "-out", self.dir / "ed.key")
        run("openssl", "pkey", "-in", self.dir / "ed.key", "-pubout", "-out", self.dir / "ed.pem")
        for data in (b"", b"x", b"garbage\n", (self.dir / "ed.pem").read_bytes()):
            self.assertEqual((signed.openpgp_fingerprint(data), signed.mldsa_fingerprint(data)), ("", ""))


class Time(unittest.TestCase):
    """What comes from outside is read in a time that grows with its length, not with its square."""

    def test_100000_characters(self) -> None:
        public = b"-----BEGIN PUBLIC KEY-----"
        block = b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n"
        cases: tuple[tuple[str, Callable[[Any], object], bytes | str], ...] = (
            ("spaces in a PEM", signed.mldsa_key, public + b" " * 100000 + b"x"),
            ("lines in a PEM", signed.mldsa_key, public + b" \n" * 50000 + b"x"),
            ("many PEM beginnings", signed.mldsa_key, public * 4000),
            ("blank lines in armor", signed.openpgp_fingerprints, block + b"\n" * 100000 + b"x"),
            ("paragraphs in armor", signed.openpgp_fingerprints, block + b"a\n\n" * 33000),
            ("many beginnings", signed.openpgp_fingerprints, block * 2700),
            ("spaces in a settings file", central.parse, "K=a" + " " * 100000 + "x"),
        )
        for name, read, data in cases:
            with self.subTest(name):
                start = time.monotonic()
                read(data)
                self.assertLess(time.monotonic() - start, 1)


if __name__ == "__main__":
    unittest.main()
