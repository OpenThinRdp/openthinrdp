"""The Wi-Fi: the search read, the file of wpa_supplicant, a join and each way it can stop."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
import places
from fakes import layers
from net_wifi_room import Kiosk
from otr import conf, files, paths, secret
from otr.net import eap, wifi, wifi_page
from otr.settings import apply, central, pin, save


class Managed(unittest.TestCase):
    """The page on a device with a management folder: its real files, the real check and save."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        (self.dir / "etc").mkdir()
        self.radio: list[bool] = []
        self.kept: list[str] = []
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
                *places.under(
                    self.dir,
                    pin,
                    OWN="etc/settings-pin",
                    SITE="etc/settings-pin-site",
                    FAILS="pin-fails",
                    LOCK="pin.lock",
                    HANDBACK="handback",
                ),
                (save, "LOCK", self.dir / "settings.lock"),
                (apply, "put_to_use", lambda check: []),
                (wifi_page, "LOCK", self.dir / "wifi.lock"),
                (wifi_page, "Device", Kiosk),
                (wifi_page, "started_by_kiosk", lambda: True),
                (wifi_page, "wireless", lambda: ["wlan0"]),
                (wifi_page, "radio", lambda nic, on: self.radio.append(on)),
                (wifi_page, "run", mock.Mock()),
                (wifi_page, "try_key", lambda *a: "ok"),
                (wifi_page, "routable", lambda *a: "192.0.2.9/24"),
                (wifi_page, "prefer", lambda *a: ""),
                (wifi_page, "add", lambda ssid, key: self.kept.append(ssid) or True),
                (wifi_page, "update", mock.Mock()),
                (wifi_page, "known", list),
                (wifi_page, "_step", mock.Mock()),
            ),
        )

    def device(self, settings: str, folder: str, typed_pin: str = "") -> None:
        (self.dir / "conf").write_text(settings)
        (self.dir / "central-common.conf").write_text(folder)
        if typed_pin:
            (self.dir / "etc/settings-pin").write_text(hashlib.sha256(typed_pin.encode()).hexdigest())

    def join(self, ssid: str, typed_pin: str = "") -> str:
        try:
            return wifi_page.connect([ssid, "password1", typed_pin])
        except wifi_page.Ended as result:
            return str(result)

    def test_a_personal_network_leaves_the_settings_of_the_folder_alone(self) -> None:
        office = "WIFI=on\nWIFI_SSID=Office\n"
        self.device(office, office)
        self.assertEqual(self.join("Home"), "added 192.0.2.9")
        self.assertEqual(self.kept, ["Home"])

    def test_the_pin_lets_change_what_the_folder_sets(self) -> None:
        self.device("WIFI=off\n", "WIFI=off\n", "1234")
        self.assertEqual(self.join("Home", "1234"), "ok 192.0.2.9")
        self.assertIn("WIFI=on\n", (self.dir / "local-pending.conf").read_text())

    def test_a_wrong_pin_counts_once_and_stops_nothing(self) -> None:
        self.device("WIFI=off\n", "WIFI=off\n", "1234")
        self.assertEqual(self.join("Home", "9999"), "pin")
        self.assertEqual((self.dir / "pin-fails").read_text().split()[0], "1")
        self.assertEqual(self.radio, [])

    def test_what_the_save_would_refuse_stops_nothing(self) -> None:
        self.device("WIFI=off\n", "WIFI=off\n")
        self.assertTrue(self.join("Home").startswith("saveerror "))
        self.assertEqual(self.radio, [])

    def test_the_wifi_of_before_comes_back_when_keeping_fails(self) -> None:
        office = "WIFI=on\nWIFI_SSID=Office\n"
        self.device(office, office)
        with mock.patch.object(wifi_page, "add", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.join("Home")
        self.assertEqual(self.radio, [False, True])


class NotReadableNow(unittest.TestCase):
    def test_nothing_is_forgotten_and_the_password_is_not_said_missing(self) -> None:
        with (
            mock.patch.object(secret.Secret, "unreadable", lambda _: True),
            mock.patch.object(secret.Secret, "forget") as forget,
            mock.patch.object(secret.Secret, "read", lambda _: None),
            mock.patch.object(eap.files, "read", return_value="ca"),
        ):
            self.assertFalse(wifi.forget_known("x"))
            self.assertEqual(eap.missing(layers(EAP_IDENTITY="a"), "peap"), "password not readable from the TPM")
        forget.assert_not_called()


class OneUpdateAtATime(unittest.TestCase):
    def test_the_second_one_waits_and_else_says_it_wrote_nothing(self) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(wifi, "LOCK", Path(folder, "lock")),
            mock.patch.object(wifi, "LOCK_WAIT", 0),
            mock.patch.object(wifi, "_update", return_value=True) as done,
        ):
            with files.locked(wifi.LOCK, 0):
                self.assertFalse(wifi.update({}))
            self.assertTrue(wifi.update({}))
        done.assert_called_once()


if __name__ == "__main__":
    unittest.main()
