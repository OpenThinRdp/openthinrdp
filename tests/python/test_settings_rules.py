"""Every kind of value and every rule between settings: what is taken, in which form, and what is said otherwise."""

import os
import pwd
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, paths, secret
from otr.settings import apply, central, checked, device, kinds, kiosk, netkinds, pin, rules, values
from otr.settings.check import Check
from test_settings import SCHEMA, SettingsDevice, check, layers, said

A_HASH = f"pbkdf2-sha256:600000:{'a' * 32}:{'b' * 64}"
# key -> what is refused for it, with the text the person reads
REFUSED = {
    "HOSTNAME": (["a_b", "12"], "BAD_HOSTNAME"),
    "VPN_ADDRESS": (["10.0.0.1"], "BAD_VPN_ADDRESS"),
    "VPN_ROUTES": (["10.0.0.0"], "BAD_VPN_ROUTE"),
    "VPN_DNS": (["10.0.0"], "BAD_VPN_DNS"),
    "VPN_SERVER_KEY": (["short="], "BAD_VPN_KEY"),
    "WAKE_MAC": (["aa:bb:cc"], "BAD_WAKE_MAC"),
    "EAP_SERVER_NAME": (["a_b"], "BAD_EAP_SERVER"),
    "WEB_ALLOW": (["ftp://x"], "BAD_WEBALLOW"),
    "USB_REDIRECT": (["12:34"], "BAD_USBLIST"),
    "BG_TOP": (["red"], "BAD_COLOR"),
    "SIGNIN_KDCS": (["a_b"], "BAD_SIGNIN_KDCS"),
    "NTP": (["a_b"], "BAD_NTP"),
    "BROKER_FALLBACK": (["pc:0"], "BAD_FALLBACK"),
    "CONNECTIONS": (["a_b"], "BAD_CONNECTIONS"),
    "BROKER": (["pc:65536", "a_b:1"], "BAD_BROKER"),
    "VPN_SERVER": (["a_b"], "BAD_VPN_SERVER"),
    "RDP_GATEWAY": (["a_b"], "BAD_RDP_GATEWAY"),
    "SHUTDOWN_SECS": (["3601", "1.5", ""], "BAD_SHUTDOWN"),
    "SIGNIN_LOCK": (["481"], "BAD_SIGNIN_LOCK"),
    "REPORT_INTERVAL": (["1x", "999", "1", "31"], "BAD_INTERVAL"),
    "TITLE": (["x" * 201, "a|b"], "BAD_TITLE"),
    "DOMAIN": (["a_b"], "BAD_DOMAIN"),
    "DISPLAY_RESOLUTION": (["big", "99x99", "1920x"], "BAD_RESOLUTION"),
    "TIMEZONE": (["Nowhere/City", "Europe/Rome/../Rome", "/etc/passwd"], "BAD_TZ"),
    "LANGUAGE": (["x", "ita"], "BAD_LANGUAGE"),
    "WIFI_COUNTRY": (["ITA", "1T"], "BAD_COUNTRY"),
    "UPDATE_TO": (["1 2", "1/2"], "BAD_UPDATE_TO"),
    "UPDATE_HOURS": (["25-2", "2", "7-7", "1-25"], "BAD_UPDATE_HOURS"),
    "POWER_ON_DAYS": (["8a"], "BAD_DAYS"),
    "SETTINGS_PIN_SHA256": (["1234", "pbkdf2-sha256:1:aa:bb"], "BAD_PIN"),
    "SIGNIN_NETBIOS": (["a_b"], "BAD_SIGNIN_NETBIOS"),
    "EAP_CA": (["../x.crt", "x.pem"], "BAD_EAP_CA"),
    "DEFAULT_USER": (["a b"], "BAD_USER"),
    "WIFI_SSID_2": (['a"b', "a|b", "a\\b"], "BAD_SSID"),
}
# key -> what is typed, what is stored
TAKEN = {
    "SHUTDOWN_SECS": [("0", "0"), ("3600", "3600")],
    "SIGNIN_LOCK": [("480", "480"), ("05", "5")],
    "REPORT_INTERVAL": [("", "5"), ("07", "7"), (str(conf.REPORT_LEAST), str(conf.REPORT_LEAST)), (" 1 0", "10")]
    + [(str(conf.REPORT_MOST), str(conf.REPORT_MOST))],
    "TITLE": [("x" * 200, "x" * 200)],
    "DEFAULT_USER": [("", "")],
    "DISPLAY_SCALE": [("125 %", "125")],
    "CAMERA_MAX": [("720p30", "720p"), ("fhd", "1080p"), ("1080p60", "1080p")],
    "SESSION_CLOSE_KEY": [("Alt+Ctrl+q", "ctrl+alt+q")],
    "DISPLAY_RESOLUTION": [("", "native"), ("Nativa", "native"), ("auto", "native"), ("800*600", "800x600")],
    "TIMEZONE": [("", ""), ("Europe/Rome", "Europe/Rome")],
    "LANGUAGE": [("EN", "en")],
    "WIFI_COUNTRY": [("", ""), ("it", "IT")],
    "UPDATE_TO": [("", "latest"), ("ultimo", "latest"), ("ultima", "latest"), ("0.5.0", "0.5.0")],
    "UPDATE_IGNORE": [("", ""), ("ultima", "ultima")],
    "UPDATE_HOURS": [("", ""), ("2-5", "2-5"), ("22 - 24", "22-24")],
    "POWER_ON_DAYS": [("", "1234567"), ("7,7;1", "17")],
    "SETTINGS_PIN_SHA256": [("", ""), (A_HASH.upper(), A_HASH)],
    "BROKER": [("", ""), ("pc:3390", "pc:3390"), ("fd00::1", "fd00::1"), ("192.0.2.1", "192.0.2.1")],
    "VPN_ADDRESS": [("", "")],
    "VPN_SERVER_KEY": [("", ""), ("A" * 42 + "A=", "A" * 42 + "A=")],
    "WAKE_MAC": [("", "")],
    "EAP_CA": [("", "system"), ("System", "system"), ("site_ca.crt", "site_ca.crt")],
    "WIFI_SSID": [("é" * 16, "é" * 16)],
}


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


STATIC = {
    "NETMODE": "static",
    "IPADDR": "192.0.2.10",
    "NETMASK": "255.255.255.0",
    "GATEWAY": "192.0.2.1",
    "DNS1": "192.0.2.53",
}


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
        from otr.settings.check import Check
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
            with mock.patch.object(os, "getuid", lambda: who), mock.patch.dict(os.environ, environment, clear=True):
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


class PutToUse(fakes.Device):
    def setUp(self) -> None:
        super().setUp()
        self.kept: dict[str, str] = {}
        self.refused: set[str] = set()
        for name, label in (("EAP_PASSWORD", "eap-password"), ("SMB", "smb.cred")):
            self.patch(secret, name, mock.Mock(keep=self.keeper(label)))
        self.patch(apply.wifi, "update", lambda keys: "wifi" not in self.refused)

    def keeper(self, label: str) -> object:
        def keep(text: str) -> bool:
            self.kept[label] = text
            return label not in self.refused

        return keep

    def secrets(self, given: dict[str, str], saved: dict[str, str] | None = None, **facts: object) -> list[str]:
        return apply.secrets(check(given, saved, **facts))

    def test_only_what_is_new_is_written(self) -> None:
        self.assertEqual(self.secrets({"EAP_PASSWORD": "p"}), [])
        self.assertEqual(self.kept, {"eap-password": "p\n"})
        self.kept.clear()
        self.secrets({"EAP_PASSWORD": "p"}, eap_password="p")
        self.secrets({})
        self.assertEqual(self.kept, {})
        self.secrets({"MGMT_USER": "D\\u", "MGMT_PASSWORD": "q"}, folder_password="old")
        self.assertEqual(self.kept, {"smb.cred": "username=u\npassword=q\ndomain=D\n"})
        self.kept.clear()
        self.secrets({"MGMT_USER": "u"}, folder_password="old", folder_login="username=u\npassword=old\n")
        self.assertEqual(self.kept, {})

    def test_what_could_not_be_written_is_named(self) -> None:
        self.refused = {"eap-password", "wifi", "smb.cred"}
        given = {"EAP_PASSWORD": "p", "MGMT_USER": "u", "MGMT_PASSWORD": "q"}
        self.assertEqual(self.secrets(given), ["eap-password", "wifi", "smb.cred"])

    def test_the_programs_run_and_those_that_fail_are_named(self) -> None:
        run: list[tuple[str, ...]] = []

        def code(program: Path, *module: str) -> int:
            run.append(module)
            return 1 if module[0] != "browser" else 0

        self.patch(apply.shell, "code", code)
        self.patch(apply, "host_name", lambda *_: None)
        self.assertEqual(apply.put_to_use(check({})), ["schedule", "apply"])
        self.assertEqual(run, [("browser",), ("schedule", "alarm"), ("apply", "now")])
        self.patch(apply, "host_name", mock.Mock(side_effect=OSError(30, "read-only")))
        self.assertEqual(apply.put_to_use(check({}))[0], "hosts")
        self.assertIn("could not be written: read-only", self.events())


class HostName(fakes.Device):
    def setUp(self) -> None:
        super().setUp()
        self.hosts = self.folder / "hosts"
        self.asked_name: list[str] = []
        self.hostnamectl = True
        self.patch(apply, "HOSTS", self.hosts)
        self.patch(socket, "gethostname", lambda: "old")
        self.patch(apply.shell, "succeeds", lambda *command: self.asked_name.append(command[-1]) or self.hostnamectl)
        self.patch(socket, "sethostname", self.asked_name.append)

    def test_its_line_in_hosts(self) -> None:
        for before, after in (
            ("127.0.0.1\tlocalhost", "127.0.0.1\tlocalhost\n127.0.1.1\tpc.ad.test\tpc\n"),
            ("127.0.0.1\tlocalhost\n", "127.0.0.1\tlocalhost\n127.0.1.1\tpc.ad.test\tpc\n"),
            ("127.0.1.1\tx\nrest\n", "127.0.1.1\tpc.ad.test\tpc\nrest\n"),
            ("", "127.0.1.1\tpc.ad.test\tpc\n"),
        ):
            with self.subTest(before):
                self.hosts.write_text(before)
                apply.host_name("pc", "AD.test")
                self.assertEqual(self.hosts.read_text(), after)

    def test_without_a_domain_the_name_alone_and_hostnamectl_or_the_kernel(self) -> None:
        apply.host_name("pc", "workgroup")
        self.assertEqual(self.hosts.read_text(), "127.0.1.1\tpc\n")
        self.assertEqual(self.asked_name, ["pc"])
        self.asked_name.clear()
        self.hostnamectl = False
        apply.host_name("pc", "")
        self.assertEqual(self.asked_name, ["pc", "pc"])
        self.asked_name.clear()
        apply.host_name("old", "")
        self.assertEqual(self.asked_name, [])


class Kiosk(fakes.Device):
    """Which questions of the kiosk need no PIN."""

    def needs_pin(self, keys: str, **saved: str) -> bool:
        with mock.patch.object(pin, "check", lambda *_: pin.Verdict.WRONG):
            try:
                made = fakes.layers(**saved)
                made.layers.append({})  # the defaults, which decide nothing
                return kiosk.pin_given(dict.fromkeys(keys.split(), "x"), made)
            except kiosk.Refused:
                return True

    def test_the_questions_of_the_first_start_and_the_screens_button(self) -> None:
        for keys, saved, needed in (
            ("LANGUAGE KEYBOARD", {}, False),
            ("SETUP", {}, False),
            ("ANON_STATS", {}, False),
            ("ANON_STATS", {"SETUP": "domain"}, False),
            ("SETUP", {"SETUP": "domain"}, True),
            ("LANGUAGE", {"SETUP": "domain"}, True),
            ("LANGUAGE", {"LANGUAGE": "it"}, True),
            ("ANON_STATS", {"ANON_STATS": "off"}, True),
            ("ANON_STATS", {"BROKER": "pc"}, True),
            ("SETUP", {"BROKER": "pc"}, True),
            ("DISPLAY_PRIMARY DISPLAY_ORDER", {"SCREENS_BUTTON": "on"}, False),
            ("DISPLAY_PRIMARY", {"SCREENS_BUTTON": "off"}, True),
            ("DISPLAY_ORDER", {}, True),
            ("SETTINGS_PIN", {}, True),
        ):
            with self.subTest(keys=keys, saved=saved):
                self.assertEqual(self.needs_pin(keys, **saved), needed)


if __name__ == "__main__":
    unittest.main()
