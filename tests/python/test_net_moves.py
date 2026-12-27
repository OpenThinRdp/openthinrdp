"""The switch to networkd on the device itself, the files of the network and the Wi-Fi units: every command, in
order."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from fakes import layers
from otr.net import apply, migrate, migrate_device
from otr.net.migrate_device import Migrating, Reach
from recorder import Commands, settings

ALL = Reach(True, True, frozenset({"fs:445"}))


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.ran = Commands()
        self.said: list[str] = []
        self.values: dict[str, str] = {}
        self.wired, self.wireless = ["enp1s0"], ["wlan0"]

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def layers(self, *_: object) -> Any:
        return settings(self.values)


class Device(Room):
    def setUp(self) -> None:
        super().setUp()
        self.netdir, self.record = self.room / "netdir", self.room / "var/network"
        self.resolv, self.was = self.room / "resolv.conf", self.room / "resolv.before"
        self.done: list[str] = []
        self.has_resolved = self.room / "resolved.service"
        for module in (migrate_device, apply):
            self.patch((module, "run", self.ran), (module, "wired", lambda: self.wired))
            self.patch((module, "wireless", lambda: self.wireless))
        self.patch(
            (migrate_device, "RESOLV", self.resolv),
            (migrate_device, "RESOLV_WAS", self.was),
            (migrate_device, "RESOLVED", self.has_resolved),
            (migrate_device, "STUB", self.room / "stub"),
            (migrate_device, "RECORD", self.record),
            (migrate_device.conf, "Layers", self.layers),
            (migrate_device.events, "event", self.said.append),
            (migrate_device.apt, "refresh", lambda: self.done.append("apt update")),
            (migrate_device.apt, "add", lambda name: self.done.append(f"apt add {name}")),
            (migrate_device.apt, "remove", lambda name: self.done.append(f"apt remove {name}")),
            (migrate_device.apply, "apply", lambda _: self.done.append("apply")),
            (migrate_device.apply, "write", lambda _, folder: self.done.append(f"write {folder.name}")),
            (migrate_device.apply, "put_aside", lambda: self.done.append("aside")),
            (migrate_device.apply, "WIFI_ON", self.room / "wifi-on"),
            (migrate_device.apply, "NETDIR", self.netdir),
            (migrate_device.vpn, "apply", lambda _: self.done.append("vpn")),
            (migrate_device.shell, "checked", self.checked),
        )
        self.machine = Migrating()

    def checked(self, done: Any) -> bool:
        self.done.append(f"checked {done.args}")
        return not done.returncode

    def test_the_record(self) -> None:
        self.assertEqual(self.machine.record(), "")
        for text in ("new 0.5.0", "trying 0.5.0"):
            self.machine.keep(text)
            self.assertEqual((self.record.read_text(), self.machine.record()), (f"{text}\n", text))
        self.machine.event("said")
        self.assertEqual(self.said, ["said"])

    def test_there_is_an_old_network(self) -> None:
        interfaces = self.room / "interfaces"
        ifup = self.room / "ifup"
        ifup.write_text("")
        real = migrate_device.Path
        self.patch((migrate_device, "Path", lambda p: ifup if "ifup" in p else interfaces))
        for text, old in (("iface eth0 inet dhcp\n", True), ("iface lo inet loopback\n", False), ("# none", False)):
            interfaces.write_text(text)
            self.assertIs(self.machine.has_old(), old, text)
        interfaces.write_text("auto lo\niface eth0 inet static\n")
        ifup.unlink()
        self.assertFalse(self.machine.has_old())
        migrate_device.Path = real

    def test_older_than_this_version(self) -> None:
        self.machine.version = "0.5.0"
        self.assertEqual([self.machine.older(v) for v in ("0.4.0", "0.5.0", "0.6.0")], [False, False, True])

    def test_resolved_is_installed_once(self) -> None:
        self.resolv.write_text("nameserver 1.1.1.1\n")
        self.assertEqual(self.machine.prepare(), "")
        self.assertEqual(self.was.read_text(), "nameserver 1.1.1.1\n")
        self.assertEqual(self.done[:2], ["apt update", "apt add systemd-resolved"])
        self.assertEqual(
            self.ran.lines,
            [f"chattr -i {self.resolv}", "systemctl reload dbus", "systemctl restart systemd-resolved"],
        )
        self.assertEqual(self.done[2:], ["checked systemctl restart systemd-resolved"])
        self.resolv.write_text("changed")
        self.has_resolved.write_text("")
        self.done.clear()
        self.assertEqual((self.machine.prepare(), self.done), ("", []))
        self.assertEqual(self.was.read_text(), "nameserver 1.1.1.1\n")

    def test_resolved_that_cannot_be_had_is_said(self) -> None:
        refused = mock.Mock(side_effect=migrate_device.apt.Refused("no Internet"))
        self.patch((migrate_device.apt, "add", refused))
        self.assertEqual(self.machine.prepare(), "systemd-resolved: no Internet")
        self.assertEqual(self.ran.lines, [f"chattr -i {self.resolv}"])

    def test_to_the_new_network(self) -> None:
        self.patch((Migrating, "has_old", lambda _: True))
        self.resolv.write_text("x")
        self.assertEqual(self.machine.to_new(), "")
        units = "systemd-networkd.service systemd-resolved.service"
        self.assertEqual(
            self.ran.lines,
            [
                f"chattr -i {self.resolv}",
                "ifdown -a --force --exclude=lo",
                "systemctl stop networking.service ifup@*.service",
                "pkill -x dhcpcd",
                "systemctl mask networking.service ifup@.service",
                f"systemctl unmask {units}",
                f"systemctl enable --now {units}",
                "networkctl reload",
            ],
        )
        self.assertEqual(self.done, ["apply", "write netdir", "vpn"])
        self.assertEqual(str(self.resolv.readlink()), str(self.room / "stub"))

    def test_a_new_network_that_does_not_start(self) -> None:
        self.patch((Migrating, "has_old", lambda _: False))
        self.ran.answers["systemctl enable"] = (1, "")
        self.assertEqual(self.machine.to_new(), "networkd or resolved did not start")
        self.assertNotIn("ifdown -a --force --exclude=lo", self.ran.lines)
        self.assertEqual((self.done, self.resolv.is_symlink()), ([], False))

    def test_back_to_the_old_network(self) -> None:
        self.resolv.symlink_to(self.room / "stub")
        self.was.write_text("nameserver 1.1.1.1\n")
        (self.room / "wifi-on").write_text("")
        self.machine.to_old()
        self.assertEqual(
            self.ran.lines,
            [
                "systemctl disable --now systemd-networkd.socket systemd-networkd.service systemd-resolved.service",
                "systemctl stop openthinrdp-wifi@*.service",
                "systemctl unmask networking.service ifup@.service",
                "ip link del otr-wg",
                "ip addr flush dev enp1s0",
                "ip addr flush dev wlan0",
                "systemctl restart networking.service",
                "ifup -a --allow=hotplug",
                "systemctl start --no-block openthinrdp-boot.service",
            ],
        )
        self.assertEqual(
            self.done,
            [
                "aside",
                "apt remove systemd-resolved",
                "checked systemctl restart networking.service",
                "checked systemctl start --no-block openthinrdp-boot.service",
            ],
        )
        self.assertFalse((self.room / "wifi-on").exists())
        self.assertFalse(self.resolv.is_symlink())
        self.assertEqual((self.resolv.read_text(), self.was.exists()), ("nameserver 1.1.1.1\n", False))


class Measured(Room):
    def setUp(self) -> None:
        super().setUp()
        self.clock = 0.0
        self.open: set[tuple[str, int]] = {("fs", 445), ("broker", 3389)}
        self.knocked: list[tuple[str, int, float]] = []
        self.sent: list[tuple[bytes, object]] = []
        self.values = {"MGMT_SHARE": "//fs/otr", "BROKER": "broker"}
        self.ran.answers = {
            "ip -j -4 route show default": (0, '[{"dev": "tun0"}, {"dev": "enp1s0", "gateway": "192.0.2.1"}]'),
            "ip neigh show 192.0.2.1 dev enp1s0": (0, "192.0.2.1 lladdr aa REACHABLE"),
        }
        self.patch(
            (migrate_device, "run", self.ran),
            (migrate_device, "wired", lambda: self.wired),
            (migrate_device, "wireless", list),
            (migrate_device, "address", lambda nic: "192.0.2.5/24" if nic in self.wired else ""),
            (migrate_device.ports, "knock", self.knock),
            (migrate_device.conf, "Layers", self.layers),
            (migrate_device.time, "monotonic", lambda: self.clock),
            (migrate_device.time, "sleep", self.sleep),
            (migrate_device.socket, "socket", self.socket),
        )

    def sleep(self, seconds: float) -> None:
        self.clock += seconds

    def knock(self, host: str, port: int, wait: float) -> str:
        self.knocked.append((host, port, wait))
        return "open" if (host, port) in self.open else "off"

    @contextlib.contextmanager
    def socket(self, *kind: object):
        yield mock.Mock(sendto=lambda data, where: self.sent.append((data, where)))

    def test_what_is_reached_now(self) -> None:
        found = Migrating().reach(None)
        self.assertEqual(found, Reach(True, True, frozenset({"fs:445", "broker:3389"})))
        self.assertEqual(sorted(self.knocked), [("broker", 3389, 3), ("fs", 445, 3)])
        self.assertEqual((self.sent, self.clock), ([(b"", ("192.0.2.1", 9))], 0.2))

    def test_the_servers_of_the_settings(self) -> None:
        for values, servers in (({}, {}), ({"BROKER": "b:5"}, {"b:5": ("b", 5)}), ({"MGMT_SHARE": ""}, {})):
            self.assertEqual(migrate_device._servers(layers(**values)), servers, values)

    def test_who_does_not_answer_arp(self) -> None:
        for said, answers in (("x FAILED", False), ("x INCOMPLETE", False), ("", False), ("x STALE", True)):
            self.ran.answers["ip neigh show 192.0.2.1 dev enp1s0"] = (0, said)
            self.assertIs(migrate_device._answers("192.0.2.1", "enp1s0"), answers, said)
        self.assertTrue(migrate_device._answers("", "enp1s0"))
        failing = mock.MagicMock()
        failing.return_value.__enter__.return_value.sendto.side_effect = OSError
        self.patch((migrate_device.socket, "socket", failing))
        self.ran.answers["ip neigh show 192.0.2.1 dev enp1s0"] = (0, "x STALE")
        self.assertFalse(migrate_device._answers("192.0.2.1", "enp1s0"))

    def test_no_route_and_no_address(self) -> None:
        self.ran.answers["ip -j -4 route show default"] = (0, "")
        self.wired = []
        self.assertEqual(migrate_device._measure({}), Reach(False, False, frozenset()))

    def test_waited_for_a_minute(self) -> None:
        self.open = set()
        found = Migrating().reach(None)
        self.assertEqual((found.servers, self.clock), (frozenset(), 0.2))  # no server is waited for without a wish
        self.ran.answers["ip -j -4 route show default"] = (0, "[]")
        self.clock = 0.0
        self.assertFalse(Migrating().reach(None).gateway)
        self.assertEqual(self.clock, 60)

    def test_only_what_was_reached_before_is_tried(self) -> None:
        found = Migrating().reach(Reach(servers=frozenset({"fs:445"})))
        self.assertEqual((found.servers, self.knocked), (frozenset({"fs:445"}), [("fs", 445, 3)]))
        self.open, self.clock = set(), 0.0
        Migrating().reach(Reach(servers=frozenset({"fs:445"})))
        self.assertGreaterEqual(self.clock, 60)

    def test_an_address_is_not_enough(self) -> None:
        self.ran.answers["ip -j -4 route show default"] = (0, "[]")
        Migrating().reach(None)
        self.assertEqual(self.clock, 60)


class Told(unittest.TestCase):
    def machine(self, record: str, **more: object) -> mock.Mock:
        machine = mock.Mock(version="0.5.0", **more)
        machine.record.return_value = record
        return machine

    def said(self, machine: mock.Mock) -> list[str]:
        return [c.args[0] for c in machine.event.call_args_list]

    def test_every_change_is_told(self) -> None:
        older = self.machine("new 0.6.0", **{"older.return_value": True, "has_old.return_value": True})
        migrate.boot(older)
        self.assertEqual(self.said(older), ["network: back on ifupdown, this version (0.5.0) is from before networkd"])
        for before, lacking, told in (
            (Reach(), "", "network: no network at this start, the switch to networkd waits for the next one"),
            (ALL, "no apt", "network: still on ifupdown, where its settings cannot be changed: no apt"),
            (ALL, "", "network: now on systemd-networkd and resolved"),
        ):
            machine = self.machine("", **{"reach.return_value": before, "prepare.return_value": lacking})
            machine.to_new.return_value = ""
            migrate.switch(machine)
            self.assertEqual(self.said(machine), [told])
        failed = self.machine("trying 0.5.0")
        migrate.recover(failed)
        self.assertEqual(
            self.said(failed),
            [
                (
                    "network: the switch to networkd failed (it was cut off before it was checked): the old network is "
                    "back, tried again with the next version or when its settings change"
                )
            ],
        )

    def test_by_hand(self) -> None:
        for arguments, called in ((["boot"], "boot"), (["recover"], "recover")):
            with mock.patch.object(migrate, "Migrating") as machine, mock.patch.object(migrate, called) as done:
                self.assertEqual(migrate.main(arguments), 0)
                done.assert_called_once_with(machine.return_value)
        for record, shown in (("new 0.5.0", "new 0.5.0\n"), ("", "old (ifupdown)\n")):
            out = io.StringIO()
            with mock.patch.object(migrate, "Migrating") as machine, contextlib.redirect_stdout(out):
                machine.return_value.record.return_value = record
                self.assertEqual((migrate.main(["status"]), out.getvalue()), (0, shown))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(migrate.main(["x"]), 2)


class Files(Room):
    def setUp(self) -> None:
        super().setUp()
        self.netdir, self.aside, self.on = self.room / "netdir", self.room / "var/aside", self.room / "wifi-on"
        self.record = self.room / "record"
        self.switched, self.changed = True, []
        self.patch(
            (apply, "NETDIR", self.netdir),
            (apply, "ASIDE", self.aside),
            (apply, "WIFI_ON", self.on),
            (apply, "RECORD", self.record),
            (apply, "run", self.ran),
            (apply, "switched", lambda: self.switched),
            (apply, "wired", lambda: self.wired),
            (apply, "wireless", lambda: self.wireless),
            (apply, "carrier", lambda nic: nic == "enp2s0"),
            (apply.shutil, "which", lambda name: "/sbin/" + name),
            (apply.shell, "checked", lambda done: self.changed.append(done.args)),
            (apply.events, "event", self.said.append),
            (apply.text, "networks", lambda settings, nic: {"10-otr-a.network": f"{nic}\n"}),
        )

    def test_the_files_of_networkd(self) -> None:
        self.assertTrue(apply.write(layers(), self.netdir))
        self.assertFalse(apply.write(layers(), self.netdir))
        (self.netdir / "20-otr-old.network").write_text("x")
        (self.netdir / "other.network").write_text("x")
        self.assertTrue(apply.write(layers(), self.netdir))
        self.assertEqual(sorted(f.name for f in self.netdir.iterdir()), ["10-otr-a.network", "other.network"])

    def test_the_adapter_of_the_fixed_address(self) -> None:
        for adapters, mode, nic in (
            (["enp1s0", "enp2s0"], "static", "enp2s0"),
            (["enp1s0", "enp3s0"], "static", "enp1s0"),
            ([], "static", ""),
            (["enp2s0"], "dhcp", ""),
        ):
            self.wired = adapters
            self.assertEqual(apply._fixed_nic(layers(NETMODE=mode)), nic, (adapters, mode))

    def test_networkd_is_told_of_a_change_only(self) -> None:
        for _ in range(2):
            apply.follow(layers())
        self.assertEqual((self.ran.lines, self.changed), (["networkctl reload"], ["networkctl reload"]))

    def test_the_units_of_the_wifi(self) -> None:
        apply.wifi_units(layers(WIFI="on"))
        self.assertTrue(self.on.exists())
        apply.wifi_units(layers(WIFI="off"))
        self.assertFalse(self.on.exists())
        unit = "--no-block openthinrdp-wifi@wlan0.service"
        self.assertEqual(self.ran.lines, [f"systemctl start {unit}", f"systemctl stop {unit}"])
        self.assertEqual(self.changed, self.ran.lines)
        self.patch((apply.shutil, "which", lambda _: None))
        apply.wifi_units(layers(WIFI="on"))
        self.assertFalse(self.on.exists())

    def test_on_the_old_network_nothing_of_it_is_touched(self) -> None:
        self.switched = False
        self.record.write_text("failed")
        apply._networkd(layers())
        apply._wifi(layers(WIFI="on"))
        self.assertEqual((self.ran.lines, self.netdir.exists(), self.said), ([], False, []))
        self.assertTrue(self.record.exists())  # the first files of all are no new settings
        (self.aside / "10-otr-a.network").write_text("before\n")
        apply._networkd(layers())
        self.assertFalse(self.record.exists())
        self.assertEqual(self.said, ["network: the new settings take effect at the next start of the device"])

    def test_switched_the_files_and_the_units_follow(self) -> None:
        apply._networkd(layers())
        apply._wifi(layers())
        self.assertEqual(
            self.ran.lines, ["networkctl reload", "systemctl stop --no-block openthinrdp-wifi@wlan0.service"]
        )

    def test_a_cable_moved(self) -> None:
        self.patch((apply.conf, "for_a_program", self.layers))
        self.assertEqual((apply.main(["cable"]), self.ran.lines), (0, ["networkctl reload"]))
        self.switched = False
        self.assertEqual((apply.main(["cable"]), len(self.ran.lines)), (0, 1))
        self.switched = True
        self.patch((apply.conf, "for_a_program", lambda: None))
        self.assertEqual(apply.main(["cable"]), 1)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(apply.main([]), 2)


if __name__ == "__main__":
    unittest.main()
