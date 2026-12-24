"""The switch to networkd and back: every path, with a machine that does nothing but note what is asked of it."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr.net import migrate, migrate_device
from otr.net.migrate_device import Reach

ALL = Reach(True, True, frozenset({"fs:445"}))


class Fake:
    def __init__(
        self,
        record: str = "",
        *,
        old: bool = True,
        version: str = "0.5.0",
        before: Reach = ALL,
        after: Reach = ALL,
        problem: str = "",
        lacking: str = "",
    ) -> None:
        self.lacking = lacking
        self.kept, self.old, self.version, self.problem = record, old, version, problem
        self.answers = [before, after]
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


if __name__ == "__main__":
    unittest.main()
