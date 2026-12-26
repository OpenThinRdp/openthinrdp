"""The status of the device, value by value: what the manager reads."""

import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import hardware
from otr.report import about, machine, network, probe, session, status, summary
from recorder import Commands, settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.said: dict[str, str] = {}

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def output(self, program: object, *_: object, **__: object) -> str:
        return self.said.get(Path(str(program)).name, "")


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
        said = machine.peripherals(None).split("; ")[:-1]
        self.assertEqual([line.split()[0] for line in said], list(kinds.values()))

    def test_the_class_of_the_first_interface_and_serial_adapters(self) -> None:
        self.usb = [self.device("00", "07"), self.device("ef", "0e"), self.device("00"), self.device("ff")]
        self.usb.append(self.device("ff", name="a;b"))
        (self.usb[-1].path / f"{self.usb[-1].path.name}:1.0/ttyUSB0").mkdir(parents=True)
        self.usb[-1] = hardware.Usb(self.usb[-1].path, "3:4", "a;b", "ff", ())
        self.assertEqual(
            machine.peripherals(None),
            "printer 1:2 n; camera 1:2 n; other 1:2 n; other 1:2 n; serial 3:4 ab; ",
        )

    def test_what_is_plugged_and_shown(self) -> None:
        self.assertEqual((machine.monitors(None), machine.webcam(None), machine.usb(None)), ("none", "none", ""))
        self.patch((hardware, "screens", lambda: ["A", "B"]), (hardware, "usb", lambda: ["x", "y"]))
        self.files[str(hardware.SYS / "class/video4linux/video0")] = "cam"
        self.assertEqual((machine.monitors(None), machine.webcam(None), machine.usb(None)), ("A  B  ", "cam", "x; y; "))

    def test_numbers(self) -> None:
        self.patch((hardware, "memory", lambda: {"MemTotal": 4096 * 1024, "MemAvailable": 1024 * 1024}))
        self.patch((machine.os, "sched_getaffinity", lambda _: {0, 1, 2, 3}))
        self.files[str(hardware.PROC / "loadavg")] = "9 1.00 3"
        self.assertEqual(machine.ram(None), "3072 / 4096 MB")
        self.assertEqual(machine.cpu_load(None), "25% (1.00 / 4)")
        self.files[str(hardware.PROC / "loadavg")] = "9 0.02 3"
        self.assertEqual(machine.cpu_load(None), "1% (0.02 / 4)")
        self.assertEqual(machine.disk_free(None), "")
        self.said["df"] = "Filesystem Size Used Avail Use% Mounted\n/dev/x 9G 1G 7G 13% /\n"
        self.assertEqual(machine.disk_free(None), "7G")
        self.assertEqual(machine.next_power_on(None), "none")
        self.files[str(hardware.SYS / "class/rtc/rtc0/wakealarm")] = "0"
        when = machine.time.strftime("%a %d/%m %H:%M", machine.time.localtime(0))
        self.assertEqual(machine.next_power_on(None), when)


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
            (self.facts(**{line: "1 2 3 4 5 6 1"}), "udp"),
            (self.facts(**{line: "1 2 3 4 5 6 0"}), "tcp"),
        ):
            self.assertEqual(session.transport(facts), f"auto (in use: {said})")

    def test_the_computer_of_the_session(self) -> None:
        name = session.paths.SESSION_SERVER
        self.patch((session.shell, "output", lambda *a, **k: self.asked.append((a, k)) or self.said.get("getent", "")))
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
        self.assertEqual(session.quality(self.facts(**{line: "3 1000 0 250 0 0 1"})), "33.3 ms 2 kbit/s")
        asked: list[int] = []
        facts = self.facts()
        facts.kiosk = lambda name, last: asked.append(last) or ""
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
        log = "\n".join(
            (
                "2026-01-01 10:00:00,1 INFO Starting unattended upgrades script",
                "2026-01-01 10:00:01,1 INFO Packages that will be upgraded: a b",
                "2026-01-02 10:00:00,1 INFO Starting unattended upgrades script dry-run",
            )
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
            about.Facts.__new__(about.Facts).journal_errors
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
        self.assertEqual(status.failed_units(None), "a.service b.timer ")
        ran.answers["systemctl"] = (0, "")
        self.assertEqual(status.failed_units(None), "none")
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
        keys = [read[n](None) for n in ("SITE_KEY", "SITE_KEY_PQ", "PROJECT_KEY_PQ")]
        self.assertEqual(keys, ["aa", "bb", "dd"])
        site.fingerprints = project.fingerprints = ("", "")
        self.assertEqual([read[n](None) for n in ("SITE_KEY", "SITE_KEY_PQ", "PROJECT_KEY_PQ")], ["none"] * 3)

    def test_the_files_of_the_state_and_the_restart_to_do(self) -> None:
        self.patch((status.paths, "STATE", self.room), (status, "REBOOT_REQUIRED", self.room / "reboot"))
        self.patch((status.central, "PENDING", self.room / "pending"))
        read = dict(status.VALUES)
        self.assertEqual(status.state_file("x", "none")(None), "none")
        self.assertEqual((read["JOBS"](None), read["LOCAL_PENDING"](None)), ("", ""))
        self.assertEqual(read["REBOOT_REQUIRED"](None), "no")
        (self.room / "reboot").write_text("")
        self.assertEqual(read["REBOOT_REQUIRED"](None), "yes")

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


class Values(Room):
    def test_the_lines_of_the_values_read_from_the_system(self) -> None:
        said = {"uptime": "up 2 days\n", "systemd-analyze": "Startup = 9.5s\nmore = 1s\n", "timedatectl": "yes\n"}
        self.patch((status.shell, "output", lambda *a, **_: said[a[0]]))
        of = dict(status.VALUES)
        self.assertEqual((of["UPTIME"](None), of["BOOT_TIME"](None), of["TIME_SYNC"](None)), ("2 days", "9.5s", "yes"))
        facts = mock.Mock(unattended=("checked", "updated"))
        self.assertEqual((of["LAST_UPDATE_CHECK"](facts), of["LAST_UPDATE"](facts)), ("checked", "updated"))
        source = self.room / "branding/source"
        self.patch((status.paths, "STATE", self.room))
        self.assertEqual(status.branding(None), "logo=image splash=image")
        source.parent.mkdir()
        source.write_text("logo=common\nsplash=device\n")
        self.assertEqual(status.branding(None), "logo=common splash=device")

    def test_a_value_that_cannot_be_read_never_stops_the_report(self) -> None:
        def broken(error: Exception) -> Any:
            def read(_facts: object) -> str:
                raise error

            return read

        kinds = (OSError("o"), ValueError("v"), KeyError("k"), IndexError("i"))
        values = [(type(e).__name__, broken(e)) for e in kinds]
        values += [("NONE", lambda _: None), ("A", lambda _: "1")]
        self.patch((status, "VALUES", values), (status.paths, "STATE", self.room), (status.events, "once", mock.Mock()))
        facts = mock.Mock()
        facts.settings.keys = []
        lines = list(status.values(facts))
        self.assertEqual(lines, ["OSError=", "ValueError=", "KeyError=", "IndexError=", "A=1"])

    def test_session_line_and_the_name_of_the_server(self) -> None:
        self.patch((session.shell, "output", lambda *a, **_: "192.0.2.1 server\n"))
        facts = mock.Mock(in_session=True)
        facts.kiosk.return_value = "192.0.2.1:3389"
        self.assertEqual(session.session_server(facts), "server")
        facts.kiosk.return_value = "1 100 0 0 0 0"
        self.assertEqual(session.quality(facts), "10.0 ms 0 kbit/s")
        facts.kiosk.return_value = "0 100 0 0 0 0"
        self.assertIsNone(session.quality(facts))

    def test_the_test_of_the_folder_asks_the_pin(self) -> None:
        self.patch((probe, "started_by_kiosk", lambda: True), (probe.pin, "check", mock.Mock()))
        probe.pin.check.return_value.value = "PIN_WRONG"
        self.assertEqual(probe.test({}, mock.Mock()), ("PIN_WRONG", ""))


class Summary(Room):
    def test_the_columns(self) -> None:
        names = "STATE HOSTNAME IP MAC NETWORK DEFAULT_USER SESSION UPDATED TIME_SYNC MONITORS FAILED_UNITS "
        self.assertEqual(" ".join(summary.COLUMNS), names + "SOFTWARE FREERDP CENTRAL_CONFIG")
        self.assertEqual((summary.MOST_STATUS, summary.MOST_SUMMARY), (65536, 16 * 1048576))

    def test_no_formula_in_a_cell(self) -> None:
        for value in ("=1", "+1", "@a", "-1"):
            self.assertEqual(summary.cell(value), f'"\'{value}"')
        self.assertEqual(summary.cell('a"'), '"a"""')

    def state(self, minutes: int, failed: str = "none") -> str:
        now = 1_800_000_000
        report = {"UPDATED_UTC": summary.time.strftime(summary.events.UTC, summary.time.gmtime(now - minutes * 60))}
        report["FAILED_UNITS"] = failed
        return summary.row(report, now).split(";")[0].strip('"')

    def test_the_state_of_a_device(self) -> None:
        self.assertEqual(self.state(15), "ok")
        self.assertEqual(self.state(16), "NOT UPDATED for 16 min (off or offline)")
        self.assertEqual(self.state(-15), "ok")
        self.assertEqual(self.state(-16), "CLOCK WRONG, 16 min ahead")
        self.assertEqual(self.state(0, "x"), "FAILED units")
        self.assertEqual(self.state(0, ""), "ok")

    def test_due(self) -> None:
        share = mock.Mock(root=self.room)
        (self.room / "status").mkdir()
        now = 1_800_000_000.0
        own = {"HOSTNAME": "pc", "IP": "1"}
        self.assertTrue(summary.due(share, own, now))
        mine, table = self.room / "status/pc.txt", self.room / "status/SUMMARY.csv"
        mine.write_text("")
        table.write_text(f"head\n{summary.row(own, now)}\n")
        self.patch((summary.conf, "Layers", lambda: mock.Mock(report_minutes=lambda: 2)))
        for age, due in ((59, False), (60, True)):
            os.utime(table, (now, now))
            os.utime(mine, (now + age, now + age))
            self.assertEqual(summary.due(share, own, now), due, age)
        os.utime(mine, (now, now))
        self.assertTrue(summary.due(share, {**own, "IP": "2"}, now))
        self.assertTrue(summary.due(share, {**own, "HOSTNAME": "pc", "MAC": "m"}, now))

    def test_the_sessions_elsewhere(self) -> None:
        kept: list[list[dict[str, str]]] = []
        now = 1_800_000_000.0
        stamp = lambda ago: summary.time.strftime(summary.events.UTC, summary.time.gmtime(now - ago * 60))
        reports = [{"HOSTNAME": str(m), "UPDATED_UTC": stamp(m)} for m in (10, -10, 11, 0)]
        self.patch(
            (summary, "_reports", lambda _: reports),
            (summary, "due", lambda *_: False),
            (summary.elsewhere, "keep", kept.append),
            (summary.time, "time", lambda: now),
        )
        summary.write(None, "HOSTNAME=0\n")
        self.assertEqual([r["HOSTNAME"] for r in kept[0]], ["10", "-10"])


class Probe(Room):
    def test_what_mount_said(self) -> None:
        said: list[str] = []
        self.patch((probe.events, "event", said.append))
        folder = self.room / "m"
        folder.mkdir()
        judge = lambda code, error="": probe.judge("//s/f", folder, code, error)
        self.assertEqual(judge(0), ("SHARE_TEST_NOCONFIG", ""))
        (folder / "config").mkdir()
        self.assertEqual(judge(0), ("SHARE_TEST_OK", ""))
        self.assertEqual(judge(1), ("SHARE_TEST_HOST", ""))
        self.assertIn("(no answer in 20 s)", said[-1])
        self.assertEqual(judge(1, "x\n" + "y" * 200), ("SHARE_TEST_OTHER", "y" * 160))
        self.assertIn("(x\n", said[-1])
        self.assertEqual(probe.judge("//s/f", folder / "none", 0, ""), ("SHARE_TEST_AUTH", ""))

    def test_read_and_unmounted_at_once(self) -> None:
        done: list[str] = []
        self.patch(
            (probe.paths, "RUN", self.room),
            (probe.share, "mount", lambda *a: done.append(a[3]) or mock.Mock(returncode=1, stdout="boom\n")),
            (probe.shell, "succeeds", lambda *c: done.append(c[0]) or True),
            (probe.events, "event", lambda _: None),
        )
        who = probe.Account("u", "p", "d")
        with self.assertRaises(AttributeError):
            who.user = "x"  # type: ignore[misc]
        self.assertEqual(probe.read("//s/f", who), ("SHARE_TEST_OTHER", "boom"))
        self.assertEqual(done, ["ro", "mountpoint", "umount"])
        self.patch((probe.shell, "succeeds", lambda *c: done.append(c[0]) and False))
        done.clear()
        probe.read("//s/f", who)
        self.assertEqual(done, ["ro", "mountpoint"])

    def test_the_form(self) -> None:
        self.patch((probe, "started_by_kiosk", lambda: False), (probe, "Device", lambda: mock.Mock(folder_login="")))
        self.assertEqual(probe.test({"MGMT_SHARE": "x"}, settings({})), ("SHARE_TEST_NONE", ""))
        self.assertEqual(probe.test({"MGMT_SHARE": "\\\\s\\f"}, settings({})), ("SHARE_TEST_NOACCOUNT", ""))
        typed = "MGMT_SHARE=//s/f\nLANGUAGE=it\n"
        for key, code in (("SHARE_TEST_OK", 0), ("SHARE_TEST_NOCONFIG", 0), ("SHARE_TEST_AUTH", 1)):
            with (
                mock.patch.object(probe.sent, "typed", return_value=typed),
                mock.patch.object(probe.conf, "Layers", lambda: settings({})),
                mock.patch.object(probe, "test", lambda *_: (key, "d")),
                mock.patch.object(probe.texts, "Texts", lambda _: mock.Mock(say=lambda k, d: k)),
                mock.patch("builtins.print") as shown,
            ):
                self.assertEqual(probe.main(), code)
            shown.assert_called_once_with(key)


if __name__ == "__main__":
    unittest.main()
