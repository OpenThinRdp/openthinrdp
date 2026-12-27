"""The settings: values, kinds, the rules between them, what the kiosk may save."""

import unittest
from typing import ClassVar
from unittest import mock

import fakes
from otr import files
from otr.settings import central, pin, values
from settings_room import KEY, check, said


class Values(unittest.TestCase):
    def test_addresses(self) -> None:
        self.assertTrue(values.is_ip("192.0.2.1") and values.is_mask("255.255.254.0") and values.is_cidr("10.0.0.0/8"))
        for bad in ("192.0.2", "192.0.2.256", "a", ""):
            self.assertFalse(values.is_ip(bad), bad)
        self.assertFalse(
            values.is_mask("255.0.255.0")
            or values.is_mask("0.0.0.0")
            or values.is_cidr("10.0.0.0")
            or values.is_cidr("10.0.0.0/33")
        )

    def test_an_address_as_ipaddress_takes_it(self) -> None:
        for bad in ("192.000.002.010", "255.255.255.000"):
            self.assertFalse(values.is_ip(bad) or values.is_mask(bad) or values.is_cidr(f"{bad}/24"), bad)

    def test_a_port_is_not_the_end_of_an_ipv6_address(self) -> None:
        self.assertEqual(values.split_port("fd00::1"), ("fd00::1", None))
        self.assertEqual(values.split_port("[fd00::1]:3390"), ("fd00::1", "3390"))
        self.assertEqual(values.split_port("pc1:3390"), ("pc1", "3390"))
        self.assertEqual(values.split_port("pc1:"), ("pc1", ""))

    def test_close_key(self) -> None:
        self.assertEqual(values.close_key("Alt + Ctrl + Q"), "ctrl+alt+q")
        self.assertEqual(values.close_key(" "), "")
        for key in ("f35", "escape", "kp_enter"):
            self.assertEqual(values.close_key(f"ctrl+{key}"), f"ctrl+{key}")
        # a name X does not know ends FreeRDP at its command line: no session at all
        for bad in ("q", "shift+q", "ctrl+", "ctrl++q", "ctrl+alt", "hyper+q", "ctrl+esc", "ctrl+f36", "ctrl+page_up"):
            self.assertIsNone(values.close_key(bad), bad)


class Kinds(unittest.TestCase):
    def test_stored_forms(self) -> None:
        stored = {
            "SSH": ("Sì", "on"),
            "TRANSPORT": ("nonsense", "auto"),
            "USB_MODE": ("Elenco", "list"),
            "DISPLAY_SCALE": ("125 %", "125"),
            "CAMERA_MAX": ("1080p60", "1080p"),
            "SHUTDOWN_SECS": ("007", "7"),
            "IPADDR": ("192.000.002.010", "192.0.2.10"),
            "NETMASK": ("255.255.255.000", "255.255.255.0"),
            "DNS1": ("010.000.000.001", "10.0.0.1"),
            "VPN_ADDRESS": ("10.000.000.002/32", "10.0.0.2/32"),
            "VPN_ROUTES": ("198.051.100.0/24, 10.0.0.0/08", "198.51.100.0/24 10.0.0.0/8"),
            "VPN_DNS": ("010.0.0.1", "10.0.0.1"),
            "CONNECTIONS": (" pc1 ,pc2;pc3 ", "pc1 pc2 pc3"),
            "WAKE_MAC": ("AA-BB-CC-DD-EE-FF", "aa:bb:cc:dd:ee:ff"),
            "POWER_ON_DAYS": ("5,3 1", "135"),
            "HOSTNAME": ("", "thin-1"),
            "UPDATE_TO": ("Ultima", "latest"),
            "DISPLAY_RESOLUTION": ("1920 * 1080", "1920x1080"),
            "SETUP": ("gruppo", "workgroup"),
        }
        c = check({k: given for k, (given, _) in stored.items()})
        self.assertEqual(c.errors, [])
        self.assertEqual({k: c.values[k] for k in stored}, {k: want for k, (_, want) in stored.items()})

    def test_refused(self) -> None:
        for key, value, text in (
            ("SHUTDOWN_SECS", "3601", "BAD_SHUTDOWN"),
            ("SHUTDOWN_SECS", "-1", "BAD_SHUTDOWN"),
            ("TITLE", "a<b", "BAD_TITLE"),
            ("TITLE", "x" * 201, "BAD_TITLE"),
            ("HOSTNAME", "12", "BAD_HOSTNAME"),
            ("POWER_ON_DAYS", "-n", "BAD_DAYS"),
            ("UPDATE_HOURS", "5-5", "BAD_UPDATE_HOURS"),
            ("ANON_STATS", "maybe", "BAD_ANON_STATS"),
            ("BG_TOP", "", "BAD_COLOR"),
            ("WIFI_SSID", "é" * 17, "BAD_SSID"),
            ("TIMEZONE", "../etc/passwd", "BAD_TZ"),
            ("BROKER", "a_b", "BAD_BROKER"),
        ):
            self.assertIn(text, said(check({key: value})), (key, value))

    def test_the_name_of_the_device_given_again_or_empty_is_no_change(self) -> None:
        for given, changed in ((None, False), ("", False), ("thin-1", False), ("thin-2", True)):
            with self.subTest(given):
                self.assertEqual(check({} if given is None else {"HOSTNAME": given}).changed("HOSTNAME"), changed)

    def test_a_language_without_a_file_is_english_and_said(self) -> None:
        c = check({"LANGUAGE": "xx"})
        self.assertEqual((c.errors, c.values["LANGUAGE"], c.lost_language), ([], "en", "xx"))


class Rules(unittest.TestCase):
    STATIC: ClassVar[dict[str, str]] = {
        "NETMODE": "static",
        "IPADDR": "192.0.2.10",
        "NETMASK": "255.255.255.0",
        "GATEWAY": "192.0.2.1",
        "DNS1": "192.0.2.53",
    }

    def test_static_address(self) -> None:
        self.assertEqual(said(check(self.STATIC)), [])
        self.assertEqual(said(check(self.STATIC | {"GATEWAY": "198.51.100.1"})), ["BAD_SUBNET"])
        self.assertEqual(said(check(self.STATIC | {"DNS1": ""})), ["BAD_DNS_STATIC"])

    def test_with_dhcp_a_broken_old_address_is_dropped(self) -> None:
        c = check({"IPADDR": "x", "GATEWAY": "192.0.2.1"})
        self.assertEqual((c.errors, c.values["IPADDR"], c.values["GATEWAY"]), ([], "", "192.0.2.1"))

    def test_wifi_key(self) -> None:
        # the known pair of IEEE 802.11i, H.4
        c = check({"WIFI": "on", "WIFI_SSID": "IEEE", "WIFI_PSK": "password"})
        self.assertEqual(c.wifi_keys[""], "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e")
        self.assertEqual(said(check({"WIFI": "on", "WIFI_SSID": "Office"})), ["BAD_WIFIMISSING"])
        self.assertEqual(said(check({"WIFI": "on", "WIFI_SSID": "Office"}, wifi={"Office": KEY})), [])

    def test_a_wifi_key_lost_with_the_tpm_does_not_refuse_the_rest(self) -> None:
        saved = {"WIFI": "on", "WIFI_SSID": "Office"}
        self.assertTrue(check({"TITLE": "a"}, saved, lenient=True).lost_wifi_key)
        self.assertEqual(said(check({"TITLE": "a"}, saved)), ["BAD_WIFIMISSING"])
        self.assertEqual(said(check({"WIFI_SSID": "Other"}, saved, lenient=True)), ["BAD_WIFIMISSING"])

    def test_the_saved_folder_password_stays_with_its_server(self) -> None:
        saved = {"MGMT_SHARE": r"\\srv\a", "MGMT_USER": "u"}
        self.assertEqual(said(check({"MGMT_SHARE": "//SRV/b"}, saved, from_kiosk=True, folder_password="p")), [])
        self.assertEqual(
            said(check({"MGMT_SHARE": "//evil/a"}, saved, from_kiosk=True, folder_password="p")),
            ["BAD_MGMT_SHARE_NOPASSWORD"],
        )

    def test_a_workgroup_has_a_computer_not_a_broker(self) -> None:
        self.assertEqual(said(check({"SETUP": "workgroup", "BROKER": "a_b"})), ["BAD_PC"])


class Mending(unittest.TestCase):
    def mend(
        self, folder: set[str] | None, given: dict[str, str], saved: dict[str, str]
    ) -> tuple[list[str], list[str]]:
        with mock.patch.object(central, "keys", return_value=folder):
            c = check(given, saved, lenient=True)
            return said(c), c.outdated

    def test_only_what_was_saved_and_is_not_changed(self) -> None:
        saved = {"SHUTDOWN_SECS": "abc"}
        self.assertEqual(self.mend(None, {"TITLE": "a"}, saved), ([], ["SHUTDOWN_SECS"]))
        self.assertEqual(self.mend(None, {"SHUTDOWN_SECS": "xyz"}, saved), (["BAD_SHUTDOWN"], []))

    def test_never_what_the_folder_sets(self) -> None:
        self.assertEqual(self.mend({"SHUTDOWN_SECS"}, {"TITLE": "a"}, {"SHUTDOWN_SECS": "abc"}), ([], []))

    def test_a_static_address_saved_with_zeros_stays_static(self) -> None:
        saved = {"NETMODE": "static", "IPADDR": "192.000.002.010", "NETMASK": "255.255.255.000"}
        saved |= {"GATEWAY": "192.0.2.1", "DNS1": "192.0.2.53"}
        self.assertEqual(self.mend(None, {"TITLE": "a"}, saved), ([], []))

    def test_the_default_takes_its_place(self) -> None:
        with mock.patch.object(central, "keys", return_value=None):
            mended = check({"TITLE": "a"}, {"SHUTDOWN_SECS": "abc"}, lenient=True).mended()
        self.assertEqual((mended.errors, mended.values["SHUTDOWN_SECS"], mended.values["TITLE"]), ([], "10", "a"))


class Pin(fakes.Device):
    """The PIN 1234, on a device of its own."""

    def setUp(self) -> None:
        super().setUp()
        for name in ("OWN", "SITE", "FAILS", "LOCK", "HANDBACK"):
            self.patch(pin, name, self.folder / name)
        pin.OWN.write_text(pin.hashlib.sha256(b"1234").hexdigest())

    def test_five_wrong_ones_then_not_even_the_right_one(self) -> None:
        said = [pin.check(typed, "a test") for typed in ("0", "1", "2", "3", "4", "1234")]
        self.assertEqual(said, [pin.Verdict.WRONG] * 5 + [pin.Verdict.LOCKED])

    def test_the_right_one_starts_the_count_again_none_typed_does_not_count(self) -> None:
        said = [pin.check(typed, "a test") for typed in ("0", "", "1234")]
        self.assertEqual(said, [pin.Verdict.WRONG, pin.Verdict.WRONG, pin.Verdict.RIGHT])
        self.assertFalse(pin.FAILS.exists())

    def test_what_cannot_be_counted_is_not_tried(self) -> None:
        """With a full disk every PIN could be tried."""
        with mock.patch.object(files, "write", side_effect=OSError("disk full")):
            said = {pin.check(typed, "a test") for typed in ("0", "1234")}
        self.assertEqual(said, {pin.Verdict.LOCKED})
        self.assertIn("cannot be counted (disk full)", self.events())

    def test_a_clock_put_back_never_makes_the_lock_longer_than_its_own(self) -> None:
        pin.FAILS.parent.mkdir(parents=True, exist_ok=True)
        pin.FAILS.write_text("5 32000000000 0\n")
        self.assertEqual(pin.check("1234", "a test"), pin.Verdict.LOCKED)
        with mock.patch.object(pin.time, "time", return_value=pin.time.time() + 61):
            self.assertEqual(pin.check("1234", "a test"), pin.Verdict.RIGHT)


if __name__ == "__main__":
    unittest.main()
