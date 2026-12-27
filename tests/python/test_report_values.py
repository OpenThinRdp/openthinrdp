"""The status of the device, value by value: what the manager reads."""

import unittest
from typing import Any, cast
from unittest import mock

from otr import hardware
from otr.report import about, machine, network, session, status
from otr.report.status import Facts
from recorder import Commands, keywords, noted, settings
from report_values_room import Room

NO_FACTS = cast(Facts, None)  # the rows under test do not look at what is known of the device


class Machine(Room):
    def setUp(self) -> None:
        super().setUp()
        self.usb: list[hardware.Usb] = []
        self.files: dict[str, str] = {}
        self.patch(
            (hardware, "usb", lambda: self.usb),
            (hardware, "screens", list),
            (hardware, "usb_of", lambda path: self.files.get(str(path), "")),
            (hardware, "read", lambda path: self.files.get(str(path), "")),
            (machine.shell, "output", self.output),
        )

    def device(self, device_class: str, *interfaces: str, name: str = "n") -> hardware.Usb:
        return hardware.Usb(self.room / f"u{len(self.usb)}", "1:2", name, device_class, interfaces)

    def test_the_kind_of_each_peripheral(self) -> None:
        kinds = {
            "07": "printer",
            "0e": "camera",
            "01": "audio",
            "08": "storage",
            "0b": "smartcard",
            "02": "serial",
            "0a": "serial",
            "03": "input",
            "e0": "wireless",
            "09": "other",
        }
        self.usb = [self.device(c) for c in kinds]
        said = machine.peripherals(NO_FACTS).split("; ")[:-1]
        self.assertEqual([line.split()[0] for line in said], list(kinds.values()))

    def test_the_class_of_the_first_interface_and_serial_adapters(self) -> None:
        self.usb = [self.device("00", "07"), self.device("ef", "0e"), self.device("00"), self.device("ff")]
        self.usb.append(self.device("ff", name="a;b"))
        (self.usb[-1].path / f"{self.usb[-1].path.name}:1.0/ttyUSB0").mkdir(parents=True)
        self.usb[-1] = hardware.Usb(self.usb[-1].path, "3:4", "a;b", "ff", ())
        self.assertEqual(
            machine.peripherals(NO_FACTS),
            "printer 1:2 n; camera 1:2 n; other 1:2 n; other 1:2 n; serial 3:4 ab; ",
        )

    def test_what_is_plugged_and_shown(self) -> None:
        self.assertEqual(
            (machine.monitors(NO_FACTS), machine.webcam(NO_FACTS), machine.usb(NO_FACTS)), ("none", "none", "")
        )
        self.patch((hardware, "screens", lambda: ["A", "B"]), (hardware, "usb", lambda: ["x", "y"]))
        self.files[str(hardware.SYS / "class/video4linux/video0")] = "cam"
        self.assertEqual(
            (machine.monitors(NO_FACTS), machine.webcam(NO_FACTS), machine.usb(NO_FACTS)), ("A  B  ", "cam", "x; y; ")
        )

    def test_numbers(self) -> None:
        self.patch((hardware, "memory", lambda: {"MemTotal": 4096 * 1024, "MemAvailable": 1024 * 1024}))
        self.patch((machine.os, "sched_getaffinity", lambda _: {0, 1, 2, 3}))
        self.files[str(hardware.PROC / "loadavg")] = "9 1.00 3"
        self.assertEqual(machine.ram(NO_FACTS), "3072 / 4096 MB")
        self.assertEqual(machine.cpu_load(NO_FACTS), "25% (1.00 / 4)")
        self.files[str(hardware.PROC / "loadavg")] = "9 0.02 3"
        self.assertEqual(machine.cpu_load(NO_FACTS), "1% (0.02 / 4)")
        self.assertEqual(machine.disk_free(NO_FACTS), "")
        self.said["df"] = "Filesystem Size Used Avail Use% Mounted\n/dev/x 9G 1G 7G 13% /\n"
        self.assertEqual(machine.disk_free(NO_FACTS), "7G")
        self.assertEqual(machine.next_power_on(NO_FACTS), "none")
        self.files[str(hardware.SYS / "class/rtc/rtc0/wakealarm")] = "0"
        when = machine.time.strftime("%a %d/%m %H:%M", machine.time.localtime(0))
        self.assertEqual(machine.next_power_on(NO_FACTS), when)


class Session(Room):
    def facts(self, on: bool = True, user: str = "", **kiosk: str) -> Any:
        found = mock.Mock(in_session=on, session_user=user, settings=settings({"TRANSPORT": "auto"}))
        found.kiosk = lambda name, last: kiosk.get(name, "")
        return found

    def test_who_and_over_what(self) -> None:
        self.assertEqual(session.session(self.facts(False)), "none")
        self.assertEqual(session.session(self.facts()), "active")
        self.assertEqual(session.session(self.facts(user="anna")), "active (anna)")
        line = session.paths.SESSION_QUALITY
        for facts, said in (
            (self.facts(False), "no session"),
            (self.facts(**keywords({line: "1 2 3 4 5 6 1"})), "udp"),
            (self.facts(**keywords({line: "1 2 3 4 5 6 0"})), "tcp"),
        ):
            self.assertEqual(session.transport(facts), f"auto (in use: {said})")

    def test_the_computer_of_the_session(self) -> None:
        name = session.paths.SESSION_SERVER
        self.patch((session.shell, "output", lambda *a, **k: noted(self.asked, (a, k), self.said.get("getent", ""))))
        self.asked: list[object] = []

        def of(host: str, on: bool = True) -> str | None:
            return session.session_server(self.facts(on, **{name: f"{host}:3389"}))

        self.assertIsNone(of("192.0.2.7", on=False))
        self.assertEqual(of("vm1.example.test"), "vm1.example.test")
        self.said["getent"] = "192.0.2.7"
        self.assertEqual(of("192.0.2.7"), "192.0.2.7")
        self.said["getent"] = "192.0.2.7 vm1.example.test alias"
        self.assertEqual(of("192.0.2.7"), "vm1.example.test")
        self.said["getent"] = "192.0.2.7 bad_name"
        self.assertEqual(of("192.0.2.7"), "192.0.2.7")
        self.assertEqual(self.asked[-1], (("getent", "hosts", "192.0.2.7"), {"timeout": 3}))

    def test_quality(self) -> None:
        line = session.paths.SESSION_QUALITY
        self.assertIsNone(session.quality(self.facts(False, **{line: "1 2 3 4 5 6"})))
        self.assertEqual(session.quality(self.facts(**keywords({line: "3 1000 0 250 0 0 1"}))), "33.3 ms 2 kbit/s")
        asked: list[int] = []
        facts = self.facts()
        facts.kiosk = lambda name, last: noted(asked, last, "")
        session.quality(facts)
        session.transport(facts)
        session.session_server(facts)
        self.assertEqual(asked, [256, 256, 260])


class Wireless(Room):
    def facts(self, link: str, **values: str) -> Any:
        self.said["iw"] = link
        found = mock.Mock(settings=settings(values))
        found.network.wifi = ["wl0"]
        return found

    def test_the_status_of_the_wifi(self) -> None:
        self.patch(
            (network.shell, "output", self.output),
            (network.net, "address", lambda nic: f"of {nic}"),
            (network.eap, "warning", lambda _: "W1\nW2"),
            (network.eap, "missing", lambda _, mode: f"no {mode}"),
        )
        none = self.facts("")
        none.network.wifi = []
        self.assertEqual(network.wifi_status(none), "no adapter")
        self.assertEqual(network.wifi_status(self.facts("")), "not read: iw does not answer")
        link = "Connected to aa\n\tSSID: n\n\tsignal: -50 dBm\n"
        said = "connected to n, signal -50 dBm, IP of wl0"
        self.assertEqual(network.wifi_status(self.facts(link)), said)
        for security in ("peap", "tls"):
            with_eap = said.replace("n, ", f"n (802.1X {security.upper()}, W1, W2), ")
            self.assertEqual(network.wifi_status(self.facts(link, WIFI_SECURITY=security)), with_eap)
        self.assertEqual(network.wifi_status(self.facts("Not connected.")), "off")
        on = self.facts("Not connected.", WIFI="on", WIFI_SSID="n")
        self.assertEqual(network.wifi_status(on), "on but NOT connected (n)")
        on = self.facts("Not connected.", WIFI="on", WIFI_SSID="n", WIFI_SECURITY="tls")
        self.assertEqual(
            network.wifi_status(on),
            "on but NOT connected (n) (802.1X TLS, W1, W2): 802.1X settings incomplete, no tls",
        )

    def test_the_networks_it_knows(self) -> None:
        self.patch((network.wifi, "known_names", lambda: ["d"]))
        facts = self.facts("", WIFI_SSID="m", WIFI_SSID_2="s")
        self.assertEqual(network.wifi_networks(facts), "main: m; settings: s; device: d")
        self.patch((network.wifi, "known_names", list))
        self.assertEqual(network.wifi_networks(self.facts("")), "")


class About(Room):
    def test_the_updates_of_debian(self) -> None:
        log = (
            "2026-01-01 10:00:00,1 INFO Starting unattended upgrades script\n"
            "2026-01-01 10:00:01,1 INFO Packages that will be upgraded: a b\n"
            "2026-01-02 10:00:00,1 INFO Starting unattended upgrades script dry-run"
        )
        self.assertEqual(about.unattended(log), ("2026-01-01 10:00:00", "2026-01-01 10:00:00 (2 packages)"))
        self.assertEqual(about.unattended(""), ("never", "never"))
        self.patch((about, "UNATTENDED", self.room / "log"))
        facts = about.Facts.__new__(about.Facts)
        self.assertEqual(facts.unattended, ("never", "never"))

    def test_the_errors_of_this_start_and_the_login_of_the_folder(self) -> None:
        ran = Commands({"journalctl": (0, "a\nb\n")})
        self.patch((about.shell, "run", ran))
        facts = about.Facts.__new__(about.Facts)
        self.assertEqual(facts.journal_errors, ["a", "b"])
        ran.answers["journalctl"] = (1, "")
        with self.assertRaisesRegex(OSError, "did not answer"):
            _ = about.Facts.__new__(about.Facts).journal_errors  # read for what it does
        self.patch((about.secret, "Secret", lambda _: mock.Mock(path=lambda: self.room / "none")))
        self.assertEqual(about.Facts.__new__(about.Facts).folder_login, "")


class Status(Room):
    def test_the_values_and_their_order(self) -> None:
        names = [name for name, _ in status.VALUES]
        signin = ["SIGNIN_TPM", "SIGNIN_LOCKOUT", "SIGNIN_FP", "SIGNIN_FAILS", "SIGNIN_BLOCKED", "SIGNIN_PEOPLE"]
        self.assertEqual(names[-6:], signin)

    def test_units_account_and_keys(self) -> None:
        ran = Commands({"systemctl": (0, "a.service loaded\n\nb.timer failed\n")})
        self.patch((status.shell, "run", ran))
        self.assertEqual(status.failed_units(NO_FACTS), "a.service b.timer ")
        ran.answers["systemctl"] = (0, "")
        self.assertEqual(status.failed_units(NO_FACTS), "none")
        for login, said in (
            ("", "none"),
            ("username=u\n", "u"),
            ("username=u\ndomain=D\n", "D\\u"),
            ("domain=D\n", "D\\none"),
            ("username=u@d\ndomain=D\n", "u@d"),
            ("username=E\\u\ndomain=D\n", "E\\u"),
        ):
            self.assertEqual(status.account(mock.Mock(folder_login=login)), said, login)
        site = mock.Mock(fingerprints=("aa", "bb"))
        project = mock.Mock(fingerprints=("cc", "dd"))
        self.patch((status.signed, "site", lambda: site), (status.signed, "project", lambda: project))
        read = dict(status.VALUES)
        keys = [read[n](NO_FACTS) for n in ("SITE_KEY", "SITE_KEY_PQ", "PROJECT_KEY_PQ")]
        self.assertEqual(keys, ["aa", "bb", "dd"])
        site.fingerprints = project.fingerprints = ("", "")
        self.assertEqual([read[n](NO_FACTS) for n in ("SITE_KEY", "SITE_KEY_PQ", "PROJECT_KEY_PQ")], ["none"] * 3)

    def test_the_files_of_the_state_and_the_restart_to_do(self) -> None:
        self.patch((status.paths, "STATE", self.room), (status, "REBOOT_REQUIRED", self.room / "reboot"))
        self.patch((status.central, "PENDING", self.room / "pending"))
        read = dict(status.VALUES)
        self.assertEqual(status.state_file("x", "none")(NO_FACTS), "none")
        self.assertEqual((read["JOBS"](NO_FACTS), read["LOCAL_PENDING"](NO_FACTS)), ("", ""))
        self.assertEqual(read["REBOOT_REQUIRED"](NO_FACTS), "no")
        (self.room / "reboot").write_text("")
        self.assertEqual(read["REBOOT_REQUIRED"](NO_FACTS), "yes")

    def test_the_address_and_the_vpn(self) -> None:
        read = dict(status.VALUES)
        self.assertEqual(read["IP"](mock.Mock(address="")), "none")
        self.patch((status.shell, "output", self.output))
        self.said["run"] = "key\n"
        for vpn, said in (("wireguard", "key"), ("openvpn", None)):
            self.assertEqual(status.vpn_public_key(mock.Mock(settings=settings({"VPN": vpn}))), said)

    def test_the_settings_without_secrets(self) -> None:
        self.patch((status, "VALUES", ()), (status.paths, "STATE", self.room))
        self.patch(
            (status.events, "once", lambda *_: None), (status.events, "read", lambda: [str(n) for n in range(20)])
        )
        keys = ["HOSTNAME", status.pin.KEY, "BROKER"]
        layers = mock.Mock(keys=keys, get=lambda k: "v")
        self.patch((status.pin, "is_set", lambda _: True))
        facts = mock.Mock(settings=layers, journal_errors=[str(n) for n in range(8)])
        said = status.collect(facts)
        head = f"CFG_{status.pin.KEY}=(set)\nCFG_BROKER=v\n\n--- last system errors (current boot)\n3\n4\n5\n6\n7\n"
        self.assertEqual(said, head + "\n--- last events\n" + "".join(f"{n}\n" for n in range(5, 20)))
        self.patch((status.pin, "is_set", lambda _: False))
        self.assertIn(f"CFG_{status.pin.KEY}=\n", status.collect(facts))


if __name__ == "__main__":
    unittest.main()
