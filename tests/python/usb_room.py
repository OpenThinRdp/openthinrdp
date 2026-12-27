"""What the tests of test_usb*.py share."""

import json
from pathlib import Path
from typing import Any

from fakes import Device
from otr import conf, hardware
from otr.usb import disks, eject, mount, stick

MIB = 1 << 20


class Plugged(Device):
    def setUp(self) -> None:
        super().setUp()
        self.sys, self.said, self.ran = self.folder / "sys", list[str](), list[str]()
        self.refused: set[str] = set()  # commands that fail
        for module in (mount, eject, stick):
            self.patch(module.events, "event", self.said.append)
        self.patch(hardware, "SYS", self.sys)
        self.patch(hardware, "PROC", self.folder)
        self.patch(mount.shell, "succeeds", self.succeeds)
        self.blocks: list[dict[str, Any]] = []  # what lsblk says
        self.patch(disks.shell, "output", self.lsblk)
        (self.folder / "mounts").write_text("")

    def lsblk(self, *_: str) -> str:
        return json.dumps({"blockdevices": self.blocks})

    def succeeds(self, *command: object, timeout: float | None = None) -> bool:
        line = " ".join(map(str, command))
        self.ran.append(line)
        return line not in self.refused

    def _interfaces(self, real: Path, port: str, interfaces: tuple[str, ...]) -> None:
        for number, interface in enumerate(interfaces):
            folder = real / f"{port}:1.{number}"
            folder.mkdir()
            kind, _, protocol = interface.partition("/")
            (folder / "bInterfaceClass").write_text(f"{kind}\n")
            (folder / "bInterfaceProtocol").write_text(f"{protocol}\n")

    def _disk_of(self, real: Path, disk: str) -> None:
        (real / f"host/block/{disk}/{disk}1").mkdir(parents=True)
        for name in (disk, f"{disk}1"):
            (self.sys / "class/block").mkdir(parents=True, exist_ok=True)
            (self.sys / "class/block" / name).symlink_to(next(real.rglob(name)))

    def plug(self, port: str, ident: str, *interfaces: str, disk: str = "") -> Path:
        """INTERFACES: class/protocol. The hub port is a folder next to it, as in the kernel."""
        real = self.sys / "devices/pci0/usb1" / port
        real.mkdir(parents=True)
        for name, value in zip(("idVendor", "idProduct"), ident.split(":")):
            (real / name).write_text(f"{value}\n")
        (real / "bDeviceClass").write_text("00\n")
        self._interfaces(real, port, interfaces)
        if disk:
            self._disk_of(real, disk)
        switch = self.sys / f"devices/pci0/usb1/1-0:1.0/usb1-port{port[-1]}"
        switch.mkdir(parents=True)
        (switch / "disable").write_text("0\n")
        (real / "port").symlink_to(switch)
        listed = self.sys / "bus/usb/devices"
        listed.mkdir(parents=True, exist_ok=True)
        (listed / port).symlink_to(real)
        return switch / "disable"

    def layers(self, **given: str) -> conf.Layers:
        settings = conf.Layers(())
        settings.layers = [given]
        return settings


def block(name: str, *mounts: str, on: tuple[object, ...] = (), tran: str = "usb") -> dict[str, Any]:
    """One of lsblk: its mounts, and what is on it (partitions, LUKS, LVM)."""
    found = {"name": f"/dev/{name}", "type": "disk", "tran": tran, "size": 8 * MIB, "model": "x"}
    mounted: list[str | None] = [*mounts] or [None]
    return found | {"mountpoints": mounted, "children": list(on)}
