"""The anonymous data, value by value, on a device of which everything is known: what goes, under which name, when."""

import os
import unittest
from unittest import mock

from otr import hardware, stats_data, stats_hardware
from stats_sent_room import NOW, SITE, WEEK, Machine, at


class Base(Machine):
    def base(self) -> dict[str, object]:
        return self.found(self.data().base("e"), "e")

    def test_what_every_event_says(self) -> None:
        self.values["SITE_ID"] = SITE
        expected = {
            "version": "0.5.0",
            "freerdp": "3.34.1",
            "model": "Dell Inc. OptiPlex 3000",
            "cpu": "Intel(R) N100",
            "ram_gb": 8,
            "arch": "amd64",
            "mode": "installed",
            "language": "it",
            "site": SITE,
        }
        self.assertEqual(self.base(), expected)
        self.assertEqual({event for event, _, _ in self.data().base("e")}, {"e"})

    def test_what_is_not_known_is_said_so(self) -> None:
        self.facts.update(version="", freerdp="", cpu="", live=True)
        self.values["SITE_ID"] = "the office"
        found = self.base()
        self.assertEqual(
            [found[k] for k in ("version", "freerdp", "cpu", "mode")], ["unknown", "unknown", "x86_64", "live"]
        )
        self.assertNotIn("site", found)

    def test_only_a_known_maker_keeps_its_model(self) -> None:
        for vendor, product, said in (
            ("", "", "unknown"),
            ("Rossi", "Casa", "other"),
            ("System manufacturer", "X", "unknown"),
            ("Dell", "To be filled by O.E.M.", "unknown"),
            ("Dell", "Default string", "unknown"),
            ("HP", "t640\n<x>" + "a" * 80, "HP t640 x " + "a" * 50),
        ):
            with self.subTest(vendor=vendor, product=product):
                self.facts.update(vendor=vendor, product=product)
                self.assertEqual(self.base()["model"], said)

    def test_where_it_connects_and_how(self) -> None:
        for values, nic, target, network in (
            ({}, "", "none", "none"),
            ({"BROKER": "b"}, "wlp2s0", "pc", "wifi"),
            ({"BROKER": "b", "LOAD_BALANCE_INFO": "x"}, "enp1s0", "broker", "cable"),
            ({"LOAD_BALANCE_INFO": "x"}, "enp1s0", "none", "cable"),
        ):
            with self.subTest(values=values, nic=nic):
                self.values, self.facts["nic"] = dict(values), nic
                expected = [("e", "target", target), ("e", "network", network)]
                self.assertEqual(self.data().place("e"), expected)


class Environment(Machine):
    def environment(self) -> dict[str, object]:
        return self.found(self.data().environment(), "otr_week")

    def test_a_device_with_nothing_set(self) -> None:
        expected = {
            "first": "yes",
            "wifi_adapter": "no",
            "wifi_networks": 0,
            "tpm": "yes",
            "managed": "no",
            "setup": "unset",
            "gateway": "no",
            "vpn": "",
            "update_from": "",
            "transport": "",
            "remember_password": "",
            "wake_on_lan": "no",
            "bluetooth_paired": "no",
            "web": "none",
            "monitors": 1,
            "resolution_class": "full-hd",
            "resolution_setting": "fixed",
            "scale_setting": "",
            "target": "none",
            "network": "cable",
        }
        self.assertEqual(self.environment(), expected)

    def test_a_device_with_everything_set(self) -> None:
        self.values.update(
            WIFI_SSID="a",
            WIFI_SSID_2="b",
            MGMT_SHARE="//s/f",
            RDP_GATEWAY="g",
            VPN="wireguard",
            UPDATE_FROM="github",
            TRANSPORT="auto",
            REMEMBER_PASSWORD="on",
            WAKE_MAC="00:11",
            WEB_BUTTON="intranet",
            BROWSER="firefox",
            DISPLAY_RESOLUTION="native",
            DISPLAY_SCALE="125",
        )
        self.wifi_known = ["own"]
        self.facts.update(wifi=["wlan0"], tpm=False, setup="broker")
        self.put("state/stats-sent")
        self.put("var/lib/bluetooth/AA:BB/11:22:33:44:55:66/info")
        found = self.environment()
        expected = {
            "first": "no",
            "wifi_adapter": "yes",
            "wifi_networks": 3,
            "tpm": "no",
            "managed": "yes",
            "setup": "broker",
            "gateway": "yes",
            "vpn": "wireguard",
            "update_from": "github",
            "transport": "auto",
            "remember_password": "on",
            "wake_on_lan": "yes",
            "bluetooth_paired": "yes",
            "web": "intranet",
            "browser": "firefox",
            "resolution_setting": "native",
            "scale_setting": "125",
        }
        self.assertEqual({key: found.get(key) for key in expected}, expected)

    def test_the_kiosk_page_and_a_computer_to_wake(self) -> None:
        self.values.update(KIOSK_URL="http://x", BROWSER="chromium")
        self.put("state/wake/pc")
        found = self.environment()
        self.assertEqual((found["web"], found["browser"], found["wake_on_lan"]), ("kiosk", "chromium", "yes"))
        self.values.update(WEB_BUTTON="intranet")
        self.assertEqual(self.environment()["web"], "intranet")

    def test_the_class_of_the_widest_screen(self) -> None:
        for modes, kind in (
            ((), "unknown"),
            (("off",), "unknown"),
            (("1366x768", "800x600"), "hd"),
            (("1600x900",), "full-hd"),
            (("2559x1", ""), "full-hd"),
            (("2560x1440",), "qhd"),
            (("3840x2160",), "4k"),
            (("1x1",), "hd"),
        ):
            with self.subTest(modes):
                self.facts["screens"] = [hardware.Screen("s", mode) for mode in modes]
                found = dict(self.data().screens())
                self.assertEqual((found["resolution_class"], found["monitors"]), (kind, len(modes)))

    def test_an_installed_system_and_a_live_stick(self) -> None:
        self.assertEqual(stats_data.installation(), [])
        for menu, beside in (("menuentry 'Windows Boot Manager'", "yes"), ("menuentry 'Debian'", "no")):
            self.put("boot/grub/grub.cfg", menu)
            self.assertEqual(stats_data.installation(), [("alongside_windows", beside)])
        self.facts["live"] = True
        self.put("persist", "no room! 99 and a very long tail")
        self.assertEqual(
            stats_data.installation(), [("live_saved_settings", "no"), ("live_persistence", "no-room--and-a-very-")]
        )
        self.put("run/live/persistence/sda3/x")
        self.assertEqual(dict(stats_data.installation())["live_saved_settings"], "yes")

    def test_the_kinds_of_usb_and_the_controllers(self) -> None:
        kinds = ("0e", "0b", "01", "08", "07", "03")
        self.facts["usb"] = [hardware.Usb(self.room, "1:2", "n", "00", (c,)) for c in kinds]
        said = [("usb", w) for w in ("audio", "printer", "storage", "smart-card", "camera")]
        self.assertEqual(stats_hardware.plugged(), said)
        classes = ("0280", "0200", "0300", "0401", "0403", "0c03")
        self.facts["pci"] = [hardware.Pci(c, f"8086:{n}", "" if n else "drv", self.room) for n, c in enumerate(classes)]
        found = stats_hardware.controllers()
        self.assertEqual(
            found,
            [
                ("otr_hardware", "pci_wifi_1", "8086:0 drv"),
                ("otr_hardware", "pci_net_2", "8086:1 none"),
                ("otr_hardware", "pci_gpu_3", "8086:2 none"),
                ("otr_hardware", "pci_audio_4", "8086:3 none"),
                ("otr_hardware", "pci_audio_5", "8086:4 none"),
            ],
        )


class Due(Machine):
    def test_the_week(self) -> None:
        cases = ((None, "", True), (WEEK - 1, "0.5.0", False), (WEEK, "0.5.0", True), (5, "0.4", True))
        for sent, version, due in cases:
            with self.subTest(sent=sent, version=version):
                data = self.data()
                data.stamps.forget("stats-sent")
                if sent is not None:
                    data.stamps.set("stats-sent", NOW - sent)
                    data.stamps.set("stats-version", NOW - sent, version)
                with mock.patch("time.time", return_value=NOW):
                    self.assertEqual(data.week_due(), due)
                    self.assertEqual(data.week_since(), NOW - (WEEK if sent is None else sent))

    def test_the_stamps(self) -> None:
        stamps = stats_data.Stamps()
        with mock.patch("time.time", return_value=NOW):
            self.assertEqual((stamps.time("s"), stamps.has("s"), stamps.text("s")), (0, False, ""))
            for when, said in ((NOW, NOW), (NOW + 1, NOW - WEEK)):
                stamps.set("s", when)
                self.assertEqual(stamps.time("s"), said)
            stamps.set("s", NOW - 50, "old")
            os.utime(self.put("memory/s", "new\n"), (NOW - 10, NOW - 10))
            self.assertEqual((stamps.time("s"), stamps.text("s")), (NOW - 10, "new"))
            stamps.set("s", NOW - 5, "again")  # written on the disk: the copy in memory goes
            self.assertFalse((self.room / "memory/s").exists())
            self.assertEqual((self.room / "state/s").read_text(), "again\n")
            os.utime(self.put("memory/s", "x"), (NOW, NOW))
            stamps.forget("s")
            self.assertEqual(stamps.copies("s"), [])

    def test_a_disk_that_takes_nothing(self) -> None:
        stamps = stats_data.Stamps()
        stats_data.paths.STATE.rmdir()
        for n in (1, 2):
            stamps.set("s", NOW - n, "kept")
        self.assertEqual((self.room / "memory/s").read_text(), "kept\n")


class Wrong(Machine):
    def test_counts_and_each_kind_with_its_code(self) -> None:
        self.events(
            (NOW - 100, "watchdog: FreeRDP hangs"),
            (NOW - 90, "sign-in refused for a (code 7)"),
            (NOW - 80, "sign-in refused for b (code 7)"),
        )
        items = self.data().errors(NOW - 1000)
        self.assertEqual(
            items,
            [
                ("otr_errors", "e_session_frozen", 1),
                ("otr_errors", "e_sign_in_refused", 2),
                ("otr_errors", "detail", "sign-in-refused 7"),
            ],
        )

    def test_a_full_disk_once_a_day(self) -> None:
        full = [("otr_errors", "disk_full", "yes")]
        self.facts["full"] = True
        for ago, said in ((86400, full), (86399, [])):
            self.data().stamps.set("stats-errors-sent", NOW - ago)
            with mock.patch("time.time", return_value=NOW):
                self.assertEqual(stats_data.Data(False).errors(NOW), said)
        self.facts["full"] = False
        self.assertEqual(self.data().errors(NOW), [])


class First(Machine):
    LINES = (
        (NOW - 600, "screen ready"),
        (NOW - 500, "attempt 1 for a on b failed after 3s (code 131, vm): x"),
        (NOW - 400, "connection help shown (vm): rdp-off"),
        (NOW - 180, "session of a opened (b)"),
    )

    def setUp(self) -> None:
        super().setUp()
        version = self.put("home/VERSION", "0.5.0")
        os.utime(version, (NOW - 1000, NOW - 1000))

    def test_the_first_desktop_once(self) -> None:
        self.events(*self.LINES)
        self.facts["setup"] = "pc"
        found = self.data().first_connection()
        said = (("minutes", 7), ("failed_attempts", 1), ("help", "rdp-off"), ("setup", "pc"))
        self.assertEqual(found, [("otr_first", key, value) for key, value in said])
        self.put("state/stats-first-connection")
        self.assertEqual(self.data().first_connection(), [])

    def test_none_or_a_time_that_cannot_be_read(self) -> None:
        self.events(*self.LINES[:2])
        self.assertEqual(self.data().first_connection(), [])
        self.put("log/events.log", f"garbage\n{at(NOW)} session of a opened (b)\n")
        self.assertEqual(self.data().first_connection(), [])

    def test_one_from_before_this_version_is_only_marked(self) -> None:
        self.events((NOW - 5000, "session of a opened (b)"))
        self.assertEqual(self.data(printing=True).first_connection(), [])
        self.assertFalse((self.room / "state/stats-first-connection").exists())
        self.assertEqual(self.data().first_connection(), [])
        self.assertTrue((self.room / "state/stats-first-connection").exists())


class Tested(Machine):
    REPORT = "- `FAIL` **Wi-Fi Adapter**: x\n- `OK  ` **Memory**: 4\n- `WARN` **!**: y\n"

    def test_once_for_each_run_of_the_test(self) -> None:
        self.assertEqual(self.data().hardware_report(), [])
        report = self.put("log/selftest.md", self.REPORT)
        os.utime(report, (NOW - 100, NOW - 100))
        found = self.data().hardware_report()
        self.assertEqual(found, [("otr_hardware", "t_wifi_adapter", "FAIL"), ("otr_hardware", "kernel", "6.12.9")])
        self.data().stamps.set("stats-hardware-sent", NOW - 100)
        with mock.patch("time.time", return_value=NOW):
            self.assertEqual(stats_data.Data(False).hardware_report(), [])


if __name__ == "__main__":
    unittest.main()
