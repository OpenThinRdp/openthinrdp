"""The switch to networkd and back: every path, with a machine that does nothing but note what is asked of it."""

import dataclasses
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import places
from fakes import layers
from otr import conf
from otr.net import apply, migrate, migrate_device
from otr.net.migrate_device import Reach

ALL = Reach(True, True, frozenset({"fs:445"}))


@dataclasses.dataclass
class Fake:
    noted: str = ""  # what the record says
    old: bool = dataclasses.field(default=True, kw_only=True)
    version: str = dataclasses.field(default="0.5.0", kw_only=True)
    before: Reach = dataclasses.field(default=ALL, kw_only=True)
    after: Reach = dataclasses.field(default=ALL, kw_only=True)
    problem: str = dataclasses.field(default="", kw_only=True)
    lacking: str = dataclasses.field(default="", kw_only=True)

    def __post_init__(self) -> None:
        self.kept = self.noted
        self.answers = [self.before, self.after]
        self.done: list[str] = []
        self.said: list[str] = []

    def record(self) -> str:
        return self.kept

    def keep(self, record: str) -> None:
        self.kept = record

    def event(self, text: str) -> None:
        self.said.append(text)

    def has_old(self) -> bool:
        return self.old

    def older(self, version: str) -> bool:
        return self.version < version

    def reach(self, wanted: Reach | None) -> Reach:
        return self.answers.pop(0)

    def prepare(self) -> str:
        return self.lacking

    def to_new(self) -> str:
        self.done.append(f"new ({self.kept or 'nothing kept'})")
        return self.problem

    def to_old(self) -> None:
        self.done.append("old")


class Boot(unittest.TestCase):
    def test_every_start(self) -> None:
        tried, back = "new (trying 0.5.0)", "old"
        for name, machine, done, record in (
            ("switched", Fake(), [tried], "new 0.5.0"),
            ("no network now: nothing touched", Fake(before=Reach()), [], ""),
            (
                "new one has no address",
                Fake(after=Reach()),
                [tried, back],
                "failed 0.5.0 no address, the gateway does not answer, fs:445 not reached",
            ),
            ("a server lost", Fake(after=Reach(True, True)), [tried, back], "failed 0.5.0 fs:445 not reached"),
            (
                "a package not to be had: tried again at the next start",
                Fake(lacking="systemd-resolved: no Internet"),
                [],
                "",
            ),
            (
                "could not start",
                Fake(problem="networkd did not start"),
                [tried, back],
                "failed 0.5.0 networkd did not start",
            ),
            ("no gateway before, none wanted", Fake(before=Reach(True), after=Reach(True)), [tried], "new 0.5.0"),
            (
                "cut off in the middle",
                Fake("trying 0.5.0"),
                [back],
                "failed 0.5.0 it was cut off before it was checked",
            ),
            ("failed with this version", Fake("failed 0.5.0 why"), [], "failed 0.5.0 why"),
            ("failed with another one", Fake("failed 0.4.9 why"), [tried], "new 0.5.0"),
            ("made for networkd", Fake(old=False), ["new (nothing kept)"], "new 0.5.0"),
            ("already switched", Fake("new 0.5.0"), [], "new 0.5.0"),
            ("a later version", Fake("new 0.5.0", version="0.6.0"), [], "new 0.5.0"),
            ("an older one", Fake("new 0.5.0", version="0.4.7"), [back], ""),
            ("an older one, at the next start too", Fake(version="0.4.7"), [], ""),
            ("an older one, ifupdown gone", Fake("new 0.5.0", version="0.4.7", old=False), [], "new 0.5.0"),
        ):
            with self.subTest(name):
                migrate.boot(machine)
                self.assertEqual((machine.done, machine.kept), (done, record))

    def test_recover_only_undoes_a_switch_left_in_the_middle(self) -> None:
        for record, done in (("trying 0.5.0", ["old"]), ("new 0.5.0", []), ("failed 0.5.0 x", []), ("", [])):
            with self.subTest(record):
                machine = Fake(record)
                migrate.recover(machine)
                self.assertEqual(machine.done, done)

    def test_the_bus_is_read_again_once_resolved_is_installed(self) -> None:
        # without it the bus does not know the new account: every resolvconf of the old network waits 25 s, then fails
        with tempfile.TemporaryDirectory() as folder:
            said = Path(folder) / "said"
            for program in ("apt-get", "systemctl"):
                Path(folder, program).write_text(f'#!/bin/sh\necho "{program} $*" >> {said}\n')
                Path(folder, program).chmod(0o755)
            with (
                mock.patch.dict(os.environ, {"PATH": f"{folder}:{os.environ['PATH']}"}),
                mock.patch.object(migrate_device, "RESOLVED", Path(folder, "no")),
                mock.patch.object(migrate_device, "RESOLV_WAS", Path(folder, "was")),
                mock.patch.object(migrate_device.apt, "UPDATED", Path(folder, "updated")),
            ):
                self.assertEqual(migrate_device.Migrating().prepare(), "")
            lines = said.read_text().splitlines()
            install = max(
                n
                for n, line in enumerate(lines)
                if line.startswith("apt-get") and "install" in line and " -s " not in line
            )
            self.assertLess(install, lines.index("systemctl reload dbus"))

    def test_the_old_adapters_go_down_once(self) -> None:
        # stopping the units first runs two ifdown at a time, and dhcpcd logs an error for the second release
        called: list[str] = []

        def run(*words: str, **_: str) -> subprocess.CompletedProcess[str]:
            called.append(" ".join(words))
            return subprocess.CompletedProcess(words, 0, "", "")

        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(migrate_device, "run", run),
            mock.patch.object(migrate_device, "apply"),
            mock.patch.object(migrate_device, "vpn"),
            mock.patch.object(migrate_device, "RESOLV", Path(folder, "resolv.conf")),
            mock.patch.object(migrate_device.Migrating, "has_old", return_value=True),
        ):
            self.assertEqual(migrate_device.Migrating().to_new(), "")
        down, stop = (
            next(n for n, line in enumerate(called) if line.startswith(start)) for start in ("ifdown", "systemctl stop")
        )
        self.assertLess(down, stop)


class Files(unittest.TestCase):
    """Where the files of the adapters are, and which adapter has the fixed address."""

    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.netdir, self.aside, self.record = self.room / "network", self.room / "aside", self.room / "record"
        self.netdir.mkdir()
        self.record.write_text("failed 0.5.0 x")
        self.switched = False
        self.cable = "en0"
        self.ran: list[str] = []
        for owner, name, value in (
            (apply, "NETDIR", self.netdir),
            (apply, "ASIDE", self.aside),
            (apply, "RECORD", self.record),
            (apply, "switched", lambda: self.switched),
            (apply, "wired", lambda: ["en0", "en1"]),
            (apply, "carrier", lambda nic: nic == self.cable),
            (apply, "run", lambda *words: self.ran.append(" ".join(words))),
            (apply.shell, "checked", lambda _: True),
            (apply.events, "event", lambda _: None),
        ):
            patch = mock.patch.object(owner, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def fixed(self, address: str = "10.0.0.5") -> conf.Layers:
        return layers(NETMODE="static", IPADDR=address, NETMASK="255.255.255.0")

    def names(self, folder: Path) -> list[str]:
        return sorted(f.name for f in folder.glob("*"))

    def test_on_the_old_network_networkd_has_none_of_them(self) -> None:
        (self.netdir / "20-otr-wired.network").write_text("left by an older version")
        apply._networkd(self.fixed())
        self.assertEqual(self.names(self.netdir), [])
        self.assertIn("20-otr-wired.network", self.names(self.aside))
        self.assertFalse(self.record.exists(), "other settings: the switch is tried again")
        self.record.write_text("failed 0.5.0 x")
        apply._networkd(self.fixed())
        self.assertTrue(self.record.exists(), "the same settings: no other try")
        apply._networkd(self.fixed("10.0.0.6"))
        self.assertFalse(self.record.exists())
        self.assertEqual(self.ran, [])

    def test_the_way_back_takes_them_from_networkd(self) -> None:
        (self.netdir / "10-otr-fixed.network").write_text("x")
        with (
            mock.patch.object(migrate_device, "run"),
            mock.patch.object(migrate_device, "wired", return_value=[]),
            mock.patch.object(migrate_device, "wireless", return_value=[]),
            mock.patch.object(migrate_device.apt, "remove"),
            mock.patch.object(migrate_device.shell, "checked"),
            mock.patch.object(migrate_device, "RESOLV_WAS", self.room / "was"),
            mock.patch.object(migrate_device.apply, "WIFI_ON", self.room / "wifi-on"),
        ):
            migrate_device.Migrating().to_old()
        self.assertEqual((self.names(self.netdir), self.names(self.aside)), ([], ["10-otr-fixed.network"]))

    def test_an_image_made_for_networkd_has_its_files_before_the_record_says_so(self) -> None:
        with (
            mock.patch.object(migrate_device, "run", return_value=subprocess.CompletedProcess([], 0, "", "")),
            mock.patch.object(migrate_device, "vpn"),
            mock.patch.object(migrate_device, "RESOLV", self.room / "resolv.conf"),
            mock.patch.object(migrate_device.Migrating, "has_old", return_value=False),
            mock.patch.object(migrate_device.conf, "Layers", return_value=self.fixed()),
            mock.patch.object(apply.dot1x, "apply_all"),
        ):
            self.assertEqual(migrate_device.Migrating().to_new(), "")
        self.assertIn("10-otr-fixed.network", self.names(self.netdir))

    def test_the_fixed_address_follows_the_cable(self) -> None:
        self.switched = True
        with mock.patch.object(apply.conf, "Layers", return_value=self.fixed()):
            for cable, reloads in (("en0", 1), ("en0", 1), ("en1", 2)):
                self.cable = cable
                self.assertEqual(apply.main(["cable"]), 0)
                self.assertIn(f"Name={cable}\n", (self.netdir / "10-otr-fixed.network").read_text())
                self.assertEqual(self.ran.count("networkctl reload"), reloads)
            self.switched, self.cable = False, "en0"
            self.assertEqual(apply.main(["cable"]), 0)
            self.assertEqual(self.ran.count("networkctl reload"), 2)
        with mock.patch("sys.stderr"):
            self.assertEqual(apply.main([]), 2)


if __name__ == "__main__":
    unittest.main()
