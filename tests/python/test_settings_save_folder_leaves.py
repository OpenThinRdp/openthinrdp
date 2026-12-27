"""What a save writes, says and refuses; what the management folder leaves behind."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, secret
from otr.settings import apply, central, folder, pin
from recorder import noted, positional
from room import Room
from settings_room import check


class FolderLeaves(Room):
    def setUp(self) -> None:
        super().setUp()
        self.failed = []

    def test_what_waits_is_dropped_once_the_manager_has_it(self) -> None:
        central.PENDING.write_text("TITLE=a\nSUPPORT_TEXT=b\n")
        self.common("TITLE=a\n")
        self.assertEqual(central.PENDING.read_text(), "SUPPORT_TEXT=b\n")
        self.assertEqual(central.PENDING.stat().st_mode & 0o777, 0o600)
        self.assertIn("TITLE is now in the file of this device", self.events())
        self.common("TITLE=a\nSUPPORT_TEXT=b\n")
        self.assertFalse(central.PENDING.exists())

    def test_a_refused_file_is_said_once_and_the_status_hides_its_secrets(self) -> None:
        for _ in range(3):
            status = self.common("MGMT_PASSWORD=abc\nDNS1=abc\n")
        self.assertRegex(status, "^REJECTED .*")
        self.assertEqual(self.events().count("central configuration REJECTED"), 1)
        self.assertNotIn("abc", status)
        self.assertRegex(self.common("TITLE=ok\n"), "^applied .*TITLE")
        self.assertFalse(folder.REJECTED.exists())
        self.assertIn("central configuration applied: TITLE", self.events())

    def test_keys_that_do_not_hold_alone_refuse_the_files(self) -> None:
        real = folder.FolderRun.check

        def check(run: folder.FolderRun, given: dict[str, str], *more: object) -> object:
            made = real(run, given, *positional(more))
            if given and given is not run.folder.given:
                made.refuse("BAD_TITLE")
            return made

        with mock.patch.object(folder.FolderRun, "check", check):
            self.assertRegex(self.common("TITLE=x\n"), "^REJECTED")
        self.assertEqual(self.runs, 0)
        self.assertNotEqual(conf.Layers().get("TITLE"), "x")

    def test_a_secret_is_named_never_shown(self) -> None:
        typed: list[str] = []
        with mock.patch.object(folder.save, "commit", lambda c, _: noted(typed, c.given["MGMT_PASSWORD"], [])):
            status = self.common("MGMT_PASSWORD=hunter22\nMGMT_USER=u\nMGMT_SHARE=//s/a\n")
        self.assertEqual(typed, ["hunter22"])  # itself, not what it is compared by
        self.assertNotIn("hunter22", status + self.events())
        self.assertIn("MGMT_PASSWORD(hidden)", self.events())

    def test_a_key_kept_once_released_is_no_longer_kept(self) -> None:
        self.common("WEB_URL=https://web.example.test\nWEB_BUTTON=app\n")
        self.common("WEB_BUTTON=app\n")
        self.assertTrue(folder.KEPT.exists())
        self.common("TITLE=x\n")
        self.assertFalse(folder.KEPT.exists())
        self.assertIn("back to the defaults: WEB_BUTTON WEB_URL", self.events())

    def test_without_a_folder_any_more_its_keys_are_released_and_said(self) -> None:
        self.common("TITLE=x\n")
        (self.dir / "central-common.conf").unlink()
        self.assertRegex(self.apply(), r"^no central configuration \(released: .*TITLE")
        self.assertEqual(self.apply(), "no central configuration\n")

    def test_a_secret_of_three_characters_is_hidden(self) -> None:
        made = folder.Folder(set(), set())
        made.given = {"MGMT_PASSWORD": "abc", "EAP_PASSWORD": "no"}
        self.assertEqual(made.hide("abc and no"), "(hidden) and no")

    def test_a_device_without_a_folder_is_left_alone(self) -> None:
        (self.dir / "central-common.conf").unlink()
        central.PENDING.write_text("TITLE=a\n")
        self.assertEqual(self.apply(), "no central configuration\n")
        self.assertEqual((self.runs, central.PENDING.exists(), folder.MANAGED.exists()), (0, True, False))

    def test_the_old_pin_of_a_settings_file_goes_to_its_file_first(self) -> None:
        with mock.patch.object(pin, "migrate") as migrate:
            self.common("TITLE=x\n")
        migrate.assert_called()


class Account(unittest.TestCase):
    """The file with the account of the management folder."""

    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.file = Path(room.name, "smb.cred")
        fakes.patch_all(
            self,
            (
                (secret, "PLAIN", {name: Path(room.name, name) for name in secret.PLAIN}),
                (secret, "SEALED", Path(room.name, "sealed")),
                (secret, "enabled", lambda: False),
                (apply.wifi, "update", lambda _: True),
            ),
        )

    def test_gone_with_the_account_that_was_set_and_only_then(self) -> None:
        for before, stays in (("admin", False), ("", True)):
            with self.subTest(before=before):
                self.file.write_text("username=a\npassword=b\n")
                self.assertEqual(apply.secrets(check({"MGMT_USER": ""}, {"MGMT_USER": before})), [])
                self.assertEqual(self.file.exists(), stays)

    def test_a_password_not_readable_now_is_not_written_over_with_none(self) -> None:
        with mock.patch.object(secret.Secret, "unreadable", lambda _: True):
            self.assertEqual(apply.secrets(check({}, {"MGMT_USER": "admin"})), ["smb.cred"])
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
