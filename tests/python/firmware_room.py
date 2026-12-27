"""What the tests of test_firmware*.py share."""

import subprocess
from typing import Any
from unittest import mock

import debs
from otr import apt, device, events, hardware, paths, shell
from otr.firmware import by_hand, catalog, drivers, from_stick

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

    def __call__(self, *command: str, **more: Any) -> subprocess.CompletedProcess[str]:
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
        self.run_dir, self.history = self.folder / "run", self.folder / "history"
        for folder in (
            self.run_dir,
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
            (paths, "RUN", self.run_dir),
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
