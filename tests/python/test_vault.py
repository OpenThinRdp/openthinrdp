"""The secrets, with a TPM stood in for (base64), and the password remembered."""

import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, events, paths, remember, secret, vault


class Device(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.has_tpm, self.answers, self.broken = True, True, False
        self.said: list[str] = []
        self.settings: dict[str, str] = {}
        plain = {name: self.dir / "plain" / name for name in secret.PLAIN}
        fakes.patch_all(
            self,
            (
                (secret, "PLAIN", plain),
                (secret, "SEALED", self.dir / "sealed"),
                (secret, "MEMORY", self.dir / "memory"),
                (vault, "SSHD", self.dir / "sshd.conf"),
                (secret, "SSH", self.dir / "plain"),
                (paths, "STATE", self.dir),
                (paths, "LOG", self.dir / "log"),
                (secret, "tpm", lambda: self.has_tpm),
                (secret, "creds", self.creds),
                (secret.time, "sleep", lambda _: None),
                (events, "event", self.said.append),
                (conf, "Layers", self.layers),
            ),
        )
        self.tries = 0

    def layers(self) -> mock.Mock:
        return mock.Mock(get=lambda key: self.settings.get(key, ""))

    def creds(self, what: str, *arguments: str, data: bytes = b"") -> bytes | None:
        source, target = arguments[-2:]
        if what == "encrypt":
            Path(target).write_bytes(b"SEALED" + base64.b64encode(data))
            return b""
        self.tries += 1
        if not self.answers:
            return None
        return b"wrong" if self.broken else base64.b64decode(Path(source).read_bytes()[6:])


class Vault(Device):
    def plain(self, name: str, text: str = "") -> secret.Secret:
        found = secret.Secret(name)
        if text:
            found.plain.parent.mkdir(exist_ok=True)
            found.plain.write_text(text)
        return found

    def test_without_a_tpm(self) -> None:
        self.has_tpm = False
        smb = self.plain("smb.cred")
        self.assertTrue(smb.keep("password=1\n"))
        vault.at_boot()
        self.assertEqual((smb.path(), smb.read(), smb.plain.stat().st_mode & 0o777), (smb.plain, "password=1\n", 0o600))
        self.assertEqual(secret.mode(), "file (no TPM)")

    def test_into_the_tpm_and_out_at_each_start(self) -> None:
        smb, eap = self.plain("smb.cred", "password=1\n"), self.plain("eap-password", "p\n")
        vault.at_boot()
        self.assertEqual(
            (smb.plain.readlink(), smb.read(), eap.plain.exists()),
            ((self.dir / "memory/smb.cred"), "password=1\n", False),
        )
        self.assertNotIn(b"password=1", (self.dir / "sealed/smb.cred.cred").read_bytes())
        self.assertEqual((self.dir / "memory/smb.cred").stat().st_mode & 0o777, 0o600)
        self.assertEqual(secret.mode(), "tpm")
        self.assertIn("secrets moved into the TPM: smb.cred eap-password", self.said[-1])
        (self.dir / "memory/smb.cred").unlink()
        smb.plain.unlink()
        smb.plain.write_text("password=stray\n")
        vault.at_boot()
        self.assertEqual(smb.plain.read_text(), "password=1\n")
        self.assertTrue(smb.plain.is_symlink())

    def test_the_folder_of_the_settings_keeps_its_mode(self) -> None:
        folder = self.dir / "etc"
        folder.mkdir()
        folder.chmod(0o755)  # the kiosk reads the settings in it
        with mock.patch.object(secret, "SEALED", folder / "sealed"):
            self.assertTrue(secret.Secret("smb.cred").keep("x\n"))
        self.assertEqual(folder.stat().st_mode & 0o777, 0o755)

    def test_the_folders_of_the_secrets_are_for_root_only(self) -> None:
        self.assertTrue(secret.Secret("smb.cred").keep("x\n"))
        for folder in ("sealed", "memory"):
            self.assertEqual((self.dir / folder).stat().st_mode & 0o777, 0o700, folder)

    def test_off_brings_them_back(self) -> None:
        smb = self.plain("smb.cred", "password=1\n")
        vault.at_boot()
        self.settings["TPM_SECRETS"] = "off"
        vault.at_boot()
        self.assertEqual((smb.plain.is_symlink(), smb.plain.read_text(), smb.sealed()), (False, "password=1\n", False))
        self.assertIn("secrets back to root-only files (TPM_SECRETS=off): smb.cred", self.said)
        self.assertEqual(secret.mode(), "file (TPM_SECRETS=off)")

    def test_the_central_setting_first(self) -> None:
        for name, common, host, value in (
            ("off", "\ufeffTPM_SECRETS = off\r\n", "", "off"),
            ("this device wins", "TPM_SECRETS=off\n", "TPM_SECRETS=on\n", "on"),
            ("none", "", "", "on"),
        ):
            with self.subTest(name):
                (self.dir / "central-common.conf").write_text(common)
                (self.dir / "central-host.conf").write_text(host)
                self.assertEqual(secret.setting(), value)

    def test_a_tpm_that_does_not_give_it_back(self) -> None:
        self.broken = True
        smb = self.plain("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        self.assertEqual((smb.sealed(), smb.plain.read_text()), (False, "x\n"))
        self.assertIn("did not give it back correctly", self.said[-1])

    def test_given_up_after_three_starts(self) -> None:
        smb = self.plain("smb.cred", "x\n")
        vault.at_boot()
        (self.dir / "memory/smb.cred").unlink()
        self.answers, self.tries = False, 0
        vault.at_boot()
        self.assertEqual((self.tries, smb.sealed()), (3, True))
        self.assertIn("not readable from the TPM at this start: smb.cred", self.said[-1])
        vault.at_boot()
        vault.at_boot()
        self.assertEqual((smb.sealed(), smb.plain.is_symlink()), (False, False))
        self.assertTrue((self.dir / "sealed/smb.cred.cred.unreadable").exists())
        vault.at_boot()
        self.assertEqual(sum("NOT readable" in line for line in self.said), 1)

    def test_a_count_of_failed_starts_that_cannot_be_read(self) -> None:
        smb = self.plain("smb.cred", "x\n")
        vault.at_boot()
        (self.dir / "memory/smb.cred").unlink()
        self.answers = False
        fails = self.dir / "sealed/smb.cred.fails"
        for left in (b"\0\0\0\0", b"not a number\n", b""):  # a power cut leaves null bytes
            with self.subTest(left):
                fails.write_bytes(left)
                vault.at_boot()
                self.assertEqual((fails.read_text(), smb.sealed()), ("1\n", True))

    def test_sshd(self) -> None:
        self.assertFalse(vault.sshd_told())
        key = self.plain("ssh_host_ed25519_key", "key\n")
        self.assertTrue(key.keep("key\n"))
        self.assertEqual((vault.sshd_told(), vault.sshd_told()), (True, False))
        self.assertIn(f"HostKey {self.dir / 'memory' / key.name}\n", (self.dir / "sshd.conf").read_text())
        key.forget()
        self.assertEqual((vault.sshd_told(), (self.dir / "sshd.conf").exists()), (True, False))


class Remember(Device):
    def setUp(self) -> None:
        super().setUp()
        self.settings = {"REMEMBER_PASSWORD": "on", "DEFAULT_USER": "anna"}

    def get(self) -> tuple[int, bytes]:
        with mock.patch.object(remember.sys, "stdout", mock.Mock(buffer=io.BytesIO())) as out:
            return remember.get(), out.buffer.getvalue()

    def test_kept_as_typed(self) -> None:
        password = "\tab\ncd\t\n"
        self.assertEqual(remember.store("anna", password), 0)
        self.assertEqual(self.get(), (0, f"anna\t{password}\n".encode()))
        self.assertEqual((remember.store("anna", password), len(self.said)), (0, 1))
        self.assertEqual(remember.main(["forget"]), 0)
        self.assertEqual(self.get(), (1, b""))

    def test_the_default_user_only(self) -> None:
        self.assertEqual((remember.store("bob", "x"), remember.store("anna", "")), (1, 1))
        remember.store("anna", "x")
        for change in ({"DEFAULT_USER": "bob"}, {"REMEMBER_PASSWORD": "off"}):
            with self.subTest(change), mock.patch.dict(self.settings, change):
                self.assertEqual(self.get()[0], 1)

    def test_the_computers_learnt(self) -> None:
        self.assertEqual(
            (remember.learn("pc1", "AA:BB:CC:DD:EE:01"), (self.dir / "wake/pc1").read_text()),
            (0, "aa:bb:cc:dd:ee:01\n"),
        )
        self.assertEqual((remember.learn("../x", "aa:bb:cc:dd:ee:01"), remember.learn("pc1", "zz")), (1, 1))
        with mock.patch.object(remember, "MOST_COMPUTERS", 1):
            self.assertEqual(remember.learn("pc2", "aa:bb:cc:dd:ee:02"), 1)


if __name__ == "__main__":
    unittest.main()
