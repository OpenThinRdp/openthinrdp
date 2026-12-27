"""What a save writes, says and refuses; what the management folder leaves behind."""

import contextlib
import io
import unittest
from unittest import mock

from otr import conf, files, paths
from otr.settings import central, pin, save
from recorder import keywords
from settings_room import SettingsDevice, check
from settings_save_room import HASH, Saving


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
        done, _lines = self.saved({"TITLE": "a", "SETTINGS_PIN": "1"}, from_kiosk=True)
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
        return conf.parse("\n".join(save.printed(check(given, saved, **keywords(facts)))))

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
            said = out.buffer.getvalue().decode()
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


if __name__ == "__main__":
    unittest.main()
