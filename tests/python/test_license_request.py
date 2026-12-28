"""The request of a customer to add-license.sh: what is taken, what is refused, and the keys of the modules wrapped for
the site, which open with its private keys. The vector in tests/fixtures is one of them, for the tests of the
manager."""

import base64
import importlib.util
import json
import secrets
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

from cryptography.exceptions import InvalidTag
from license_room import PUBLISH, Encryption, Site, licence_keys, output, run, written

VECTOR = Path(__file__).parents[1] / "fixtures/license-wrap.json"
# the DER of a private ML-KEM-768 key given by its seed alone (d and z of FIPS 203)
MLKEM_SEED_DER = bytes.fromhex("3054020100300b060960864801650304040204428040")


def reader() -> ModuleType:
    """license-request.py, its name is not one of a module."""
    spec = importlib.util.spec_from_file_location("license_request", PUBLISH / "license-request.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def flowed(lines: list[str], width: int = 76) -> list[str]:
    """The lines as a mail program breaks them (format=flowed): a space at the end of each piece but the last."""
    found = []
    for line in lines:
        pieces = [line[at : at + width] for at in range(0, len(line), width)]
        found += [f"{piece} " for piece in pieces[:-1]] + pieces[-1:]
    return found


class Requests(unittest.TestCase):
    keys: Path
    here: Site
    there: Site

    @classmethod
    def setUpClass(cls) -> None:
        cls.keys = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.keys)
        licence_keys(cls.keys / "ours")
        cls.here, cls.there = (Site(licence_keys(cls.keys / name)) for name in ("here", "there"))

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        # keys of this test alone: never the ones of whoever runs it
        self.modules = self.keys / "ours/modules"
        shutil.rmtree(self.modules, ignore_errors=True)
        self.modules.mkdir()
        self.key = {module: secrets.token_bytes(32) for module in ("signin", "stick")}
        for module, key in self.key.items():
            (self.modules / f"{module}.key").write_text(key.hex() + "\n")

    def add(self, lines: list[str], *options: str, end: str = "\n", before: str = "") -> dict[str, object]:
        request = written(self.dir / "request.txt", lines, end, before)
        out = run(PUBLISH / "add-license.sh", request, *options, LICENSE_HOME=str(self.keys / "ours"))
        made = next(line.strip() for line in out.splitlines() if line.endswith("license.json"))
        said: dict[str, object] = json.loads(Path(made).read_text())
        return said

    def refused(self, why: str, lines: list[str], *options: str) -> None:
        """Nothing is issued and nothing is in the register."""
        ours = self.keys / "ours"
        before = self.issued()
        with self.assertRaises(subprocess.CalledProcessError) as failed:
            self.add(lines, *options)
        self.assertEqual((failed.exception.returncode, self.issued()), (2, before))
        self.assertIn(why, failed.exception.stderr)
        self.assertEqual(list(ours.glob("emesse/.new.*")), [])

    def issued(self) -> tuple[list[Path], str]:
        register = self.keys / "ours/registro.tsv"
        return sorted((self.keys / "ours").glob("emesse/*")), register.read_text() if register.exists() else ""

    def opened(self, said: dict[str, object], module: str, to: Encryption) -> bytes:
        wrapped = said["key"]
        assert isinstance(wrapped, dict)
        data = base64.b64decode(wrapped[module], validate=True)
        self.assertEqual((len(data), data[:5]), (1185, b"OTRW1"))
        return to.opened(data, module, str(said["site"]))

    def test_a_good_request_gives_the_key_of_the_module_to_the_site_alone(self) -> None:
        said = self.add(self.here.request(), "--nome", "-Cliente-")
        self.assertEqual((said["site"], said["modules"], said["name"]), (self.here.id, ["signin"], "-Cliente-"))
        self.assertEqual(self.opened(said, "signin", self.here.encryption), self.key["signin"])
        with self.assertRaises(InvalidTag):
            self.opened(said, "signin", self.there.encryption)
        self.assertTrue(self.issued()[1].endswith(f"\t{self.here.id}\tsignin\t-\t-\t-Cliente-\n"))

    def test_the_words_of_the_mail_and_the_line_ends_of_windows(self) -> None:
        said = self.add(self.here.request(), end="\r\n", before="\ufeffHello,\r\nwe ask for a licence.\r\n\r\n")
        self.assertEqual(self.opened(said, "signin", self.here.encryption), self.key["signin"])

    def test_what_a_mail_has_after_the_request_is_left_aside(self) -> None:
        good = self.here.request()
        for after in (["", "Best regards", "Mario"], ["Thanks"], ["-- ", "ACME"]):
            with self.subTest(after):
                said = self.add([*good, *after], end="\r\n", before="Hello,\r\n\r\n")
                self.assertEqual(self.opened(said, "signin", self.here.encryption), self.key["signin"])

    def test_a_request_broken_by_a_mail_is_put_together_again(self) -> None:
        good = self.here.request()
        broken = flowed(good)
        self.assertGreater(len(broken), 25)  # the long lines, the one of the signature among them
        self.assertFalse(broken[-1].startswith("sig="))
        read = reader().parsed
        whole = read("".join(f"{line}\n" for line in good).encode())
        fields, text, signatures = read("".join(f"{line}\r\n" for line in [*broken, "Thanks"]).encode())
        self.assertEqual((fields, text), whole[:2])
        self.assertIn(whole[2][0], signatures)
        one = self.add(good)
        for after in ([], ["Thanks"], ["", "Best regards"]):
            with self.subTest(after):
                other = self.add([*broken, *after], end="\r\n", before="Hello,\r\n\r\n")
                for said in (one, other):
                    self.assertEqual(self.opened(said, "signin", self.here.encryption), self.key["signin"])
                same = ("v", "site", "modules", "issued")
                self.assertEqual([other[name] for name in same], [one[name] for name in same])
        # a piece lost on the way
        self.refused("attached file", [*broken[:8], *broken[9:]])

    def test_a_signing_subkey_of_the_site_is_the_site(self) -> None:
        site = Site(licence_keys(self.dir / "sub"))
        output("gpg", "--homedir", site.home, "--batch", "--passphrase", "", "--quick-add-key", site.id,
               "ed25519", "sign", "never")  # fmt: skip
        said = self.add(site.request())
        self.assertEqual(said["site"], site.id)

    def test_the_modules_are_those_asked_for_or_some_of_them(self) -> None:
        both = self.here.request("stick,signin")
        said = self.add(both)
        self.assertEqual(said["modules"], ["signin", "stick"])
        for module in ("signin", "stick"):
            self.assertEqual(self.opened(said, module, self.here.encryption), self.key[module])
        fewer = self.add(both, "--moduli", "stick")
        self.assertEqual((fewer["modules"], list(fewer["key"])), (["stick"], ["stick"]))  # type: ignore[call-overload]
        self.refused("does not ask for the module", self.here.request(), "--modules", "stick")

    def test_a_module_without_a_good_key_gives_no_licence(self) -> None:
        self.refused("no key of the module other", self.here.request("signin,other"))
        (self.modules / "signin.key").write_text("12ab\n")
        self.refused("is not 64 hex digits", self.here.request())
        self.refused("not a list of ids", self.here.request("../signin"))

    def test_changed_on_the_way_or_of_another_site_it_is_refused(self) -> None:
        good = self.here.request()
        signature = bytearray(base64.b64decode(good[-1].removeprefix("sig=")))
        signature[-1] ^= 1
        self.refused("signature of the request", [*good[:-1], "sig=" + base64.b64encode(signature).decode()])
        for name in ("x25519", "mlkem768"):
            other = f"{name}={self.there.encryption.publics()[name]}"
            changed = [other if line.startswith(f"{name}=") else line for line in good]
            self.refused("signature of the request", changed)
        self.refused("of another site", self.here.request(pubkey=self.there.public()))
        # signed by another, with the key of the site in it
        self.refused("signature of the request", [*good[:-1], self.there.sig(good[:-1])])
        two = base64.b64decode(self.here.public()) + base64.b64decode(self.there.public())
        self.refused("not one OpenPGP public key", self.here.request(pubkey=base64.b64encode(two).decode()))

    def test_what_is_not_a_request_of_version_2(self) -> None:
        good = self.here.request()
        self.refused("only version 2", ["OTR-LICENCE-REQUEST 1", *good[1:6]])
        for why, lines in (
            ("no OTR-LICENCE-REQUEST", good[1:]),
            ("out of place", [good[0], good[2], good[1], *good[3:]]),
            ("cut short", good[:-1]),
            ("out of place", [*good[:-1], good[4], good[-1]]),
            ("site= is not 40", self.here.request(site=self.here.id.lower())),
            ("x25519= is not base64", self.here.request(x25519="***")),
            ("mlkem768= is not a public key", self.here.request(mlkem768=self.here.encryption.publics()["x25519"])),
        ):
            with self.subTest(why):
                self.refused(why, lines)


class Vector(unittest.TestCase):
    def test_it_opens_with_the_private_keys_it_carries(self) -> None:
        said = json.loads(VECTOR.read_text())
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        der, mlkem = folder / "mlkem.der", folder / "mlkem.pem"
        der.write_bytes(MLKEM_SEED_DER + bytes.fromhex(said["mlkem768_seed"]))
        output("openssl", "pkey", "-inform", "DER", "-in", der, "-out", mlkem)
        own = Encryption(bytes.fromhex(said["x25519_scalar"]), mlkem)
        self.assertEqual(own.publics(), {"x25519": said["x25519"], "mlkem768": said["mlkem768"]})
        opened = own.opened(base64.b64decode(said["wrapped"]), said["module"], said["site"])
        self.assertEqual(opened.hex(), said["key"])


if __name__ == "__main__":
    unittest.main()
