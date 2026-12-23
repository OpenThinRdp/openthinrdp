"""The Wi-Fi: the search read, the file of wpa_supplicant, a join and each way it can stop."""

import subprocess
import unittest
from unittest import mock

from otr.net import eap, wifi, wifi_adapter, wifi_page
from otr.net.render import hexed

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


class Device:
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
        blocks, missing = wifi.configuration(lambda k: settings.get(k, ""), keys, Device(**saved), own)
        return [b[0][5:] for b in blocks], missing

    def test_the_networks_in_order_each_once(self) -> None:
        settings = {"WIFI_SSID": "Office", "WIFI_SECURITY": "psk", "WIFI_SSID_2": "Two", "WIFI_SSID_3": "Three"}
        own = [(hexed("Office"), K), (hexed("Phone"), K)]
        self.assertEqual(
            self.names(settings, {"2": K}, own, Office=K), (['"Office"', hexed("Two"), hexed("Phone")], False)
        )

    def test_no_key_of_the_main_network(self) -> None:
        self.assertEqual(self.names({"WIFI_SSID": "Office", "WIFI_SECURITY": "psk"}, {}, []), ([], True))

    def test_enterprise(self) -> None:
        with (
            mock.patch.object(eap, "missing", return_value=""),
            mock.patch.object(eap, "block", return_value=["eap=PEAP"]),
        ):
            blocks, missing = wifi.configuration({"WIFI_SSID": "Corp", "WIFI_SECURITY": "peap"}.get, {}, Device(), [])
        self.assertEqual(
            (blocks, missing), ([['ssid="Corp"', "key_mgmt=WPA-EAP WPA-EAP-SHA256", "ieee80211w=1", "eap=PEAP"]], False)
        )


class Own(unittest.TestCase):
    def test_at_most_ten_the_last_first_forgetting_the_last_removes_the_secret(self) -> None:
        kept: dict[str, str] = {}
        with (
            mock.patch.object(wifi, "store_secret", lambda n, t: kept.update({n: t})),
            mock.patch.object(wifi, "forget_secret", kept.pop),
            mock.patch.object(wifi, "secret_path"),
            mock.patch.object(wifi.files, "read", lambda _: kept.get("wifi-known")),
        ):
            for name in [*"abcdefghijkl", "c"]:
                wifi.add(name, "0" * 64)
            self.assertEqual(wifi.known_names(), [*"clkjihgfed"])
            for name in wifi.known_names():
                wifi.forget_known(name)
        self.assertEqual(kept, {})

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
        layers = mock.Mock(get=lambda k: self.settings.get(k, ""))

        def save(given: dict[str, str], device: object, *, only_check: bool = False) -> str:
            self.done.append(("check " if only_check else "save ") + " ".join(sorted(given)))
            return self.refused

        for patch in (
            mock.patch.object(wifi_page.conf, "Layers", return_value=layers),
            mock.patch.object(wifi_page, "_save", save),
            mock.patch.object(wifi_page, "radio", lambda nic, on: self.done.append("on" if on else "off")),
            mock.patch.object(wifi_page, "run"),
            mock.patch.object(wifi_page, "try_key", lambda *a: self.tried),
            mock.patch.object(wifi_page, "routable", return_value="192.0.2.9/24"),
            mock.patch.object(wifi_page, "prefer", return_value=""),
            mock.patch.object(wifi_page, "add", lambda s, k: self.done.append(f"add {s}")),
            mock.patch.object(wifi_page, "update"),
            mock.patch.object(wifi_page, "known", return_value=[]),
            mock.patch.object(wifi_page, "_central_other", return_value=False),
            mock.patch.object(wifi_page.events, "event"),
            mock.patch.object(wifi_page, "_step"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def join(self, ssid: str, psk: str = "password1") -> str:
        try:
            return wifi_page.join("wlan0", ssid, psk, "", Device())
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


if __name__ == "__main__":
    unittest.main()
