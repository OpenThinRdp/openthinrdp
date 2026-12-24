"""The stick of a site written on a USB stick plugged into this device, for the manager (Devices > the device >
OpenThinRDP stick on its USB), as root over SSH. The manager makes the bytes of the stick (the ISO, the settings of the
site, the table) and sends them: nothing is kept on this device.

    run usb.stick list              the disks that can be written, one a line: DEVICE<tab>BYTES<tab>MODEL
    run usb.stick write DEV BYTES   DEV emptied, then BYTES bytes of the input from its second sector on, then 512 more
                                    as its first sector: until these it has no table, and nothing of a stick written
                                    half way is mounted. "OK" at the end
    run usb.stick sum DEV BYTES     the SHA-256 of its first BYTES bytes, as the stick holds them (not the cache)

A refusal is a line "ERROR=why" and an exit code: 2 a size, 3 not one of the disks, 4 too small, 5 writing it, 6 in
use."""

import hashlib
import json
import mmap
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from .. import conf, hardware, shell
from ..events import event
from . import MEDIA, redirected

SECTOR, MIB = 512, 1 << 20
BLOCK = 4 * MIB
USAGE = "usage: run usb.stick list | write DEV BYTES | sum DEV BYTES"


class Refused(Exception):
    def __init__(self, code: int, why: str) -> None:
        super().__init__(why)
        self.code = code


@dataclass(frozen=True)
class Disk:
    node: str  # /dev/sdb
    size: int
    model: str
    mounts: dict[str, list[str]]  # of the disk and of all that is on it (partitions, LVM, LUKS): node -> folders


def _mounts(found: dict) -> Iterator[tuple[str, list[str]]]:
    yield found["name"], [where for where in found["mountpoints"] if where]
    for part in found.get("children", []):
        yield from _mounts(part)


def usb_disks() -> list[Disk]:
    said = shell.output("lsblk", "--json", "-bpo", "NAME,TYPE,TRAN,SIZE,MODEL,MOUNTPOINTS")
    return [
        Disk(
            found["name"],
            int(found["size"] or 0),
            "".join(c for c in found["model"] or "" if c.isprintable()).strip(),
            dict(_mounts(found)),
        )
        for found in json.loads(said or '{"blockdevices": []}')["blockdevices"]
        if found["type"] == "disk" and found["tran"] == "usb"
    ]


def writable(settings: conf.Layers) -> dict[str, Disk]:
    """Never a disk with something mounted outside /media (the system, the live medium, its settings, the swap), nor one
    Windows uses: then it is no disk of this device."""
    return {
        disk.node: disk
        for disk in usb_disks()
        if disk.size
        and all(where.startswith(MEDIA) for folders in disk.mounts.values() for where in folders)
        and not redirected(hardware.usb_of(hardware.SYS / "class/block" / Path(disk.node).name), settings)
    }


def _checked(node: str, size: str) -> tuple[Disk, int]:
    if not (size.isascii() and size.isdigit()) or not int(size) or int(size) % SECTOR:
        raise Refused(2, "a size in sectors")
    disk = writable(conf.Layers()).get(node)
    if not disk:
        raise Refused(3, f"{node} is not a USB disk this device may write")
    return disk, int(size)


def _unmount(node: str) -> bool:
    """Nothing of the disk is mounted any more: looked at again, whatever umount said."""

    def parts() -> list[str]:
        return [part for disk in usb_disks() if disk.node == node for part, folders in disk.mounts.items() if folders]

    for part in parts():
        shell.succeeds("umount", part)
    return not parts()


def _reread_table(node: str) -> None:
    shell.succeeds("blockdev", "--rereadpt", node)


def _copy(source: BinaryIO, node: str, size: int) -> int:
    """SIZE bytes from the second sector on, straight to the stick: the bytes the manager has sent are the ones written,
    and its progress is true. Returns how many arrived."""
    block = memoryview(mmap.mmap(-1, BLOCK))  # direct writes take only memory aligned to pages
    disk, done = os.open(node, os.O_WRONLY | os.O_DIRECT), 0
    try:
        while done < size:
            wanted = min(BLOCK, size - done)
            got = source.readinto(block[:wanted])  # type: ignore[attr-defined]
            if got < wanted:
                return done + got
            os.pwrite(disk, block[:got], SECTOR + done)
            done += got
    finally:
        os.close(disk)
    return done


def _put(node: str, data: bytes) -> None:
    with open(node, "r+b") as disk:
        disk.write(data)
        disk.flush()
        os.fsync(disk.fileno())


def write(node: str, size: str, source: BinaryIO) -> None:
    disk, wanted = _checked(node, size)
    if wanted + SECTOR > disk.size:
        raise Refused(4, "the stick is too small")
    event(f"OpenThinRDP stick: {node} ({disk.size} bytes) written by the manager")
    if not _unmount(node):
        raise Refused(6, f"{node} is in use and cannot be unmounted")
    try:
        _put(node, bytes(MIB))
        _reread_table(node)
        arrived = _copy(source, node, wanted)
    except OSError as why:
        raise Refused(5, f"writing {node} failed") from why
    if arrived < wanted:
        raise Refused(5, f"only {arrived} of {wanted} bytes arrived for {node}")
    table = source.read(SECTOR)
    try:
        if len(table) < SECTOR:
            raise OSError("cut short")
        _put(node, table)
    except OSError as why:
        raise Refused(5, f"writing the table of {node} failed") from why
    # what a mount of the whole disk may have caught while it was written goes, then its partitions appear
    shell.succeeds("udevadm", "settle")
    _unmount(node)
    _reread_table(node)


def checksum(node: str, size: str) -> str:
    _, left = _checked(node, size)
    shell.succeeds("blockdev", "--flushbufs", node)
    digest, block = hashlib.sha256(), memoryview(mmap.mmap(-1, BLOCK))
    disk = os.open(node, os.O_RDONLY | os.O_DIRECT)
    try:
        while left and (got := os.readv(disk, [block[: min(BLOCK, left)]])):
            digest.update(block[:got])
            left -= got
    finally:
        os.close(disk)
    return digest.hexdigest()


def main(arguments: list[str]) -> int:
    try:
        match arguments:
            case ["list"]:
                for disk in writable(conf.Layers()).values():
                    print(disk.node, disk.size, disk.model, sep="\t")
            case ["write", node, size]:
                write(node, size, sys.stdin.buffer)
                print("OK")
            case ["sum", node, size]:
                print(checksum(node, size))
            case _:
                raise Refused(2, "")
    except Refused as why:
        print(f"ERROR={why}" if str(why) else USAGE)
        return why.code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
