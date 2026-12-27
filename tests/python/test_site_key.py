"""The keys of the site as the manager sends them over SSH, and the OpenPGP packets their fingerprints come from."""

import base64
import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import events, paths, sent, signed, site_key

BODY = b"\x04" + b"k" * 40
ML = signed.MLDSA_START + b"m" * (signed.MLDSA_KEY - len(signed.MLDSA_START))


def fingerprint(body: bytes) -> str:
    # SHA-1 is what the fingerprint of an OpenPGP v4 key is (RFC 4880)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return hashlib.sha1(b"\x99" + len(body).to_bytes(2) + body).hexdigest().upper()


def packet(body: bytes, tag: int = 6, form: str = "old1") -> bytes:
    size = len(body)
    if form.startswith("old"):
        width = int(form[3])
        return bytes([0x80 | tag << 2 | {1: 0, 2: 1, 4: 2}[width]]) + size.to_bytes(width) + body
    head = bytes([0xC0 | tag])
    if form == "new1":
        return head + bytes([size]) + body
    if form == "new2":
        return head + bytes([((size - 192) >> 8) + 192, (size - 192) & 0xFF]) + body
    return head + b"\xff" + size.to_bytes(4) + body


def armored(data: bytes, extra: str = "") -> bytes:
    text = base64.b64encode(data).decode()
    return f"-----BEGIN PGP PUBLIC KEY BLOCK-----\n{extra}\n{text}\n-----END PGP PUBLIC KEY BLOCK-----\n".encode()


def pem(der: bytes) -> bytes:
    return b"-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(der) + b"\n-----END PUBLIC KEY-----\n"


class Packets(unittest.TestCase):
    def test_a_key_in_every_form_of_length(self) -> None:
        big = b"\x04" + b"b" * 600
        forms = (("old1", BODY), ("old2", big), ("old4", big), ("new1", BODY), ("new2", big), ("new5", big))
        for form, body in forms:
            data = packet(body, form=form) + packet(b"name", tag=13)
            self.assertEqual(signed.openpgp_fingerprints(data), [fingerprint(body)], form)

    def test_every_block_and_every_main_key_counts(self) -> None:
        other = b"\x04" + b"o" * 40
        for data in (armored(packet(BODY)) + armored(packet(other)), armored(packet(BODY) + packet(other))):
            self.assertEqual(signed.openpgp_fingerprints(data), [fingerprint(BODY), fingerprint(other)])
        with_checksum = armored(packet(BODY), "Comment: x\n").replace(b"\n-----END", b"\n=abcd\n-----END")
        for data in (armored(packet(BODY), "Comment: x\n"), with_checksum.replace(b"\n", b"\r\n")):
            self.assertEqual(signed.openpgp_fingerprints(data), [fingerprint(BODY)])

    def test_what_is_not_whole_openpgp_has_no_key(self) -> None:
        good = packet(BODY)
        hidden = armored(good) + b"-----BEGIN PGP PRIVATE KEY BLOCK-----\n\nAAAA\n-----END PGP PRIVATE KEY BLOCK-----\n"
        for name, data in (
            ("cut", good + packet(BODY)[:-1]),
            ("no packet", good + b"\x00\x00"),
            ("partial length", good + b"\xcd\xe0" + b"x" * 300),
            ("indeterminate", good + b"\xb7" + b"x" * 5),
            ("another block", hidden),
            ("not a header", good + b"\x01\x00\x00"),
            ("the header alone", good + b"\xc6"),
            ("too big for a key", packet(b"\x04" + b"k" * 70000, form="new5")),
        ):
            self.assertEqual(signed.openpgp_fingerprints(data), [], name)
        self.assertEqual(signed.openpgp_fingerprints(packet(b"\x06" + b"v" * 40)), ["unknown"])
        self.assertEqual(signed.openpgp_fingerprint(packet(b"\x06" + b"v" * 40)), "")

    def test_an_mldsa_key_is_that_size_and_kind(self) -> None:
        self.assertEqual(signed.mldsa_key(pem(ML)), ML)
        self.assertEqual(signed.mldsa_fingerprint(pem(ML)), hashlib.sha256(ML).hexdigest().upper())
        for bad in (ML[:-1], ML + b"x", b"x" + ML[1:]):
            self.assertEqual(signed.mldsa_key(pem(bad)), b"")

    def test_a_file_goes_with_both_its_signatures(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "f")
            for names in (("f", "f.sig", "f.mldsa"), ()):  # none of them there is no error
                for name in (*names, "f.other"):
                    Path(folder, name).touch()
                signed.forget(file)
                self.assertEqual(os.listdir(folder), ["f.other"])


class SiteKey(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.said: list[str] = []
        root = (os, "getuid", lambda: 0)
        fakes.patch_all(self, ((paths, "ETC", self.dir), (events, "event", self.said.append), root))

    def ask(self, action: str, data: bytes = b"") -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.object(sent.sys, "stdin", mock.Mock(buffer=io.BytesIO(data))), contextlib.redirect_stdout(out):
            code = site_key.main([action])
        return code, out.getvalue().strip()

    def test_the_key_sent_is_put_in_place_said_and_shown(self) -> None:
        key, print_of = armored(packet(BODY)), fingerprint(BODY)
        self.assertEqual(self.ask("show"), (0, "none"))
        self.assertEqual(self.ask("install", key), (0, f"OK={print_of}"))
        self.assertEqual((self.dir / "update-key.asc").read_bytes(), key)
        self.assertEqual(self.said, [f"site key of the updates: {print_of} (was none), sent by the manager"])
        self.assertEqual(self.ask("install", key), (0, f"OK={print_of} (already in place)"))
        self.assertEqual((self.ask("show"), len(self.said)), ((0, print_of), 1))

    def test_only_the_post_quantum_key_itself_goes_in_place(self) -> None:
        print_of = hashlib.sha256(ML).hexdigest().upper()
        self.assertEqual(self.ask("install-pq", b"a note\n" + pem(ML) + b"rm -rf\n"), (0, f"OK-PQ={print_of}"))
        kept = (self.dir / "update-key-mldsa.pem").read_text()
        self.assertEqual(signed.mldsa_key(kept.encode()), ML)
        self.assertTrue(all(len(line) <= 64 for line in kept.splitlines()))
        self.assertNotIn("rm -rf", kept)
        self.assertEqual(self.ask("show-pq"), (0, print_of))
        self.assertIn("post-quantum site key", self.said[0])

    def test_what_is_refused_leaves_the_key_in_place(self) -> None:
        key = armored(packet(BODY))
        self.ask("install", key)
        self.ask("install-pq", pem(ML))
        other = armored(packet(b"\x04" + b"o" * 40))
        for action, data, why in (
            ("install", b"-----BEGIN PGP PRIVATE KEY BLOCK-----\n" + other, "a secret key"),
            ("install", other + b"PRIVATE KEY", "a secret key"),
            ("install", packet(b"\x04" + b"o" * 40), "not an armored"),
            ("install", key + other, "more than one public key"),
            ("install", armored(packet(b"\x06" + b"o" * 40)), "no version 4"),
            ("install", armored(packet(b"name", tag=13)), "no version 4"),
            ("install", other + b" " * (1 << 16), "more than 65536 bytes"),
            ("install-pq", pem(ML[:-1]), "not an ML-DSA-65"),
        ):
            code, out = self.ask(action, data)
            self.assertEqual((code, out.startswith("ERROR"), why in out), (1, True, True), (why, out))
        self.assertEqual((self.dir / "update-key.asc").read_bytes(), key)
        self.assertEqual(len(self.said), 2)
        with mock.patch.object(os, "getuid", return_value=1000):
            self.assertEqual(self.ask("install", other), (1, "ERROR=run as root"))

    def test_the_actions_there_are(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            for args in ([], ["remove"], ["show", "x"]):
                self.assertEqual(site_key.main(args), 2)


if __name__ == "__main__":
    unittest.main()
