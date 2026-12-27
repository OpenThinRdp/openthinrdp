"""Which disk may be erased. Only one that is surely inside the PC: never the stick the installer started from, never
USB, removable or read-only disks, never one in use."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .. import files

NOT_DISKS = re.compile(r"loop|ram|zram|sr|fd|dm-|md|nbd|mmcblk\d+(boot\d+|rpmb)")
# buses of a disk that hangs outside the PC: USB, FireWire, a network (iSCSI)
OUTSIDE = re.compile(r"/(usb\d*|fw\d+|session\d+)/")
MIB = 1024 * 1024


@dataclass(frozen=True)
class Disk:
    path: str  # /dev/sda
    size: int  # bytes
    model: str
    card: bool  # a memory card: inside a reader, but it comes out: never taken without asking


def _outside(device: Path, sys: Path) -> bool:
    """On a bus of the outside, or behind a port the kernel calls removable (Thunderbolt: a PCIe disk in a box)."""
    if OUTSIDE.search(device.as_posix()):
        return True
    parents = [p for p in device.parents if p.is_relative_to(sys / "devices")]
    return any(files.value(p / "removable") == "removable" for p in parents)


def parent(sys: Path, name: str) -> str:
    """The whole disk of a partition; the name itself for anything else."""
    device = (sys / "class/block" / name).resolve()
    return device.parent.name if (device / "partition").exists() else name


def used(sys: Path, mounts: str, swaps: str) -> set[str]:
    """The disks with something mounted or in use as swap: the installation stick among them."""
    sources = [line.split()[0] for text in (mounts, swaps) for line in files.lines(text) if line.startswith("/dev/")]
    return {parent(sys, Path(source).resolve().name) for source in sources}


def internal(sys: Path, busy: set[str]) -> list[Disk]:
    """Every disk that may be a target, in the order of their names."""
    found = []
    for entry in sorted((sys / "class/block").iterdir()):
        name, device = entry.name, entry.resolve()
        if NOT_DISKS.match(name) or name in busy or (device / "partition").exists():
            continue
        if "/virtual/" in device.as_posix() or _outside(device, sys):
            continue
        size = int(files.value(entry / "size") or 0) * 512
        if not size or files.value(entry / "removable") != "0" or files.value(entry / "ro") != "0":
            continue
        card = name.startswith("mmcblk") and files.value(entry / "device/type") != "MMC"
        found.append(
            Disk(f"/dev/{name}", size, files.value(entry / "device/model") or files.value(entry / "device/name"), card)
        )
    return found


def automatic(disks: list[Disk], named: str) -> Disk | None:
    """The disk taken without asking which: the one the answers name, else the only internal one. None: the person
    says which. A name that is not among the disks is None too: nothing else is taken in its place."""
    if named:
        real = os.path.realpath(named)  # a link of /dev/disk/by-id stays the same from one start to the next
        return next((d for d in disks if d.path in (named, real)), None)
    fixed = [d for d in disks if not d.card]
    return fixed[0] if len(fixed) == 1 else None
