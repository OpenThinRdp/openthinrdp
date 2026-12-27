"""Every kind of value and every rule between settings: what is taken, in which form, and what is said otherwise."""

import os
import pwd
import unittest
from unittest import mock

import fakes
from otr import paths, secret
from otr.settings import central, checked, device, kinds, netkinds, pin, rules, values
from otr.settings.check import Check
from settings_room import SCHEMA, SettingsDevice, check, layers, said
from settings_rules_room import REFUSED, STATIC, TAKEN


class Kinds(unittest.TestCase):
    def test_no_setting_of_the_schema_is_left_without_its_check(self) -> None:
        for key, setting in SCHEMA.settings.items():
            self.assertTrue(setting.kind in kinds.KINDS or setting.kind in SCHEMA.patterns, key)
        self.assertEqual(netkinds.each(netkinds.is_name)(SCHEMA, SCHEMA.settings["NTP"], "a a_b")[0], "a a_b")
        self.assertEqual(checked.message(SCHEMA.settings["TITLE"]), "BAD_TITLE")
        self.assertEqual(len(set(rules.RULES)), 8)

    def test_refused_with_its_text(self) -> None:
        for key, (bad, text) in REFUSED.items():
            for value in bad:
                with self.subTest(key=key, value=value):
                    self.assertIn(text, said(check({key: value})))

    def test_taken_in_its_stored_form(self) -> None:
        for key, cases in TAKEN.items():
            for typed, stored in cases:
                with self.subTest(key=key, typed=typed):
                    c = check({key: typed})
                    wrong = [w.problem for w in c._wrong if key in w.keys]
                    self.assertEqual((c.values[key], wrong), (stored, []))


class Rules(unittest.TestCase):
    def test_what_one_setting_asks_of_another(self) -> None:
        wifi = {"WIFI": "on", "WIFI_SSID": "Office", "WIFI_PSK": "password1"}
        for given, expected in (
            (STATIC, []),
            (STATIC | {"IPADDR": "x"}, ["BAD_IP"]),
            (STATIC | {"IPADDR": "198.51.100.10"}, ["BAD_SUBNET"]),
            ({"ANON_STATS": "perhaps"}, ["BAD_ANON_STATS"]),
            (STATIC | {"NETMASK": "255.0.255.0"}, ["BAD_NETMASK"]),
            (STATIC | {"GATEWAY": "x"}, ["BAD_GATEWAY"]),
            (STATIC | {"DNS1": "x"}, ["BAD_DNS_STATIC"]),
            (STATIC | {"DNS2": "x"}, ["BAD_DNS2"]),
            (STATIC | {"DNS2": "192.0.2.54"}, []),
            ({"DNS1": "x"}, ["BAD_DNS1"]),
            ({"DNS1": "192.0.2.53", "DNS2": ""}, []),
            (wifi, []),
            ({"WIFI": "on", "WIFI_SSID": ""}, ["BAD_SSID", "BAD_WIFIMISSING"]),
            ({"WIFI_PSK": "password1"}, ["BAD_WIFINOSSID"]),
            ({"WIFI_SSID": "Office", "WIFI_PSK": "short"}, ["BAD_WIFIPSK"]),
            ({"WIFI_SSID_2": "Other"}, ["BAD_WIFIMISSING"]),
            ({"WIFI_SSID_3": "Other", "WIFI_PSK_3": "password1"}, []),
            ({"WIFI_SSID_4": "Other"}, ["BAD_WIFIMISSING"]),
            ({"WIFI_SSID_3": "Other"}, ["BAD_WIFIMISSING"]),
            ({"WIFI": "on", "WIFI_SSID": "Office", "WIFI_SECURITY": "peap"}, []),
            ({"EAP_PASSWORD": "x" * 256}, []),
            ({"EAP_PASSWORD": "é" * 129}, ["BAD_EAP_PASSWORD"]),
            ({"MGMT_PASSWORD": "x" * 256, "MGMT_USER": "u"}, []),
            ({"MGMT_PASSWORD": "x" * 257, "MGMT_USER": "u"}, ["BAD_MGMT_PASSWORD"]),
            ({"MGMT_PASSWORD": "p"}, ["BAD_MGMT_NOUSER"]),
            ({"MGMT_USER": "u"}, ["BAD_MGMT_NOPASSWORD"]),
            ({"UPDATE_FROM": "share"}, ["BAD_UPDATE_SHARE"]),
            ({"UPDATE_FROM": "share", "MGMT_SHARE": "//srv/a"}, []),
            ({"WEB_BUTTON": "app"}, ["BAD_WEBURL_NEEDED"]),
            ({"WEB_BUTTON": "browser"}, ["BAD_WEBURL_NEEDED"]),
            ({"WEB_BUTTON": "app", "WEB_URL": "http://x"}, []),
            ({"WEB_BUTTON": "kiosk"}, ["BAD_KIOSKURL_NEEDED"]),
            ({"WEB_BUTTON": "kiosk", "KIOSK_URL": "http://x"}, []),
            ({"BROWSER": "firefox"}, ["BAD_BROWSER_ARCH"]),
            ({"ANON_STATS": "off"}, []),
            ({"ANON_STATS": ""}, []),
        ):
            with self.subTest(given):
                self.assertEqual(said(check(given)), expected)

    def test_without_wpa_no_wifi_and_no_802_1x(self) -> None:
        for given, expected in (
            ({"WIFI": "on", "WIFI_SSID": "a", "WIFI_PSK": "password1"}, ["BAD_NOWPA"]),
            ({"DOT1X": "peap"}, ["BAD_NOWPA_8021X"]),
            ({"DOT1X": "tls"}, ["BAD_NOWPA_8021X"]),
            ({"WIFI": "on", "WIFI_SSID": "a", "WIFI_SECURITY": "peap"}, ["BAD_NOWPA", "BAD_NOWPA_8021X"]),
            ({}, []),
        ):
            with self.subTest(given):
                self.assertEqual(said(check(given, has_wpa=False)), expected)

    def test_what_is_said_of_it(self) -> None:
        quoted = 'a"b'
        cases = (({"BG_TOP": "red"}, "BG_TOP"), ({"WIFI_SSID": quoted}, ""), ({"WIFI_SSID_2": quoted}, quoted))
        for given, detail in cases:
            with self.subTest(given):
                self.assertEqual(check(given).errors[0][1], detail)

    def test_with_dhcp_what_is_no_address_is_dropped(self) -> None:
        made = check({"IPADDR": "x", "NETMASK": "y", "GATEWAY": "z"})
        self.assertEqual([made.values[key] for key in ("IPADDR", "NETMASK", "GATEWAY")], ["", "", ""])
        typed_before = {key: STATIC[key] for key in ("IPADDR", "NETMASK", "GATEWAY")}
        made = check(typed_before)
        self.assertEqual({key: made.values[key] for key in typed_before}, typed_before)

    def test_a_language_with_a_file_is_taken(self) -> None:
        with mock.patch.object(kinds.texts, "file_of", lambda language: language == "it"):
            made = check({"LANGUAGE": "IT"})
        self.assertEqual((made.values["LANGUAGE"], made.lost_language), ("it", ""))

    def test_english_typed_is_no_language_lost(self) -> None:
        self.assertEqual(check({"LANGUAGE": "en"}).lost_language, "")

    def test_the_computer_of_a_workgroup_is_named_as_one(self) -> None:
        self.assertEqual(said(check({"BROKER": "a_b"}, {"BROKER": "pc1"})), ["BAD_PC"])
        self.assertEqual(said(check({"BROKER": "a_b", "SETUP": "domain"}, {"BROKER": "pc1"})), ["BAD_BROKER"])

    def test_a_key_lost_with_the_tpm_refuses_a_change_of_the_network(self) -> None:
        saved = {"WIFI": "on", "WIFI_SSID": "Office"}
        kept = check({}, saved, lenient=True)  # nothing of the network touched: the rest is saved
        self.assertEqual((said(kept), kept.lost_wifi_key), ([], True))
        off = {"WIFI_SSID": "Office"}
        self.assertIn("BAD_WIFIMISSING", said(check({"WIFI": "on"}, off, lenient=True)))
        for change in ({"WIFI_SSID": "Other"}, {"WIFI": "on", "WIFI_SECURITY": "psk", "WIFI_SSID": "Z"}):
            with self.subTest(change):
                self.assertIn("BAD_WIFIMISSING", said(check(change, saved, lenient=True)))
        changed = check({"WIFI_SECURITY": "psk"}, saved | {"WIFI_SECURITY": "peap"}, lenient=True)
        self.assertIn("BAD_WIFIMISSING", said(changed))

    def test_a_network_saved_without_a_key_is_no_news(self) -> None:
        self.assertEqual(said(check({"TITLE": "a"}, {"WIFI_SSID_2": "Other"})), [])

    def test_a_folder_password_saved_and_not_typed_stays_with_its_server(self) -> None:
        saved = {"MGMT_SHARE": r"\\srv\a", "MGMT_USER": "u"}
        moved = {"MGMT_SHARE": "//other/a"}
        for given, facts, expected in (
            (moved, {"from_kiosk": True, "folder_password": "p"}, ["BAD_MGMT_SHARE_NOPASSWORD"]),
            (moved, {"from_kiosk": False, "folder_password": "p"}, []),
            (moved | {"MGMT_PASSWORD": "q"}, {"from_kiosk": True, "folder_password": "p"}, []),
            (moved, {"from_kiosk": True}, ["BAD_MGMT_NOPASSWORD"]),
            ({"MGMT_SHARE": ""}, {"from_kiosk": True, "folder_password": "p"}, []),
        ):
            with self.subTest(given=given, facts=facts):
                self.assertEqual(said(check(given, saved, **facts)), expected)

    def test_the_first_format_of_the_pin_only_where_it_is_already(self) -> None:
        old = "a" * 64
        self.assertEqual(said(check({"SETTINGS_PIN_SHA256": old})), ["BAD_PIN"])
        saved = {"SETTINGS_PIN_SHA256": old}
        for given, expected in (({"TITLE": "a"}, []), ({"SETTINGS_PIN_SHA256": "b" * 64}, ["BAD_PIN"])):
            with mock.patch.object(pin, "saved", return_value=old):
                c = Check(given, layers(saved), SCHEMA, SettingsDevice(), lenient=False)
                self.assertEqual(said(c), expected)


class Values(unittest.TestCase):
    def test_keys_that_close_the_session(self) -> None:
        for typed, stored in (
            ("control+win+q", "ctrl+super+q"),
            ("Windows+Alt+x", "alt+super+x"),
            ("meta+ctrl+f1", "ctrl+super+f1"),
            ("super+alt+ctrl+shift+q", "shift+ctrl+alt+super+q"),
        ):
            self.assertEqual(values.close_key(typed), stored)

    def test_addresses_and_ports(self) -> None:
        self.assertTrue(values.is_port("1") and values.is_port("65535"))
        self.assertFalse(values.is_port("0") or values.is_port("65536") or values.is_port("x"))
        self.assertTrue(values.is_ipv6("fd00::1"))
        for bad in ("fd00::g", "fd00::1%eth0", "1.2.3.4", ":::"):
            self.assertFalse(values.is_ipv6(bad), bad)

    def test_a_wifi_password_or_its_digits(self) -> None:
        self.assertEqual(values.wifi_key("n", "AB" * 32), "ab" * 32)
        for typed, taken in (("x" * 7, False), ("x" * 8, True), ("x" * 63, True), ("x" * 64, False)):
            self.assertEqual(values.wifi_key("n", typed) is not None, taken, len(typed))


class OfTheFolder(fakes.Device):
    def test_a_device_follows_one_only_with_a_file_of_it(self) -> None:
        self.assertFalse(central.managed())
        (self.folder / "central-common.conf").write_text("")
        self.assertFalse(central.managed())
        (self.folder / "central-common.conf").write_text("NTP=a\n")
        self.assertTrue(central.managed())

    def test_the_names_for_who_is_not_root(self) -> None:
        self.assertEqual(central.names(), set())
        (self.folder / "central-keys").write_text("NTP\nTITLE\n")
        self.assertEqual(central.names(), {"NTP", "TITLE"})

    def test_what_waits_for_the_manager_is_for_root_and_the_last_wins(self) -> None:
        with mock.patch.object(central, "PENDING", self.folder / "pending"):
            central.keep_pending({"TITLE": "a", "NTP": "n"})
            central.keep_pending({"TITLE": "b"})
            self.assertEqual(central.PENDING.read_text(), "NTP=n\nTITLE=b\n")
            self.assertEqual(central.PENDING.stat().st_mode & 0o777, 0o600)

    def test_what_a_device_is(self) -> None:
        for saved, kind in (
            ({"SETUP": "workgroup", "DOMAIN": "d"}, "workgroup"),
            ({"SETUP": "domain"}, "domain"),
            ({"DOMAIN": "d"}, "domain"),
            ({"LOAD_BALANCE_INFO": "l"}, "domain"),
            ({"BROKER_FALLBACK": "b"}, "domain"),
            ({"MGMT_SHARE": "//s/a"}, "domain"),
            ({"DOT1X": "peap"}, "domain"),
            ({"DOT1X": "tls"}, "domain"),
            ({"BROKER": "pc"}, "workgroup"),
            ({}, ""),
        ):
            with self.subTest(saved):
                made = fakes.layers(**saved)
                self.assertEqual(central.setup_kind(made), kind)


class TheDevice(fakes.Device):
    def test_the_kiosk_is_known_only_as_root_asked_by_its_account(self) -> None:
        uid = str(pwd.getpwnam(paths.KIOSK_USER).pw_uid)
        for who, sudo, kiosk_asked in ((0, uid, True), (0, "1", False), (1000, uid, False), (0, None, False)):
            environment = {} if sudo is None else {"SUDO_UID": sudo}
            with (
                mock.patch.object(os, "getuid", lambda who=who: who),
                mock.patch.dict(os.environ, environment, clear=True),
            ):
                self.assertEqual(device.started_by_kiosk(), kiosk_asked, (who, sudo))
        with mock.patch.object(device.pwd, "getpwnam", side_effect=KeyError):
            self.assertFalse(device.started_by_kiosk())
        self.assertFalse(device.Device().from_kiosk)

    def test_its_secrets(self) -> None:
        kept = {"eap": "pass\n", "smb": "username=u\npassword=p\n", "wifi": ""}
        kept["wifi"] = (
            'network={\n\tssid="Office"\n\tpsk=aa\n\t}\nnetwork={\n\tssid=4f\n\tpsk=bb\n}\n'
            'network={\n\tssid="Open"\n\tkey_mgmt=NONE\n}\n'
        )
        for name, file in (("EAP_PASSWORD", "eap"), ("SMB", "smb"), ("WIFI", "wifi")):
            stand_in = mock.Mock(read=lambda f=file: kept[f] or None)
            self.patch(secret, name, stand_in)
        here = device.Device()
        self.assertEqual((here.eap_password, here.folder_password), ("pass", "p"))
        self.assertEqual(here.folder_login, kept["smb"])
        self.assertEqual([here.wifi_key(n) for n in ("Office", "O", "Open", "Absent")], ["aa", "bb", "", ""])
        kept.update(eap="", smb="")
        self.assertEqual((device.Device().eap_password, device.Device().folder_login), ("", ""))

    def test_wpa_is_there_when_its_program_is(self) -> None:
        for found in ("/sbin/wpa_supplicant", None):
            with mock.patch.object(device.shutil, "which", lambda name, f=found: f):
                self.assertEqual(device.Device().has_wpa, found is not None)


if __name__ == "__main__":
    unittest.main()
