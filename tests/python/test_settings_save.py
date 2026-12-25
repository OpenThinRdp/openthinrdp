"""What a save writes, says and refuses; what the management folder leaves behind."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, files, paths, secret, texts
from otr.settings import apply, central, folder, pin, save
from test_folder import Room
from test_settings import SettingsDevice, check

HASH = f"pbkdf2-sha256:600000:{'a' * 32}:{'b' * 64}"


class Saving(Room):
    """A device with its own settings file, the organization's and the project's."""

    def setUp(self) -> None:
        super().setUp()
        self.failed: list[str] = []
        (self.dir / "central-common.conf").unlink()
        words = mock.patch.object(texts.Texts, "say", lambda _, key, *values: " ".join((key, *values)))
        words.start()
        self.addCleanup(words.stop)
        self.say = texts.Texts("en")

    def saved(self, given: dict[str, str], **facts: object) -> tuple[bool, list[str]]:
        return save.save(given, SettingsDevice(**facts))

    def own(self) -> dict[str, str]:
        return conf.parse(files.read(paths.CONF))


class Stored(Saving):
    def test_only_what_differs_from_the_organization_and_the_project(self) -> None:
        (self.dir / "site").write_text("TITLE=Site\n")
        self.assertEqual(self.saved({"TITLE": "Mine", "SHUTDOWN_SECS": "10", "ANON_STATS": "errors"}), (True, []))
        self.assertEqual(self.own(), {"TITLE": "Mine", "ANON_STATS": "errors"})
        self.assertEqual(self.saved({"TITLE": "Site", "HOSTNAME": "other"}), (True, []))
        self.assertEqual(self.own(), {"ANON_STATS": "errors"})

    def test_a_line_of_the_device_not_given_now_stays(self) -> None:
        self.saved({"TITLE": "Mine"})
        self.saved({"SHUTDOWN_SECS": "20"})
        self.assertEqual(self.own(), {"TITLE": "Mine", "SHUTDOWN_SECS": "20"})

    def test_the_pin_goes_to_its_file_of_root_and_never_to_the_settings(self) -> None:
        self.assertTrue(self.saved({"SETTINGS_PIN_SHA256": HASH})[0])
        self.assertEqual(pin.OWN.read_text(), HASH)
        self.assertNotIn("SETTINGS_PIN", paths.CONF.read_text())
        self.saved({"TITLE": "a"})
        self.assertEqual(pin.OWN.read_text(), HASH)

    def test_what_cannot_be_written_is_said_and_nothing_is_put_to_use(self) -> None:
        with mock.patch.object(files, "write", side_effect=OSError(28, "full")):
            done, lines = self.saved({"TITLE": "a"})
        self.assertEqual((done, self.runs), (False, 0))
        self.assertIn(str(paths.CONF), lines[0])

    def test_what_is_wrong_saves_nothing_and_every_line_says_why(self) -> None:
        done, lines = self.saved({"SHUTDOWN_SECS": "x", "TITLE": "a<b"})
        self.assertEqual((done, len(lines), self.runs), (False, 2, 0))
        self.assertTrue(all(line.startswith("- ") for line in lines))
        done, lines = self.saved({"CONNECTIONS": "a_b"})
        self.assertTrue(lines[0].endswith(" a_b"))
        self.assertFalse(paths.CONF.exists())

    def test_nothing_given_and_no_schema(self) -> None:
        self.assertEqual(save.save(None, SettingsDevice()), (False, [self.say.say("BAD_NODATA")]))
        with mock.patch.object(paths, "SCHEMA", self.dir / "none.schema"):
            self.assertEqual(save.save({}, SettingsDevice()), (False, ["none.schema missing"]))


class Notes(Saving):
    def test_a_program_that_failed_and_a_value_back_to_its_default(self) -> None:
        paths.CONF.write_text("SHUTDOWN_SECS=abc\n")
        self.failed = ["apply"]
        done, lines = save.save({"TITLE": "a"}, SettingsDevice(), heal=True)
        said = [self.say.say("BAD_APPLY", ""), self.say.say("BAD_HEALED", "SHUTDOWN_SECS")]
        self.assertEqual((done, lines), (True, [f"NOTE: {line}" for line in said]))
        self.assertIn("apply failed", self.events())
        self.assertIn("back to the project default: SHUTDOWN_SECS", self.events())
        self.assertEqual(self.own(), {"TITLE": "a"})

    def test_a_saved_value_that_is_wrong_refuses_without_heal(self) -> None:
        paths.CONF.write_text("SHUTDOWN_SECS=abc\n")
        self.assertFalse(self.saved({"TITLE": "a"})[0])

    def test_a_wifi_key_lost_and_a_language_without_a_file(self) -> None:
        paths.CONF.write_text("WIFI=on\nWIFI_SSID=Office\n")
        done, lines = save.save({"LANGUAGE": "xx"}, SettingsDevice(), heal=True)
        self.assertEqual((done, lines), (True, [f"NOTE: {self.say.say('BAD_WIFIKEYLOST', 'Office')}"]))
        self.assertIn("the Wi-Fi key of Office is not readable", self.events())
        self.assertIn("language xx has no file", self.events())


class FromTheKiosk(Saving):
    def test_with_a_folder_the_keys_it_sets_wait_for_the_manager(self) -> None:
        (self.dir / "central-common.conf").write_text("TITLE=site\n")
        right = mock.patch.object(pin, "check", lambda *_: pin.Verdict.RIGHT)
        with right, mock.patch.object(pin, "saved", lambda _: HASH):
            done, lines = self.saved({"TITLE": "mine", "SETTINGS_PIN": "1"}, from_kiosk=True)
        note = f"NOTE: {self.say.say('PENDING_FOR_MANAGER', 'TITLE')}"
        self.assertEqual((done, lines), (True, [note]))
        self.assertEqual(central.PENDING.read_text(), "TITLE=mine\n")
        self.assertIn("kept for the file of this device in the folder: TITLE", self.events())

    def test_without_the_pin_nothing_of_it_is_saved(self) -> None:
        pin.OWN.parent.mkdir(exist_ok=True)
        pin.OWN.write_text(HASH)
        done, lines = self.saved({"TITLE": "a", "SETTINGS_PIN": "1"}, from_kiosk=True)
        self.assertFalse(done)
        self.assertFalse(paths.CONF.exists())
        self.assertEqual(self.runs, 0)

    def test_root_needs_no_pin(self) -> None:
        with mock.patch.object(pin, "check", side_effect=AssertionError):
            self.assertTrue(self.saved({"TITLE": "a"})[0])

    def test_a_check_saves_nothing_and_tells_the_kiosk_nothing(self) -> None:
        with mock.patch.object(pin, "check", lambda *_: pin.Verdict.RIGHT):
            done, lines = save.save({"TITLE": "a"}, SettingsDevice(from_kiosk=True), only_check=True)
        self.assertEqual((done, lines), (True, []))
        done, lines = save.save({"TITLE": "a"}, SettingsDevice(), only_check=True)
        self.assertIn("TITLE=a", lines)
        self.assertEqual((paths.CONF.exists(), self.runs), (False, 0))


class Printed(unittest.TestCase):
    """What the folder is compared with: a secret is never in it, only its hash."""

    def printed(self, given: dict[str, str], saved: dict[str, str] | None = None, **facts: object) -> dict[str, str]:
        return conf.parse("\n".join(save.printed(check(given, saved, **facts))))

    def test_the_secrets_as_a_hash_of_the_new_or_the_one_in_use(self) -> None:
        def sha(value: str) -> str:
            return save.hashlib.sha256(value.encode()).hexdigest()

        typed = {"MGMT_PASSWORD": "m", "EAP_PASSWORD": "e", "WIFI_SSID_2": "n", "WIFI_PSK_2": "password1"}
        lines = self.printed(typed)
        self.assertEqual((lines["MGMT_PASSWORD"], lines["EAP_PASSWORD"]), (sha("m"), sha("e")))
        self.assertEqual(len(lines["WIFI_PSK_2"]), 64)
        kept = self.printed({}, folder_password="m", eap_password="e", wifi={"Office": "k"})
        self.assertEqual((kept["MGMT_PASSWORD"], kept["EAP_PASSWORD"]), (sha("m"), sha("e")))
        self.assertEqual((self.printed({})["MGMT_PASSWORD"], lines["WIFI_PSK"]), ("", ""))
        office = {"WIFI_SSID": "Office"}
        self.assertEqual(self.printed(office, wifi={"Office": "k"})["WIFI_PSK"], sha("k"))
        peap = office | {"WIFI_SECURITY": "peap"}
        self.assertEqual(self.printed(peap, wifi={"Office": "k"})["WIFI_PSK"], "")
        self.assertEqual(self.printed({"WIFI_SSID_3": "x"}, wifi={"x": "k"})["WIFI_PSK_3"], sha("k"))


class Command(Saving):
    def run_it(self, *arguments: str) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO(), "utf-8")) as out:
            code = save.main(list(arguments))
            out.flush()
            said = out.buffer.getvalue().decode()  # type: ignore[attr-defined]
        return code, said

    def test_save_config_sh(self) -> None:
        given = self.dir / "given"
        given.write_text("TITLE=a\n")
        with mock.patch.object(save, "Device", SettingsDevice):
            code, said = self.run_it(str(given), "--print")
            self.assertEqual((code, paths.CONF.exists()), (0, False))
            self.assertIn("TITLE=a\n", said)
            self.assertEqual(self.run_it(str(given)), (0, ""))
            self.assertEqual(self.own(), {"TITLE": "a"})
            given.write_text("SHUTDOWN_SECS=x\n")
            self.assertEqual(self.run_it(str(given))[0], 1)
            paths.CONF.write_text("SHUTDOWN_SECS=x\n")
            given.write_text("TITLE=b\n")
            self.assertEqual(self.run_it(str(given), "--heal")[0], 0)
            self.assertEqual(self.run_it(str(self.dir / "absent")), (1, self.say.say("BAD_NODATA") + "\n"))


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
            made = real(run, given, *more)
            if given and given is not run.folder.given:
                made.refuse("BAD_TITLE")
            return made

        with mock.patch.object(folder.FolderRun, "check", check):
            self.assertRegex(self.common("TITLE=x\n"), "^REJECTED")
        self.assertEqual(self.runs, 0)
        self.assertNotEqual(conf.Layers().get("TITLE"), "x")

    def test_a_secret_is_named_never_shown(self) -> None:
        typed: list[str] = []
        with mock.patch.object(folder.save, "commit", lambda c, _: typed.append(c.given["MGMT_PASSWORD"]) or []):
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


del Room  # its tests run in their own module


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
