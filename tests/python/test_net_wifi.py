"""The Wi-Fi: the search read, the file of wpa_supplicant, a join and each way it can stop."""

import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import fakes
from fakes import layers
from otr import conf, files, paths, secret
from otr.net import eap, wifi, wifi_adapter, wifi_page
from otr.net.render import hexed
from otr.settings import apply, central, pin, save
from otr.settings import device as settings_device

SCAN = """BSS 00:11:22:33:44:55(on wlan0)
\tsignal: -70.00 dBm
\tSSID: Office
\tRSN:\t * Version: 1
BSS 00:11:22:33:44:56(on wlan0)
\tsignal: -52.00 dBm
\tSSID: Office
\tRSN:\t * Version: 1
BSS 00:11:22:33:44:57(on wlan0)
\tsignal: -60.00 dBm
\tSSID: Corp
\tRSN:\t * Version: 1
\t\t * Authentication suites: IEEE 802.1X
BSS 00:11:22:33:44:58(on wlan0)
\tsignal: -80.00 dBm
\tcapability: ESS Privacy
\tSSID: Old
BSS 00:11:22:33:44:59(on wlan0)
\tsignal: -40.00 dBm
\tSSID: \\x00\\x00
"""
K = "ab" * 32


class WifiKeys:
    def __init__(self, **keys: str) -> None:
        self.keys, self.from_kiosk = keys, False

    def wifi_key(self, network: str) -> str:
        return self.keys.get(network.replace(" ", "_"), "")


class Scan(unittest.TestCase):
    def test_a_name_with_accents_as_it_is_written(self) -> None:
        for said, name in ((r"Caff\xc3\xa8 2", "Caff\u00e8 2"), (r"a\x5cb", "a\\b"), (r"x\x09y", r"x\x09y")):
            with self.subTest(said):
                text = f"BSS 00:11:22:33:44:55(on wlan0)\n\tsignal: -50.00 dBm\n\tSSID: {said}\n"
                self.assertEqual(wifi_adapter.parse_scan(text), [(-50, "open", name)])

    def test_strongest_first_one_line_per_name(self) -> None:
        self.assertEqual(
            wifi_adapter.parse_scan(SCAN), [(-52, "psk", "Office"), (-60, "eap", "Corp"), (-80, "wep", "Old")]
        )


class Configuration(unittest.TestCase):
    def names(
        self, settings: dict[str, str], keys: dict[str, str], own: list[tuple[str, str]], **saved: str
    ) -> tuple[list[str], bool]:
        blocks, missing = wifi.configuration(layers(**settings), keys, WifiKeys(**saved), own)
        return [b[0][5:] for b in blocks], missing

    def test_the_networks_in_order_each_once(self) -> None:
        settings = {"WIFI_SSID": "Office", "WIFI_SECURITY": "psk", "WIFI_SSID_2": "Two", "WIFI_SSID_3": "Three"}
        own = [(hexed("Office"), K), (hexed("Phone"), K)]
        self.assertEqual(
            self.names(settings, {"_2": K}, own, Office=K), ([hexed("Office"), hexed("Two"), hexed("Phone")], False)
        )

    def test_no_key_of_the_main_network(self) -> None:
        self.assertEqual(self.names({"WIFI_SSID": "Office", "WIFI_SECURITY": "psk"}, {}, []), ([], True))

    def test_enterprise(self) -> None:
        with (
            mock.patch.object(eap, "missing", return_value=""),
            mock.patch.object(eap, "block", return_value=["eap=PEAP"]),
        ):
            blocks, missing = wifi.configuration(layers(WIFI_SSID="Corp", WIFI_SECURITY="peap"), {}, WifiKeys(), [])
        corp = [f"ssid={hexed('Corp')}", "key_mgmt=WPA-EAP WPA-EAP-SHA256", "ieee80211w=1", "eap=PEAP"]
        self.assertEqual((blocks, missing), ([corp], False))


class Own(unittest.TestCase):
    def test_at_most_ten_the_last_first_forgetting_the_last_removes_the_secret(self) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(secret.PLAIN, {"wifi-known": Path(folder, "known")}),
            mock.patch.object(secret, "enabled", return_value=False),
        ):
            for name in [*"abcdefghijkl", "c"]:
                wifi.add(name, "0" * 64)
            self.assertEqual(wifi.known_names(), [*"clkjihgfed"])
            for name in wifi.known_names():
                wifi.forget_known(name)
            self.assertEqual(os.listdir(folder), [])

    def test_a_tpm_that_does_not_answer_loses_no_network(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            for name in ("wifi-known", "wifi.conf"):
                Path(folder, f"{name}.cred").write_bytes(b"OLD")

            def tpm(action: str, *arguments: str, data: bytes = b"") -> bytes | None:
                if action == "encrypt":
                    Path(arguments[-1]).write_bytes(data)
                    return b""
                file = Path(arguments[-2])
                return file.read_bytes() if file.suffix == ".new" else None

            settings = layers(WIFI_SSID="Office")
            with (
                mock.patch.object(secret, "SEALED", Path(folder)),
                mock.patch.object(secret, "MEMORY", Path(folder, "memory")),
                mock.patch.dict(secret.PLAIN, {n: Path(folder, n) for n in ("wifi-known", "wifi.conf")}),
                mock.patch.object(secret, "enabled", return_value=True),
                mock.patch.object(secret, "creds", tpm),
                mock.patch.object(wifi.conf, "Layers", return_value=settings),
                mock.patch.object(wifi, "wireless", return_value=[]),
            ):
                self.assertFalse(wifi.add("Guest", "0" * 64))
                self.assertFalse(wifi.update({}, force=True))
            for name in ("wifi-known", "wifi.conf"):
                self.assertEqual(Path(folder, f"{name}.cred").read_bytes(), b"OLD", name)

    def test_a_search_that_fails_five_times_says_so(self) -> None:
        busy = subprocess.CompletedProcess([], 240, "", "busy")
        with (
            mock.patch.object(wifi_adapter, "run", return_value=busy),
            mock.patch.object(wifi_adapter.time, "sleep"),
            mock.patch.object(wifi_adapter.events, "event") as said,
        ):
            self.assertEqual(wifi_adapter.scan("wlan0"), 3)
        self.assertIn("failed 5 times: busy", said.call_args[0][0])


class Join(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = {"WIFI": "on", "WIFI_SSID": "Office"}
        self.done: list[str] = []
        self.refused = ""
        self.tried = "ok"

        settings = layers()
        settings.layers = [self.settings]  # what a test changes later counts

        def save(given: dict[str, str], device: object, *, only_check: bool = False) -> str:
            self.done.append(("check " if only_check else "save ") + " ".join(sorted(given)))
            return self.refused

        fakes.patch_all(
            self,
            (
                (wifi_page.conf, "Layers", mock.Mock(return_value=settings)),
                (wifi_page, "_save", save),
                (wifi_page, "radio", lambda nic, on: self.done.append("on" if on else "off")),
                (wifi_page, "run", mock.Mock()),
                (wifi_page, "try_key", lambda *a: self.tried),
                (wifi_page, "routable", mock.Mock(return_value="192.0.2.9/24")),
                (wifi_page, "prefer", mock.Mock(return_value="")),
                (wifi_page, "add", lambda s, k: self.done.append(f"add {s}") or True),
                (wifi_page, "update", mock.Mock()),
                (wifi_page, "known", mock.Mock(return_value=[])),
                (wifi_page, "_central_other", mock.Mock(return_value=False)),
                (wifi_page.events, "event", mock.Mock()),
                (wifi_page, "_step", mock.Mock()),
            ),
        )

    def join(self, ssid: str, psk: str = "password1") -> str:
        try:
            return wifi_page.join("wlan0", ssid, psk, "", WifiKeys())
        except wifi_page.Ended as result:
            return str(result)

    def test_a_wrong_password_brings_the_wifi_of_before_back(self) -> None:
        self.tried = "wrongkey"
        self.assertEqual(self.join("Office"), "wrongkey")
        self.assertEqual(self.done[1:], ["off", "on"])

    def test_settings_that_would_be_refused_stop_nothing(self) -> None:
        self.refused = "- no"
        self.assertEqual(self.join("Office"), "saveerror - no")
        self.assertNotIn("off", self.done)

    def test_the_main_network(self) -> None:
        self.assertEqual(self.join("Office"), "ok 192.0.2.9")
        self.assertEqual(self.done[2], "save WIFI WIFI_PSK WIFI_SECURITY WIFI_SSID")

    def test_one_more_network_leaves_the_settings(self) -> None:
        self.assertEqual(self.join("Phone"), "added 192.0.2.9")
        self.assertIn("add Phone", self.done)
        self.assertFalse([d for d in self.done if d.startswith("save")])

    def test_another_network_of_the_settings_gets_its_key(self) -> None:
        self.settings["WIFI_SSID_3"] = "Branch"
        self.assertEqual(self.join("Branch"), "ok 192.0.2.9")
        self.assertEqual(self.done[2], "save WIFI_PSK_3")

    def test_names_and_passwords_that_cannot_be(self) -> None:
        for ssid, psk in (("", "password1"), ("x" * 33, "password1"), ("Office", "short"), ("Office", "p" * 64)):
            with self.subTest(ssid=ssid, psk=psk):
                self.assertEqual(self.join(ssid, psk), "invalid")


class Kiosk(settings_device.Device):
    """The real device of the settings, with the programs a test computer may lack."""

    has_wpa = True
    browsers: ClassVar[list[str]] = ["chromium"]

    def wifi_key(self, network: str) -> str:
        return ""


class Managed(unittest.TestCase):
    """The page on a device with a management folder: its real files, the real check and save."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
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
                (pin, "OWN", self.dir / "etc/settings-pin"),
                (pin, "SITE", self.dir / "etc/settings-pin-site"),
                (pin, "FAILS", self.dir / "pin-fails"),
                (pin, "LOCK", self.dir / "pin.lock"),
                (pin, "HANDBACK", self.dir / "handback"),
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
