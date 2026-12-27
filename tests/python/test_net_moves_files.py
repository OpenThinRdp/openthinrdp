"""The switch to networkd on the device itself, the files of the network and the Wi-Fi units: every command, in
order."""

import contextlib
import io
import unittest

from fakes import layers
from net_moves_room import Room
from otr.net import apply


class Files(Room):
    def setUp(self) -> None:
        super().setUp()
        self.netdir, self.aside, self.on = self.room / "netdir", self.room / "var/aside", self.room / "wifi-on"
        self.record = self.room / "record"
        self.switched = True
        self.changed: list[str] = []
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
