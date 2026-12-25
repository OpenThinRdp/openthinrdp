"""The settings of the management folder put to use when a program or a secret fails."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, files, paths
from otr.daemon import fields
from otr.settings import apply, central, folder, pin, save
from test_settings import SettingsDevice


class Room(unittest.TestCase):
    """A device of its own that follows a folder."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.failed = ["apply"]
        self.runs = 0
        layers = (self.dir / "conf", self.dir / "site", paths.HOME / "defaults.conf")
        fakes.patch_all(
            self,
            (
                (conf.Layers.__init__, "__defaults__", (layers,)),
                (paths, "CONF", self.dir / "conf"),
                (paths, "STATE", self.dir),
                (paths, "ETC", self.dir / "etc"),
                (paths, "EVENTS", self.dir / "events"),
                (central, "PENDING", self.dir / "local-pending.conf"),
                (pin, "OWN", self.dir / "etc/settings-pin"),
                (pin, "SITE", self.dir / "etc/settings-pin-site"),
                (save, "LOCK", self.dir / "settings.lock"),
                (folder, "STATUS", self.dir / "central-status"),
                (folder, "MANAGED", self.dir / "central-managed"),
                (folder, "REJECTED", self.dir / "central-rejected"),
                (folder, "KEPT", self.dir / "central-release-failed"),
                (folder, "NOT_APPLIED", self.dir / "central-not-applied"),
                (apply, "put_to_use", self.put_to_use),
            ),
        )
        (self.dir / "central-common.conf").write_text("NTP=ntp.example.test\n")

    def put_to_use(self, check: object) -> list[str]:
        self.runs += 1
        return self.failed

    def apply(self) -> str:
        folder.main()
        return (self.dir / "central-status").read_text()

    def events(self) -> str:
        return (self.dir / "events").read_text()

    def common(self, text: str) -> str:
        (self.dir / "central-common.conf").write_text(text)
        return self.apply()

    def managed(self) -> list[str]:
        return (self.dir / "central-managed").read_text().split()


class NotApplied(Room):
    def test_said_once_tried_again_until_it_is_in_use(self) -> None:
        for _ in range(3):
            self.assertRegex(self.apply(), "^NOT ALL APPLIED .*apply failed")
        self.assertEqual(self.runs, 3)
        self.assertEqual(self.events().count("not all of it is in use: apply failed"), 1)
        self.failed = []
        self.assertRegex(self.apply(), "^in line")
        self.assertIn("all of it is in use now", self.events())
        self.apply()
        self.assertEqual(self.runs, 4)

    def test_left_alone_while_a_save_is_going(self) -> None:
        with files.locked(save.LOCK, 0), mock.patch.object(save, "LOCK_WAIT", 0):
            self.assertEqual(folder.main(), 0)
        self.assertFalse(folder.STATUS.exists())
        self.assertIn("a save is still going", self.events())

    def test_tried_again_after_the_folder_let_the_keys_go(self) -> None:
        self.apply()
        (self.dir / "central-common.conf").unlink()
        self.assertRegex(self.apply(), "^NOT ALL APPLIED")
        self.failed = []
        self.assertRegex(self.apply(), "^no central configuration")


class Refused(Room):
    def setUp(self) -> None:
        super().setUp()
        self.failed = []

    def test_a_refused_file_takes_nothing_away(self) -> None:
        self.common("BROKER=rdp.example.test\nDOMAIN=example.test\nTITLE=Room\n")
        self.assertRegex(self.common("DNS1=not-an-address\n"), "^REJECTED")
        self.assertEqual([conf.Layers().get(k) for k in ("BROKER", "TITLE")], ["rdp.example.test", "Room"])
        self.assertEqual(self.managed(), ["BROKER", "DOMAIN", "TITLE"])

    def test_keys_let_go_and_new_ones_in_one_save(self) -> None:
        self.common("BROKER=rdp.example.test\nTITLE=Room\n")
        self.runs = 0
        self.assertRegex(self.common("TITLE=Other\n"), "^in line|^applied")
        self.assertEqual([conf.Layers().get(k) for k in ("BROKER", "TITLE")], ["", "Other"])
        self.assertEqual((self.runs, self.managed()), (1, ["TITLE"]))

    def test_a_key_the_rest_needs_stays(self) -> None:
        self.common("WEB_URL=https://web.example.test\nWEB_BUTTON=app\n")
        self.assertRegex(self.common("WEB_BUTTON=app\nTITLE=Other\n"), "^applied")
        self.assertEqual(conf.Layers().get("WEB_URL"), "https://web.example.test")
        self.assertIn("NOT released", self.events())
        self.assertIn("WEB_URL", self.managed())


class Pending(Room):
    """What was changed at the device with its PIN, waiting for the manager."""

    def setUp(self) -> None:
        super().setUp()
        self.failed = []

    def test_a_value_is_one_line_whatever_it_holds(self) -> None:
        for separator in "\u2028\u2029\x85\x0b\x0c\x1c\x1d\x1e":
            with self.subTest(hex(ord(separator))):
                central.keep_pending({"TITLE": f"a{separator}SSH=on{separator}SCRIPT_START=evil"})
                central.keep_pending({"SUPPORT_TEXT": "y"})
                self.apply()
                self.assertNotEqual(conf.Layers().get("SSH"), "on")
                self.assertEqual(conf.Layers().get("SCRIPT_START"), "")

    def test_what_the_device_may_not_change_is_not_taken_from_it(self) -> None:
        central.PENDING.write_text("SSH=on\nMGMT_SHARE=//evil.example.test/s\nSCRIPT_START=evil\nTITLE=ok\n")
        self.apply()
        got = [conf.Layers().get(k) for k in ("SSH", "MGMT_SHARE", "SCRIPT_START", "TITLE")]
        self.assertEqual(got[1:], ["", "", "ok"])
        self.assertNotEqual(got[0], "on")
        self.assertEqual(central.PENDING.read_text(), "TITLE=ok\n")
        self.assertRegex(self.events(), "NOT applied.*MGMT_SHARE SCRIPT_START SSH")

    def test_the_kiosk_sends_no_control_character(self) -> None:
        for bad in "\u2028\u2029\x85\x0b\x0c\x1c\t\x7f":
            with self.subTest(hex(ord(bad))):
                self.assertFalse(fields.settings({"TITLE": f"a{bad}SSH=on"}))
                self.assertFalse(fields.LINE(f"a{bad}b"))
        self.assertTrue(fields.settings({"TITLE": "Caff\u00e8 \u00a0 2"}))


class SecretsNotGiven(Room):
    """A secret the folder does not give is the device's own business, whatever else the folder changes."""

    def put_to_use(self, check: object) -> list[str]:
        self.given = check.given
        return []

    BEFORE = "WIFI=on\nWIFI_SSID=office\nWIFI_SSID_2=a2\nWIFI_SSID_3=a3\nWIFI_SSID_4=a4\nMGMT_USER=admin\n"
    SENT = {"WIFI_SSID": "guest", "WIFI_SSID_2": "b2", "WIFI_SSID_3": "b3", "WIFI_SSID_4": "b4"}

    def test_one_at_a_time_never_an_error_and_the_rest_applied(self) -> None:
        keys = {name: f"{n:02}" * 32 for n, name in enumerate(("office", "a2", "a3", "a4", *self.SENT.values()))}
        device = SettingsDevice(wifi=keys, folder_password="kept", eap_password="kept")
        fakes.patch_all(self, [(folder, "Device", lambda: device)])
        for missing in folder.SECRETS:
            with self.subTest(missing):
                (self.dir / "conf").write_text(self.BEFORE)
                given = self.SENT | {name: "password-1" for name in folder.SECRETS if name != missing}
                status = self.common("".join(f"{k}={v}\n" for k, v in given.items()))
                self.assertRegex(status, "^applied .*WIFI_SSID")
                self.assertNotIn(missing, self.given)
                self.assertEqual(conf.parse((self.dir / "conf").read_text())["WIFI_SSID"], "guest")


class Stopped(Room):
    def test_a_round_that_did_not_end_is_never_left_as_applied(self) -> None:
        (self.dir / "central-status").write_text("applied before\n")
        with mock.patch.object(save, "commit", side_effect=KeyError("secret-word")):
            self.assertRaises(KeyError, folder.main)
        status = (self.dir / "central-status").read_text()
        self.assertRegex(status, "^NOT ALL APPLIED .*KeyError")
        self.assertNotIn("secret-word", status)

    def test_the_account_of_the_folder_is_never_released(self) -> None:
        self.failed = []
        (self.dir / "conf").write_text("MGMT_USER=admin\n")
        (self.dir / "central-managed").write_text("MGMT_USER\n")
        self.apply()
        self.assertEqual(conf.parse((self.dir / "conf").read_text()).get("MGMT_USER"), "admin")


if __name__ == "__main__":
    unittest.main()
