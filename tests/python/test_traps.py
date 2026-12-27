"""What can leave a device without network, without its secrets or out of reach: the small print of the settings, the
secrets and the network, a case each."""

import io
import os
import sys
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import fakes
import places
from otr import apply, events, files, paths, secret, sent, shell, signed, site_key, ssh_keys, vault
from otr.net import vpn
from recorder import noted


def _taking(took: list[str]) -> Callable[[str], str]:
    return lambda sent: noted(took, sent, "ok")


class Room(unittest.TestCase):
    """A folder of its own for the secrets and the events."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.said: list[str] = []
        fakes.patch_all(
            self,
            (
                (secret, "PLAIN", {name: self.dir / "plain" / name for name in secret.PLAIN}),
                (secret, "SEALED", self.dir / "sealed"),
                (secret, "MEMORY", self.dir / "memory"),
                (paths, "STATE", self.dir),
                (events, "event", self.said.append),
            ),
        )


class Secrets(Room):
    def test_the_folder_says_about_the_tpm_as_the_settings_do(self) -> None:
        """Host, group, common in this order, "on" as the schema says it."""
        for copies, want in (
            ({"common": "TPM_SECRETS=disabled\n"}, "off"),
            ({"common": "TPM_SECRETS=on\n", "group": "TPM_SECRETS=off\n"}, "off"),
            ({"group": "TPM_SECRETS=off\n", "host": "TPM_SECRETS=yes\n"}, "on"),
        ):
            with self.subTest(copies):
                for scope in ("common", "group", "host"):
                    (self.dir / f"central-{scope}.conf").write_text(copies.get(scope, ""))
                self.assertEqual(secret.setting(), want)

    def test_the_plain_copy_goes_only_after_the_sealed_one_is_on_the_disk(self) -> None:
        def tpm(action: str, *arguments: str, data: bytes = b"") -> bytes:
            if action == "encrypt":
                Path(arguments[-1]).write_bytes(data)
                return b""
            return Path(arguments[-2]).read_bytes()

        key = secret.Secret("vpn-wg.key")
        key.plain.parent.mkdir()
        key.plain.write_text("OLD")
        synced: list[str] = []
        real_sync, real_unlink = os.fsync, Path.unlink

        def sync(fd: int) -> None:
            synced.append(os.readlink(f"/proc/self/fd/{fd}"))
            real_sync(fd)

        def unlink(path: Path, missing_ok: bool = False) -> None:
            if path == key.plain:
                self.assertIn(str(self.dir / "sealed/vpn-wg.key.cred.new"), synced)
                self.assertIn(str(self.dir / "sealed"), synced)
            real_unlink(path, missing_ok)

        with (
            mock.patch.object(secret, "enabled", return_value=True),
            mock.patch.object(secret, "creds", tpm),
            mock.patch.object(os, "fsync", sync),
            mock.patch.object(Path, "unlink", unlink),
        ):
            self.assertTrue(key.keep("NEW"))
        self.assertFalse(key.plain.exists())

    def test_a_tpm_that_never_answers_is_waited_for_once(self) -> None:
        fake = self.dir / "bin/systemd-creds"
        fake.parent.mkdir()
        fake.write_text("#!/bin/sh\necho x >> $0.ran\nexec sleep 30\n")
        fake.chmod(0o755)
        with (
            mock.patch.dict(os.environ, {"PATH": f"{fake.parent}:{os.environ['PATH']}"}),
            mock.patch.object(secret, "TPM_LONGEST", 1),
            mock.patch.object(secret, "_silent_until", 0.0),
        ):
            began = time.monotonic()
            for _ in range(3):
                self.assertIsNone(secret.creds("decrypt", "x", "-"))
            self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(Path(f"{fake}.ran").read_text(), "x\n")

    def test_one_secret_that_fails_at_a_start_leaves_the_others(self) -> None:
        started: list[str] = []

        def start(one: secret.Secret, _move: bool, _back: bool) -> str:
            started.append(one.name)
            if one.name == "smb.cred":
                raise OSError("disk full")
            return ""

        with (
            mock.patch.object(secret.Secret, "start", start),
            mock.patch.object(secret, "enabled", return_value=False),
            mock.patch.object(paths, "LOG", self.dir),
            mock.patch.object(vault, "sshd_told") as told,
        ):
            vault.at_boot()
        self.assertEqual((started, told.call_count), (list(secret.PLAIN), 1))
        self.assertIn("disk full", " ".join(self.said))


class Families(Room):
    def test_what_cannot_be_read_now_is_not_written_over(self) -> None:
        kept = self.dir / "kept"
        self.assertEqual(files.old(kept), "")
        kept.mkdir()  # there, and no read gets it
        self.assertRaises(OSError, files.old, kept)

    def test_a_number_int_does_not_take_is_none(self) -> None:
        self.assertEqual([files.digits(t) for t in ("12", "\u00b2", "", "-1")], [True, False, False, False])

    def test_a_program_that_has_to_work_and_does_not_is_said(self) -> None:
        self.assertFalse(shell.done("false"))
        self.assertFalse(shell.checked(shell.run("sh", "-c", "echo why >&2; exit 3")))
        self.assertEqual(self.said, ["failed: false", "failed: sh -c echo why >&2; exit 3 (why)"])

    def test_a_form_too_long_is_not_cut(self) -> None:
        with mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(b"x" * (sent.TYPED + 1)))):
            self.assertEqual(sent.typed(), "")


class Programs(unittest.TestCase):
    def test_one_that_hangs_is_given_up(self) -> None:
        done = shell.run("sleep", "10", timeout=0.2)
        self.assertEqual((done.returncode, done.stdout), (shell.TOO_LONG, ""))

    def test_apply_takes_boot_now_or_nothing(self) -> None:
        with mock.patch.object(apply.files, "locked") as locked:
            self.assertEqual(apply.main(["nwo"]), 2)
        self.assertEqual(locked.call_count, 0)


class Sent(Room):
    def test_more_than_the_limit_is_refused_not_cut(self) -> None:
        for body, want, taken in (("x" * 100, "OK=ok", 1), ("x" * 201, "ERROR=", 0)):
            took: list[str] = []
            out = io.StringIO()
            stdin = mock.Mock(buffer=io.BytesIO(body.encode()))
            with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", out):
                vpn.receive(_taking(took), 200)
            self.assertIn(want, out.getvalue())
            self.assertEqual(len(took), taken)

    def test_one_public_key_of_the_site_at_a_time(self) -> None:
        sent = b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n"
        with mock.patch.object(signed, "openpgp_fingerprints", return_value=["AA", "BB"]):
            self.assertRaisesRegex(Exception, "more than one public key", site_key._openpgp, sent)

    def test_every_kind_of_key_ssh_takes(self) -> None:
        line = "sk-ecdsa-sha2-nistp256@openssh.com AAAA someone"
        self.assertEqual(ssh_keys.well_formed(f"{line}\n".encode()), [line])

    def test_the_site_key_takes_no_command_that_only_looks_like_show(self) -> None:
        with mock.patch.object(signed, "site"), mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(site_key.main(["show-anything"]), 2)


if __name__ == "__main__":
    unittest.main()
