"""The anonymous data, value by value, on a device of which everything is known: what goes, under which name, when."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import conf, device, disk, hardware, paths, stats, stats_data, stats_hardware, stats_log
from otr.net import wifi
from otr.settings import central

NOW = 1_800_000_000
SITE = "01234567-89ab-cdef-0123-456789abcdef"
WEEK = 7 * 86400
LAYERS = conf.Layers


def at(seconds: float) -> str:
    return stats_log.when(seconds)


class Machine(unittest.TestCase):
    """A device in a folder of its own: its files, its hardware, its settings."""

    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.values: dict[str, str] = {"LANGUAGE": "it", "ANON_STATS": "full"}
        self.said = {"journalctl": ""}
        self.wifi_known: list[str] = []
        self.facts: dict[str, Any] = {
            "vendor": "Dell Inc.",
            "product": "OptiPlex  3000",
            "cpu": "Intel(R) N100",
            "live": False,
            "tpm": True,
            "screens": [hardware.Screen("DP-1", "1920x1080")],
            "usb": [],
            "pci": [],
            "nic": "enp1s0",
            "wifi": [],
            "version": "0.5.0",
            "freerdp": "3.34.1-dev0",
            "setup": "",
            "full": False,
        }
        for name in ("state", "log"):
            (self.room / name).mkdir()
        self.files()
        self.hardware()

    def files(self) -> None:
        fakes.patch_all(
            self,
            (
                (paths, "STATE", self.room / "state"),
                (paths, "LOG", self.room / "log"),
                (paths, "EVENTS", self.room / "log/events.log"),
                (paths, "PERSIST", self.room / "persist"),
                (paths, "HOME", self.room / "home"),
                (stats_data.Stamps, "memory", self.room / "memory"),
                (stats_data, "Path", lambda name: self.room / str(name).lstrip("/")),
                (conf, "Layers", self.layers),
            ),
        )

    def hardware(self) -> None:
        facts = self.facts
        model = lambda: hardware.Model(facts["vendor"], facts["product"], "", "", "", "")
        fakes.patch_all(
            self,
            (
                (hardware, "model", model),
                (hardware, "processor", lambda: facts["cpu"]),
                (hardware, "memory", lambda: {"MemTotal": 8 * 1048576}),
                (hardware, "live", lambda: facts["live"]),
                (hardware, "tpm", lambda: facts["tpm"]),
                (hardware, "screens", lambda: facts["screens"]),
                (hardware, "usb", lambda: facts["usb"]),
                (hardware, "pci", lambda: facts["pci"]),
                (hardware, "route", lambda: ("192.0.2.1", facts["nic"])),
                (hardware, "network", lambda: mock.Mock(wifi=facts["wifi"])),
                (device, "version", lambda: facts["version"]),
                (device, "freerdp", lambda: facts["freerdp"]),
                (device, "architecture", lambda: "amd64"),
                (central, "setup_kind", lambda _settings: facts["setup"]),
                (wifi, "known_names", lambda: self.wifi_known),
                (disk, "lacks", lambda _kb: "full" if facts["full"] else ""),
                (stats_log.shell, "output", lambda program, *_: self.said.get(program, "")),
                (os, "uname", lambda: mock.Mock(machine="x86_64", release="6.12.9-amd64")),
            ),
        )

    def layers(self, *_: object) -> Any:
        made = LAYERS(())
        made.layers = [self.values]
        return made

    def put(self, name: str, text: str = "") -> Path:
        file = self.room / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def events(self, *lines: tuple[int, str]) -> None:
        self.put("log/events.log", "".join(f"{at(when)} {line}\n" for when, line in lines))

    def data(self, printing: bool = False) -> stats_data.Data:
        with mock.patch("time.time", return_value=NOW):
            return stats_data.Data(printing)

    def found(self, items: list, event: str) -> dict[str, object]:
        return {key: value for of, key, value in items if of == event and key not in ("usb", "detail")}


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


class Everything(Machine):
    def events_of(self, level: str, week: bool, since: int = NOW - 100) -> list[str]:
        items = self.data().everything(level, week, since)
        return list(dict.fromkeys(event for event, _, _ in items))

    def setUp(self) -> None:
        super().setUp()
        self.events((NOW - 3000, "watchdog: FreeRDP hangs"), (NOW - 50, "session of a opened (b)"))
        os.utime(self.put("log/selftest.md", "- `FAIL` **Sound**: x\n"), (NOW - 100, NOW - 100))

    def test_what_goes_at_each_level(self) -> None:
        for level, week, since, events in (
            ("full", True, NOW - 100, ["otr_first", "otr_hardware", "otr_week"]),
            ("full", False, NOW - 4000, ["otr_first", "otr_hardware", "otr_errors"]),
            ("errors", True, NOW - 4000, ["otr_first", "otr_hardware", "otr_errors"]),
            ("off", True, NOW - 4000, []),
        ):
            with self.subTest(level=level, week=week):
                self.assertEqual(self.events_of(level, week, since), events)

    def test_the_problems_of_the_week_are_of_the_whole_week(self) -> None:
        for since in (NOW - 100, NOW - WEEK):
            items = self.data().everything("full", True, since)
            found = self.found(items, "otr_week")
            self.assertEqual((found["problems"], found["sessions"], found["version"]), (1, 1, "0.5.0"), since)
        errors = self.data().everything("errors", False, NOW - 4000)
        found = self.found(errors, "otr_errors")
        self.assertEqual((found["version"], found["network"], found["e_session_frozen"]), ("0.5.0", "cable", 1))


class Records(Machine):
    def test_how_the_device_was_used(self) -> None:
        self.events(
            (NOW - 10, "session of a opened (b)"),
            (NOW - 9, "session quality of a: latency 4 ms, 10 kbit/s), 90 min, over UDP"),
            (NOW - 8, "session quality of a: latency 8 ms, 10 kbit/s), 18000 s, over TCP"),
            (NOW - 7, "sign-in of a: 10 s (broker 1 s, VM 2 s, Windows 3 s)"),
            (NOW - 6, "sign-in screen ready 31 s after power on"),
        )
        found = [(key, value) for _, key, value in stats_log.usage(NOW - 10 - 1)]
        self.assertEqual(
            found,
            [
                ("sessions", 1),
                ("days_used", 1),
                ("session_hours", "6.5"),
                ("sessions_udp", 1),
                ("sessions_tcp", 1),
                ("latency_ms", "6.0"),
                ("signin_s", "10.0"),
                ("signin_broker_s", "1.0"),
                ("signin_vm_s", "2.0"),
                ("signin_windows_s", "3.0"),
                ("start_to_signin_s", 31),
            ],
        )
        self.assertEqual(stats_log.usage(NOW - 6)[0], ("otr_week", "sessions", 0))
        self.assertEqual(len(stats_log.since_lines(NOW - 10)), 4)  # strictly after

    def test_every_kind_of_problem(self) -> None:
        for line, kind in (
            ("watchdog: FreeRDP received nothing over UDP", "udp-stalled"),
            ("power off with a session still open", "switched-off-in-session"),
            ("watchdog: FreeRDP x", "session-frozen"),
            ("no desktop after 90 s, stopped", "connect-timeout"),
            ("session of a DROPPED after 1s (VM restarting, code 5): x", "session-dropped vm-restart"),
            ("session of a DROPPED after 1s, code 9): x", "session-dropped 9"),
            ("session of a dropped after 1s before the desktop was ready (code 3)", "dropped-before-desktop 3"),
            ("connection check of b: rdp-answers", "cannot-connect rdp-answers"),
            ("connection check after saving: far", "setup-check far"),
            ("connected after the connection help (name)", "connected-after-help name"),
            ("software update 0.5 FAILED", "update-failed"),
            ("the settings screen failed", "screen-failed"),
            ("hardware test: done, 2 problems", "hardware-test-problems"),
            ("hardware test: done, 0 problems", ""),
        ):
            with self.subTest(line):
                self.assertEqual(stats_log.first_of(stats_log.PROBLEMS, line), kind)

    def test_the_kernel_and_the_hardware_test(self) -> None:
        self.said["journalctl"] = "x[1]: segfault at 0\ni915: GPU HANG\nBUG: oh\nfine\n"
        self.events((NOW - 5, "hardware test: done"))
        self.put("log/selftest.md", "- `WARN` **Graphics driver**: none\n- `WARN` **Missing firmware**: load for f/w\n")
        with mock.patch.object(stats_log, "unclean_stops", return_value=2):
            found = stats_log.problems(NOW - 10)
        self.assertEqual(
            found,
            [
                "hardware-test-warn graphics-driver",
                "missing-firmware f_w",
                "crash x",
                "graphics-hang",
                "kernel-error",
                *["stopped-without-shutdown"] * 2,
            ],
        )

    def test_the_starts_cut_off(self) -> None:
        boots = [{"index": i, "last_entry": 1000 * 1_000_000} for i in range(-40, 1)]
        asked: list[str] = []

        def journal(_program: str, *arguments: str) -> str:
            if "--list-boots" in arguments:
                return json.dumps(boots)
            asked.append(arguments[1])
            return "1000.000001 pc kernel: cut\n"

        with mock.patch.object(stats_log.shell, "output", journal):
            self.assertEqual(stats_log.unclean_stops(1000), 30)
            self.assertEqual(asked[0], "-30")
        for said in ("", "[{}]", "1"):
            with mock.patch.object(stats_log.shell, "output", lambda *_, said=said: said):
                self.assertEqual(stats_log.unclean_stops(0), 0, said)


class Sent(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.posted: list[tuple[dict, dict, float]] = []
        self.status = 200
        fakes.patch_all(self, [(stats.urllib.request, "urlopen", self.answer)])

    @contextlib.contextmanager
    def answer(self, message: Any, timeout: float) -> Iterator[mock.Mock]:
        self.posted.append((json.loads(message.data), dict(message.header_items()), timeout))
        yield mock.Mock(status=self.status)

    def test_one_request_with_every_event(self) -> None:
        items = [("a", "n", "7"), ("a", "f", "1.5"), ("a", "neg", "-3"), ("a", "w", "1.2.3"), ("a", "usb", "x")]
        items += [("a", "usb", "y"), ("b", "detail", "d"), ("b", "m", "-1.5")]
        self.assertTrue(stats.post(items, "me"))
        body, headers, timeout = self.posted[0]
        self.assertEqual(timeout, 15)
        self.assertEqual(headers, {"Content-type": "application/json", "User-agent": "OpenThinRDP"})
        self.assertEqual(body["api_key"], stats.KEY)
        stamp = body["batch"][0]["timestamp"]
        common = {"$process_person_profile": False, "$lib": "openthinrdp"}
        expected = [
            ("a", {**common, "n": 7, "f": 1.5, "neg": -3, "w": "1.2.3", "usb": ["x", "y"]}),
            ("b", {**common, "detail": ["d"], "m": -1.5}),
        ]
        batch = [{"event": e, "distinct_id": "me", "timestamp": stamp, "properties": p} for e, p in expected]
        self.assertEqual(body["batch"], batch)
        self.status = 204
        self.assertFalse(stats.post(items, "me"))

    def test_the_id_is_made_once_also_on_a_full_disk(self) -> None:
        first = stats.device_id()
        self.assertEqual(((self.room / "state/anon-id").read_text(), stats.device_id()), (f"{first}\n", first))
        (self.room / "state/anon-id").unlink()
        (self.room / "state").rmdir()
        second = stats.device_id()
        self.assertEqual(((self.room / "memory/anon-id").read_text(), stats.device_id()), (f"{second}\n", second))
        self.assertNotEqual(first, second)
        (self.room / "memory/anon-id").write_text("not an id")
        self.assertNotIn(stats.device_id(), (first, second, "not an id"))


class Sending(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.items: list[tuple[str, str, object]] = [("otr_errors", "e_x", 1)]
        self.posted, self.answered, self.due, self.since = 0, True, False, []
        fakes.patch_all(
            self,
            (
                (stats, "post", self.post),
                (stats_data.Data, "week_due", lambda _: self.due),
                (stats_data.Data, "everything", lambda _, level, week, since: self.since.append(since) or self.items),
            ),
        )
        os.utime(self.put("log/events.log"), (NOW - 100, NOW - 100))
        self.stamps = stats_data.Stamps()

    def post(self, _items: object) -> bool:
        self.posted += 1
        return self.answered

    def send(self, later: int = 0, level: str = "errors") -> int:
        before = self.posted
        with mock.patch("time.time", return_value=NOW + later):
            stats.send(stats_data.Data(False), level)
        return self.posted - before

    def stamp(self, name: str) -> int:
        with mock.patch("time.time", return_value=NOW + WEEK):
            return self.stamps.time(name)

    def test_errors_at_once_and_then_together(self) -> None:
        self.assertEqual(self.send(), 1)
        self.assertEqual(self.stamp("stats-errors-sent"), NOW)
        self.assertEqual(self.since, [NOW - WEEK])
        os.utime(self.room / "log/events.log", (NOW + 10_000, NOW + 10_000))
        self.assertEqual([self.send(599), self.send(600)], [0, 1])
        self.assertEqual(self.since[-1], NOW)  # since the errors sent last

    def test_nothing_new_is_looked_at_again_after_an_hour(self) -> None:
        self.stamps.set("stats-errors-checked", NOW - 100)  # the second of the last line
        self.assertEqual([self.send(3499), self.send(3500)], [0, 1])
        self.stamps.set("stats-errors-checked", NOW - 101)
        self.assertEqual(self.send(3600 * 2), 1)
        (self.room / "log/events.log").unlink()
        self.stamps.set("stats-errors-checked", NOW + 3600 * 4)
        self.assertEqual(self.send(3600 * 4 + 5), 0)

    def test_the_week_and_what_is_marked(self) -> None:
        self.due = True
        self.items = [("otr_first", "a", 1), ("otr_hardware", "b", 1), ("otr_errors", "c", 1)]
        self.assertEqual(self.send(level="full"), 1)
        for name in ("stats-sent", "stats-errors-sent", "stats-first-connection", "stats-hardware-sent"):
            self.assertEqual(self.stamp(name), NOW, name)
        self.assertEqual(self.stamps.text("stats-version"), "0.5.0")

    def test_only_what_went_is_marked(self) -> None:
        self.items = []
        self.assertEqual(self.send(), 0)
        self.assertEqual([self.stamps.has(n) for n in ("stats-sent", "stats-errors-sent")], [False, False])

    def test_the_time_of_the_look_at_the_records_is_kept(self) -> None:
        self.items = []
        self.send()
        self.assertEqual(self.stamp("stats-errors-checked"), NOW)
        self.stamps.set("stats-errors-sent", NOW - 100)
        self.stamps.forget("stats-errors-checked")
        self.send()
        self.assertEqual(self.stamp("stats-errors-checked"), NOW - 100)  # too soon: from the errors sent last

    def test_without_internet_again_after_an_hour(self) -> None:
        self.answered = False
        self.assertEqual(self.send(), 1)
        self.assertFalse(self.stamps.has("stats-errors-checked"))
        self.assertFalse(self.stamps.has("stats-errors-sent"))
        self.answered = True
        self.assertEqual([self.send(3599), self.send(3600)], [0, 1])


class Report(Machine):
    def test_what_became_of_it_is_said(self) -> None:
        self.put("log/selftest.md", "report")
        for answered, said in ((True, "hardware report sent"), (False, "hardware report not sent")):
            self.put("log/events.log")
            with mock.patch.object(stats, "post", return_value=answered), mock.patch("time.time", return_value=NOW):
                self.assertEqual(stats.send_report(stats_data.Data(False), "full"), answered)
            self.assertIn(said, (self.room / "log/events.log").read_text())


class Run(Machine):
    def test_how_much_is_sent(self) -> None:
        for values, given, said in (
            ({}, "", "full"),
            ({"ANON_STATS": "off"}, "", "off"),
            ({"ANON_STATS": "OFF"}, "errors", "errors"),
            ({"ANON_STATS": "of"}, "", "off"),
            ({"ANON_STATS": "off", "SIGNIN": "password"}, "", "off"),
            ({"ANON_STATS": "off", "SIGNIN": "pin"}, "", "full"),
        ):
            with self.subTest(values=values, given=given):
                self.assertEqual(stats.level(fakes.layers(**values), given), said)

    def run_stats(self, *arguments: str, level: str = "full") -> tuple[int, str, list[str]]:
        done: list[str] = []
        out = io.StringIO()
        fakes.patch_all(
            self,
            (
                (conf, "for_a_program", self.layers),
                (stats, "level", lambda *_: level),
                (stats, "send", lambda _data, given: done.append(f"send {given}")),
                (stats, "forget", lambda: done.append("forget")),
                (stats_data.Data, "everything", lambda _, *a: done.append(f"all {a[0]} {a[1]}") or [("e", "k", 3)]),
            ),
        )
        with contextlib.redirect_stdout(out):
            code = stats.main(list(arguments))
        return code, out.getvalue(), done

    def test_print_shows_and_sends_nothing(self) -> None:
        self.assertEqual(self.run_stats("--print"), (0, "e k=3\n", ["all full True"]))

    def test_off_forgets_and_on_sends_one_at_a_time(self) -> None:
        self.assertEqual(self.run_stats(level="off"), (0, "", ["forget"]))
        self.assertEqual(self.run_stats(), (0, "", ["send full"]))
        with stats.files.locked(paths.STATE / "stats.lock", 0):
            self.assertEqual(self.run_stats()[2], [])

    def test_settings_that_cannot_be_read_send_nothing(self) -> None:
        with mock.patch.object(conf, "for_a_program", return_value=None):
            self.assertEqual(stats.main([]), 1)


if __name__ == "__main__":
    unittest.main()
