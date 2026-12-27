"""The secrets, with a TPM stood in for (base64), and the password remembered."""

import io
import os
import subprocess
import sys
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import fakes
import places
from otr import events, paths, remember, secret, vault
from vault_room import Device


class TheTpm(unittest.TestCase):
    """systemd-creds and systemd-analyze, stood in for by programs of ours."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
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
