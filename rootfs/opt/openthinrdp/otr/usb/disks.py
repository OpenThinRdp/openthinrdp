"""The disks as lsblk sees them, through LVM and LUKS too, and which of them the running system is on."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import shell
from . import MEDIA


@dataclass(frozen=True)
class Disk:
    node: str  # /dev/sdb
    size: int
    model: str
    transport: str  # usb, sata...
    mounts: dict[str, list[str]]  # of the disk and of all that is on it (partitions, LVM, LUKS): node -> folders

    @property
    def system(self) -> bool:
        """The running system is on it (root, boot partition, live medium, swap): something mounted outside /media."""
        return any(not where.startswith(MEDIA) for folders in self.mounts.values() for where in folders)


def _mounts(found: dict[str, Any]) -> Iterator[tuple[str, list[str]]]:
    yield found["name"], [where for where in found["mountpoints"] if where]
    for part in found.get("children", []):
        yield from _mounts(part)


def read() -> list[Disk] | None:
    """None: they cannot be read now."""
    said = shell.output("lsblk", "--json", "-bpo", "NAME,TYPE,TRAN,SIZE,MODEL,MOUNTPOINTS")
    try:
        devices = json.loads(said)["blockdevices"]
    except ValueError:
        return None
    return [
        Disk(
            found["name"],
            int(found["size"] or 0),
            "".join(c for c in found["model"] or "" if c.isprintable()).strip(),
            found["tran"] or "",
            dict(_mounts(found)),
        )
        for found in devices
        if found["type"] == "disk"
    ]


def system_blocks() -> set[str] | None:
    """The kernel names (sda, sda1) of the disks the running system is on and of all that is on them: nothing of them is
    passed to Windows, mounted, ejected or written. None: they cannot be read, and then no disk is taken for free."""
    if (found := read()) is None:
        return None
    return {Path(node).name for disk in found if disk.system for node in disk.mounts}
