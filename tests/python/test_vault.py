"""The secrets, with a TPM stood in for (base64), and the password remembered."""

import base64
import io
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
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


class Starts(Device):
    """What a secret looks like after what a device goes through: power cuts, a TPM late or mute, a stray file."""

    def lose_memory(self) -> None:
        for file in (self.dir / "memory").glob("*"):
            file.unlink()

    def test_every_secret_of_the_device_moves_and_the_linked_ones_keep_their_path(self) -> None:
        for name, plain in secret.PLAIN.items():
            plain.parent.mkdir(exist_ok=True)
            plain.write_text(f"{name}\n")
        vault.at_boot()
        for name in ("ssh_host_ed25519_key", "ssh_host_ecdsa_key", "ssh_host_rsa_key", "vpn-wg.key", "rdp-login"):
            self.assertEqual((secret.Secret(name).sealed(), secret.PLAIN[name].exists()), (True, False), name)
        for name in ("smb.cred", "wifi.conf", "eap-client.key"):
            self.assertEqual((secret.PLAIN[name].is_symlink(), secret.PLAIN[name].read_text()), (True, f"{name}\n"))

    def test_a_link_that_points_elsewhere_or_whose_folder_is_gone(self) -> None:
        wifi = secret.Secret("wifi.conf")
        deep = self.dir / "etc/wpa/wifi.conf"
        with mock.patch.dict(secret.PLAIN, {"wifi.conf": deep}):
            self.assertTrue(wifi.keep("psk\n"))
            self.assertEqual(deep.read_text(), "psk\n")
            deep.unlink()
            deep.symlink_to(self.dir / "stale")
            vault.at_boot()
            self.assertEqual(deep.readlink(), self.dir / "memory/wifi.conf")

    def test_the_sealed_file_is_of_root_and_nothing_is_left_of_a_failed_one(self) -> None:
        self.addCleanup(os.umask, os.umask(0o022))
        smb = secret.Secret("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        self.assertEqual((self.dir / "sealed/smb.cred.cred").stat().st_mode & 0o777, 0o600)
        self.broken = True
        self.assertTrue(secret.Secret("eap-password").keep("y\n"))
        self.assertEqual(list((self.dir / "sealed").glob("*.new")), [])

    def test_the_starts_counted_for_an_old_secret_are_not_those_of_the_new_one(self) -> None:
        smb, fails = secret.Secret("smb.cred"), self.dir / "sealed/smb.cred.fails"
        self.assertTrue(smb.keep("x\n"))
        fails.write_text("2\n")
        self.assertTrue(smb.keep("y\n"))
        self.assertFalse(fails.exists())
        fails.write_text("2\n")
        smb.forget()
        self.assertFalse(fails.exists())

    def test_only_starts_in_a_row_give_a_secret_up(self) -> None:
        smb = secret.Secret("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        for answers in (False, False, True, False, False):
            self.lose_memory()
            self.answers = answers
            vault.at_boot()
        self.assertTrue(smb.sealed())

    def test_a_secret_kept_while_the_tpm_is_silent_is_said(self) -> None:
        smb = secret.Secret("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        self.has_tpm = False
        self.assertTrue(smb.keep("y\n"))
        self.assertIn("the TPM did not answer, kept in a root-only file", self.said[-1])
        self.assertEqual((smb.sealed(), smb.plain.read_text()), (False, "y\n"))

    def test_a_tpm_that_cannot_encrypt_is_said_and_the_file_kept(self) -> None:
        with mock.patch.object(secret, "creds", lambda *_, **__: None):
            self.assertTrue(secret.Secret("smb.cred").keep("x\n"))
        self.assertEqual(secret.Secret("smb.cred").plain.read_text(), "x\n")
        self.assertIn("did not give it back correctly", self.said[-1])

    def test_the_new_folder_is_on_the_disk_before_the_plain_file_goes(self) -> None:
        synced: list[Path] = []
        smb = secret.Secret("smb.cred")
        with mock.patch.object(secret.files, "sync", lambda *paths: synced.extend(paths)):
            self.assertTrue(smb.keep("x\n"))
        self.assertIn(self.dir, synced)

    def test_an_empty_file_left_by_a_power_cut_is_no_secret(self) -> None:
        smb = secret.Secret("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        (self.dir / "memory/smb.cred").write_text("")
        self.assertEqual(smb.read(), "x\n")  # out of the TPM again
        (self.dir / "sealed/smb.cred.cred").write_bytes(b"")
        self.assertEqual((smb.sealed(), smb.path()), (False, smb.plain))

    def test_back_in_a_file_no_copy_stays_in_memory_and_forget_leaves_nothing(self) -> None:
        key = secret.Secret("ssh_host_ed25519_key")
        self.assertTrue(key.keep("k\n"))
        self.has_tpm = False
        self.assertTrue(key.keep("k2\n"))
        self.assertEqual((key.read(), (self.dir / "memory" / key.name).exists()), ("k2\n", False))
        self.has_tpm = True
        self.assertTrue(key.keep("k3\n"))
        self.assertTrue(key.forget())  # sealed alone: there was one
        self.assertEqual([p for p in self.dir.rglob("ssh_host_ed25519_key*") if p.is_file()], [])
        self.assertFalse(key.forget())

    def test_failed_starts_count_only_in_a_row(self) -> None:
        smb = secret.Secret("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        waited: list[float] = []
        with mock.patch.object(secret.time, "sleep", waited.append):
            for answers in (False, False, True, False, False):
                self.answers = answers
                self.lose_memory()
                vault.at_boot()
        self.assertEqual(smb.sealed(), True)
        self.assertGreater(sum(waited), 0)  # a TPM busy at power on is given time

    def test_given_up_when_the_link_is_already_gone(self) -> None:
        smb = secret.Secret("smb.cred")
        self.assertTrue(smb.keep("x\n"))
        smb.plain.unlink()
        self.answers = False
        for _ in range(3):
            self.lose_memory()
            (self.dir / "sealed/smb.cred.fails").write_text("2\n")
            vault.at_boot()
        self.assertIn("NOT readable from the TPM: smb.cred", "\n".join(self.said))

    def test_what_the_status_says(self) -> None:
        self.assertEqual(secret.mode(), "tpm (nothing stored yet)")


class TheTpm(unittest.TestCase):
    """systemd-creds and systemd-analyze, stood in for by programs of ours."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        fakes.patch_all(
            self,
            ((secret, "_silent_until", 0.0), (secret, "TPM_LONGEST", 1), (events, "event", lambda _: None)),
        )
        path = mock.patch.dict(os.environ, {"PATH": f"{self.dir}:/usr/bin:/bin"})
        path.start()
        self.addCleanup(path.stop)

    def program(self, name: str, text: str) -> None:
        (self.dir / name).write_text(f"#!/bin/sh\n{text}\n")
        (self.dir / name).chmod(0o700)

    def test_what_it_gives_and_when_it_fails(self) -> None:
        self.program("systemd-creds", '[ "$1" = good ] && cat || { echo half; exit 1; }')
        self.assertEqual(secret.creds("good", data=b"s3cret"), b"s3cret")
        self.assertIsNone(secret.creds("bad", data=b"s3cret"))

    def test_one_that_does_not_answer_is_not_asked_again_for_a_while(self) -> None:
        self.program("systemd-creds", f"echo x >>{self.dir}/asked; exec sleep 30")
        self.assertEqual((secret.creds("a"), secret.creds("b")), (None, None))
        self.assertEqual((self.dir / "asked").read_text(), "x\n")

    def test_without_systemd_creds_or_without_a_tpm_there_is_none(self) -> None:
        self.program("systemd-analyze", "exit 0")
        with mock.patch.object(secret.shutil, "which", lambda _: None):
            self.assertFalse(secret.tpm())
        self.program("systemd-creds", "exit 0")
        self.assertTrue(secret.tpm())
        self.program("systemd-analyze", "exit 1")
        self.assertFalse(secret.tpm())


class Vaulted(Device):
    """The program, as the units and the manager call it."""

    def test_keys_are_made_only_when_there_is_none_and_go_into_the_tpm(self) -> None:
        made: list[tuple[str, ...]] = []

        def keygen(*words: str) -> None:
            made.append(words)
            (self.dir / "plain/ssh_host_rsa_key").write_text("new\n")

        (self.dir / "plain").mkdir()
        with mock.patch.object(vault.shell, "done", keygen):
            self.assertEqual(vault.main(["host-keys"]), 1)
            self.assertEqual(made, [])
            self.assertEqual(vault.main(["host-keys", "create"]), 0)
            self.assertEqual(made, [("ssh-keygen", "-A")])
            self.assertTrue(secret.Secret("ssh_host_rsa_key").sealed())
            self.assertEqual((vault.main(["host-keys", "create"]), len(made)), (1, 1))  # sealed: none is made again

    def test_a_key_in_a_file_stays_one_without_a_tpm(self) -> None:
        (self.dir / "plain").mkdir()
        self.has_tpm = False
        with mock.patch.object(vault.shell, "done", lambda *_: (self.dir / "plain/ssh_host_rsa_key").write_text("k\n")):
            self.assertEqual(vault.main(["host-keys", "create"]), 1)
        self.assertEqual((self.dir / "plain/ssh_host_rsa_key").read_text(), "k\n")

    def test_what_is_no_command(self) -> None:
        with mock.patch.object(vault.sys, "stderr", io.StringIO()) as why:
            for words in ([], ["create"], ["host-keys", "other"], ["boot", "x"]):
                self.assertEqual(vault.main(words), 2, words)
        self.assertIn("usage: vault", why.getvalue())

    def test_boot_moves_the_secrets_and_sshd_is_told_when_asked(self) -> None:
        key = secret.Secret("ssh_host_ed25519_key")
        key.plain.parent.mkdir()
        key.plain.write_text("k\n")
        self.assertEqual(vault.main(["boot"]), 0)
        self.assertEqual((key.sealed(), (self.dir / "memory").stat().st_mode & 0o777), (True, 0o700))
        (self.dir / "sshd.conf").unlink()
        self.assertEqual((vault.main(["host-keys"]), vault.main(["host-keys"])), (0, 1))  # 0: sshd reads it again

    def test_the_folder_in_memory_is_of_root_from_the_start(self) -> None:
        self.addCleanup(os.umask, os.umask(0o022))
        vault.at_boot()
        self.assertEqual((self.dir / "memory").stat().st_mode & 0o777, 0o700)

    def test_the_driver_is_waited_for_only_where_the_firmware_has_a_tpm(self) -> None:
        for table, device, waits in ((True, False, True), (True, True, False), (False, False, False)):
            there = {"/sys/firmware/acpi/tables/TPM2": table, "/dev/tpmrm0": device}
            asked: list[tuple[str, ...]] = []
            real = Path.exists

            def exists(path: Path, there: dict[str, bool] = there, real: Callable = real) -> bool:
                return there.get(str(path), real(path))

            with (
                mock.patch.object(Path, "exists", exists),
                mock.patch.object(vault.shell, "succeeds", lambda *words, asked=asked: asked.append(words) or True),
            ):
                vault.at_boot()
            self.assertEqual(asked, [("udevadm", "wait", "--timeout=10", "/dev/tpmrm0")] if waits else [])

    def test_the_kiosk_is_given_the_tpm_at_boot_only_where_somebody_has_a_key_there(self) -> None:
        for has_key, given in ((False, []), (True, [True])):
            asked: list[bool] = []
            with (
                mock.patch.object(vault.people, "with_key", lambda there=has_key: there),
                mock.patch.object(vault.tpm, "for_the_kiosk", asked.append),
            ):
                vault.at_boot()
            self.assertEqual(asked, given)

    def test_one_that_cannot_be_handled_stops_no_other(self) -> None:
        smb, eap = secret.Secret("smb.cred"), secret.Secret("eap-password")
        smb.plain.mkdir(parents=True)
        (smb.plain / "x").touch()
        (self.dir / "sealed").mkdir()
        (self.dir / "sealed/smb.cred.cred").write_bytes(b"SEALEDeA==")
        eap.plain.write_text("p\n")
        vault.at_boot()
        self.assertTrue(eap.sealed())
        self.assertIn("secret smb.cred: not handled at this start", "\n".join(self.said))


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

    def typed(self, data: bytes) -> int:
        with mock.patch.object(remember.sys, "stdin", mock.Mock(buffer=io.BytesIO(data))):
            return remember.main(["store", "anna"])

    def test_a_password_too_long_is_not_kept_cut(self) -> None:
        self.assertEqual((self.typed(b"x" * 1025), self.get()[0]), (1, 1))
        self.assertIn("longer than 1024 bytes", self.said[-1])
        self.assertEqual((self.typed(b"x" * 1024), len(self.get()[1])), (0, 1030))

    def test_how_many_computers_and_the_codes(self) -> None:
        self.assertEqual(remember.main(["mac", "pc0", "aa:bb:cc:dd:ee:01"]), 0)
        self.assertEqual(remember.learn("pc1", "aa:bb:cc:dd:ee:01"), 0)
        for number in range(2, 256):
            (self.dir / f"wake/pc{number}").touch()
        self.assertEqual(remember.learn("new", "aa:bb:cc:dd:ee:01"), 1)
        self.assertEqual(remember.learn("pc1", "aa:bb:cc:dd:ee:02"), 0)
        with mock.patch("sys.stderr"):
            self.assertEqual(remember.main(["x"]), 2)
        command = [sys.executable, "-m", "otr.remember", "get"]  # nothing kept there
        self.assertEqual(subprocess.run(command, capture_output=True, check=False).returncode, 1)

    def test_what_cannot_be_kept_and_a_computer_known_already(self) -> None:
        with mock.patch.object(secret.Secret, "keep", return_value=False):
            self.assertEqual(remember.store("anna", "x"), 1)
        with mock.patch.object(paths, "STATE", self.dir / "not/yet"):
            self.assertEqual([remember.learn("pc1", "aa:bb:cc:dd:ee:01") for _ in range(2)], [0, 0])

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
