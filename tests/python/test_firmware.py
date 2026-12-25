"""The firmware of this hardware: which packages it is, what comes back from the mirror, what an installation keeps."""

import gzip
import runpy
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

import debs
from otr import apt, device, disk, events, hardware, paths, shell
from otr.firmware import by_hand, catalog, drivers, from_stick, installed, missing

KERNEL = "6.12.0-otrtest"
FIRMWARE = "usr/lib/firmware/"
PACKAGES = {
    "firmware-aaa": ("aaa/a.bin", "aaa/with space.bin.zst"),
    "firmware-bbb": ("bbb/b1.bin", "bbb/b2.bin.xz"),
    "firmware-ccc": ("ccc/c.bin",),
    "firmware-ddd": ("ddd/d.bin",),
    "firmware-carl9170": ("carl9170/k.bin",),  # on every device
    "firmware-sof-signed": ("intel/sof/sof-tgl.ri",),
}
DECLARED = {"drv_a": "aaa/a.bin\n", "drv_b": "bbb/b*.bin\n", "drv_dep": "ccc/c.bin\n"}
ALIASES = {"pci:v0000AAAAd01": "drv_a", "usb:v0000BBBBp02": "drv-b", "pci:v0000EEEEd01": "plain"}


class Kernel:
    """The answers of modinfo, modprobe and journalctl."""

    log = "r8169 0000:01:00.0: Direct firmware load for ccc/c.bin failed with error -2\nnothing to do with it\n"

    def __init__(self) -> None:
        self.run = shell.run

    def __call__(self, *command: str, **more) -> subprocess.CompletedProcess[str]:
        said = self.said(*command)
        return self.run(*command, **more) if said is None else subprocess.CompletedProcess(command, 0, said, "")

    def said(self, *command: str) -> str | None:
        match command:
            case ["modinfo", "-k", kernel, "-F", "firmware", *names] if kernel == KERNEL:
                return "".join(DECLARED.get(name, "") for name in names)
            case ["modinfo", "-F", "firmware", *names]:
                return "".join(DECLARED.get(name, "") for name in names)
            case ["modprobe", "-S", "6.12.0-otrtest", "-R", alias]:
                return ALIASES.get(alias, "")
            case ["modprobe", "-S", "6.12.0-otrtest", "--show-depends", name]:
                needed = ["drv-dep", name] if name == "drv-b" else [name]
                return "".join(f"insmod /lib/modules/{KERNEL}/kernel/{module}.ko.xz \n" for module in needed)
            case ["journalctl", *_]:
                return self.log
        return None


class Device(debs.Mirror):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.run, self.history = self.folder / "run", self.folder / "history"
        for folder in (
            self.run,
            self.history,
            self.folder / f"kernels/{KERNEL}",
            self.folder / "kernels/6.9.1-otrtest",
        ):
            folder.mkdir(parents=True)
        self.modules = self.folder / "modules"
        self.modules.write_text("".join(f"{name} 16384 0 - Live 0x0\n" for name in ("drv_a", "drv_b", "plain")))
        for target, name, value in (
            (shell, "run", Kernel()),
            (events, "event", self.said.append),
            (paths, "RUN", self.run),
            (apt, "UPDATED", self.folder / "updated"),
            (apt, "DAILY", self.folder / "daily"),
            (catalog, "CATALOG", self.folder / "catalog"),
            (drivers, "MODULES", self.modules),
            (by_hand, "REMOVED", self.folder / "by-hand"),
            (by_hand, "HISTORY", self.history),
            (from_stick, "KERNELS", self.folder / "kernels"),
            (hardware, "SYS", self.folder / "sys"),
            (device, "installed", lambda: True),
        ):
            self.replace(mock.patch.object(target, name, value))
        for name, theirs in PACKAGES.items():
            self.deb(name, files=[FIRMWARE + file for file in theirs])
        self.install(*PACKAGES)
        catalog.update(whole=True)

    def install(self, *names: str) -> None:
        debs.dpkg("-i", *(self.mirror / f"{name}_1_all.deb" for name in names))


class Running(Device):
    def needed(self) -> set[str]:
        running = drivers.loaded()
        return drivers.packages(drivers.declared(running) + drivers.not_found(), running, catalog.update())

    def changed(self, file: Path, *changes: tuple[str, str, str]) -> None:
        """An apt history: who, what, which package."""
        text = "".join(
            f"Start-Date: 2026-12-01\nCommandline: apt-get -o x\n{f'Requested-By: {who}\n' if who else ''}"
            f"{verb}: {name}:amd64 (1), other:amd64 (2)\nEnd-Date: 2026-12-01\n\n"
            for who, verb, name in changes
        ).encode()
        file.write_bytes(gzip.compress(text) if file.suffix == ".gz" else text)

    def test_what_the_hardware_uses(self) -> None:
        """Declared by its drivers, by a pattern too; looked for and not found; the packages of drivers that declare
        nothing."""
        self.assertEqual(self.needed(), {"firmware-aaa", "firmware-bbb", "firmware-ccc"})
        self.modules.write_text("snd_sof_pci_intel_tgl 1 0\nnouveau 1 0\n")
        self.assertEqual(self.needed(), {"firmware-ccc", "firmware-sof-signed", "firmware-nvidia-gsp"})

    def test_the_catalog_remembers_a_package_removed(self) -> None:
        debs.dpkg("--purge", "firmware-ddd")
        known = catalog.update()
        self.assertEqual((known["ddd/d.bin"], known["aaa/with space.bin"]), ("firmware-ddd", "firmware-aaa"))
        self.assertNotIn("aaa", known)

    def test_missing_comes_back_but_not_what_was_removed_by_hand(self) -> None:
        debs.dpkg("--purge", "firmware-aaa", "firmware-ccc")
        self.modules.write_text(self.modules.read_text() + "nouveau 1 0\n")  # its package is in no mirror here
        self.changed(
            self.history / "history.log", ("", "Purge", "firmware-ccc"), ("admin (1)", "Purge", "firmware-aaa")
        )
        missing.install()
        self.assertEqual(installed(), PACKAGES.keys() - {"firmware-aaa"})
        first, second, third = sorted(self.said)
        self.assertEqual(first, "firmware: installed for this hardware: firmware-ccc (in use from the next start)")
        self.assertEqual(second, "firmware: not in the Debian mirror: firmware-nvidia-gsp")
        self.assertIn("removed by hand, not installed again: firmware-aaa (apt-get install firmware-aaa)", third)
        missing.install()
        self.assertEqual(len(self.said), 3)  # once

    def test_a_log_of_apt_cut_by_a_power_cut_stops_nothing(self) -> None:
        self.changed(self.history / "history.log", ("admin (1)", "Purge", "firmware-aaa"))
        (self.history / "history.log.1.gz").write_bytes(gzip.compress(b"Start-Date: 2026-12-01\n" * 50)[:30])
        (self.history / "history.log.2.gz").write_bytes(b"\0" * 40)
        self.assertEqual(by_hand.removed(), {"firmware-aaa"})

    def test_the_catalog_follows_dpkg_whatever_the_clock_says(self) -> None:
        catalog.CATALOG.write_text("old\tfirmware-old\n")
        os.utime(catalog.CATALOG, (4e9, 4e9))  # written while the clock was years ahead
        self.assertIn("aaa/with space.bin", catalog.update())

    def test_a_removal_by_hand_outlives_the_history_until_it_is_undone(self) -> None:
        old = self.history / "history.log.10.gz"
        self.changed(old, ("admin (1)", "Purge", "firmware-aaa"), ("admin (1)", "Remove", "firmware-bbb"))
        self.assertEqual(by_hand.removed(), {"firmware-aaa", "firmware-bbb"})
        old.unlink()
        self.assertEqual(by_hand.removed(), {"firmware-aaa", "firmware-bbb"})
        self.changed(old, ("admin (1)", "Purge", "firmware-aaa"))
        self.changed(self.history / "history.log.9.gz", ("admin (1)", "Install", "firmware-aaa"))
        self.changed(self.history / "history.log", ("", "Install", "firmware-bbb"))
        self.assertEqual(by_hand.removed(), {"firmware-bbb"})

    def test_a_purge_typed_in_a_shell_of_root(self) -> None:
        history = "Start-Date: x\nCommandline: apt purge firmware-aaa\nPurge: firmware-aaa:all (1)\nEnd-Date: x\n"
        (self.history / "history.log").write_text(history)
        self.assertEqual(by_hand.removed(), {"firmware-aaa"})

    def test_a_firmware_that_cannot_be_had_is_no_failed_unit(self) -> None:
        debs.dpkg("--purge", "firmware-ccc")
        with mock.patch.object(apt, "refresh", return_value=False), mock.patch("sys.argv", ["firmware"]):
            try:
                runpy.run_module("otr.firmware", run_name="__main__")
            except SystemExit as end:
                self.assertFalse(end.code)
        self.assertEqual(self.said[-1], "firmware: missing: firmware-ccc, waiting for the Debian mirror")

    def test_why_it_cannot_be_had(self) -> None:
        debs.dpkg("--purge", "firmware-ccc")
        with mock.patch.object(disk, "RESERVE", 1 << 40):
            missing.install()
        self.assertRegex(self.said[-1], "^firmware: missing: firmware-ccc, not enough room on the disk: ")
        with mock.patch.object(apt, "refresh", return_value=False):
            missing.install()
        self.assertEqual(self.said[-1], "firmware: missing: firmware-ccc, waiting for the Debian mirror")

    def test_a_live_system_is_left_alone(self) -> None:
        debs.dpkg("--purge", "firmware-ccc")
        with mock.patch.object(device, "installed", return_value=False):
            missing.install()
        self.assertNotIn("firmware-ccc", installed())


class Installation(Device):
    """The disk has the records of every package and none of their files, which are on the stick."""

    def setUp(self) -> None:
        super().setUp()
        self.stick, self.disk = self.folder / "stick", Path("/usr/lib/firmware")
        for name in {file.split("/")[0] for theirs in PACKAGES.values() for file in theirs}:
            shutil.copytree(self.disk / name, self.stick / FIRMWARE / name)
            shutil.rmtree(self.disk / name)

    def on(self, *devices: str) -> None:
        for number, alias in enumerate(devices):
            folder = self.folder / f"sys/devices/pci0/{number}"
            folder.mkdir(parents=True)
            (folder / "modalias").write_text(f"{alias}\n")

    def has(self) -> set[str]:
        return {name for name, theirs in PACKAGES.items() if all((self.disk / file).is_file() for file in theirs)}

    def test_only_what_its_devices_use(self) -> None:
        self.on("pci:v0000AAAAd01", "usb:v0000BBBBp02", "platform:nothing-for-it")
        from_stick.install(self.stick)
        kept = {"firmware-aaa", "firmware-bbb", "firmware-ccc", "firmware-carl9170"}
        self.assertEqual((installed(), self.has()), (kept, kept))
        names = "firmware-aaa firmware-bbb firmware-carl9170 firmware-ccc"
        expected = f"firmware: installed for this hardware: {names}; left out: firmware-ddd firmware-sof-signed"
        self.assertEqual(self.said, [expected])

    def test_a_file_the_stick_cannot_give_leaves_its_package_to_the_mirror(self) -> None:
        self.on("pci:v0000AAAAd01", "usb:v0000BBBBp02")
        copy, bad = shutil.copy2, PACKAGES["firmware-aaa"][0]

        def read(source: Path, target: Path, **more: bool) -> object:
            if source.as_posix().endswith(bad):
                raise OSError(5, "Input/output error")
            return copy(source, target, **more)

        with mock.patch.object(from_stick.shutil, "copy2", read):
            from_stick.install(self.stick)
        self.assertNotIn("firmware-aaa", installed())
        self.assertLessEqual({"firmware-bbb", "firmware-ccc"}, installed() & self.has())
        self.assertIn("Input/output error", self.said[0])

    def test_a_virtual_machine_uses_none(self) -> None:
        self.on("pci:v0000EEEEd01")
        from_stick.install(self.stick)
        self.assertEqual((installed(), self.has()), ({"firmware-carl9170"}, {"firmware-carl9170"}))

    def test_all_of_it_when_the_hardware_cannot_be_told(self) -> None:
        from_stick.install(self.stick)
        self.assertEqual((installed(), self.has()), (PACKAGES.keys(), PACKAGES.keys()))
        self.assertIn("could not be told", self.said[0])

    def test_a_stick_that_cannot_be_read_leaves_nothing_broken_on_the_records(self) -> None:
        """A package recorded without its files would never be fetched again."""
        self.on("pci:v0000AAAAd01")
        with mock.patch("shutil.copy2", side_effect=OSError(5, "Input/output error")):
            from_stick.install(self.stick)
        self.assertEqual(installed(), set())
