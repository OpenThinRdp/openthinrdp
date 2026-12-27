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
import mmap
import os
import sys
from pathlib import Path
from typing import BinaryIO

from .. import conf, events, files, hardware, paths, shell
from ..refused import Refused
from . import disks, redirected

LOCK = paths.RUN / "openthinrdp-stick.lock"  # two writes at once would mix their bytes
SECTOR, MIB = 512, 1 << 20
BLOCK = 4 * MIB
USAGE = "usage: run usb.stick list | write DEV BYTES | sum DEV BYTES"


def usb_disks() -> list[disks.Disk]:
    if (found := disks.read()) is None:
        raise Refused(3, "the disks cannot be read now")
    return [disk for disk in found if disk.transport == "usb"]


def writable(settings: conf.Layers) -> dict[str, disks.Disk]:
    """Never a disk of the running system (the live medium too), nor one Windows uses: then it is no disk of this
    device."""
    return {
        disk.node: disk
        for disk in usb_disks()
        if disk.size
        and not disk.system
        and not redirected(hardware.usb_of(hardware.SYS / "class/block" / Path(disk.node).name), settings)
    }


def _checked(node: str, size: str) -> tuple[disks.Disk, int]:
    if not files.digits(size) or not int(size) or int(size) % SECTOR:
        raise Refused(2, "a size in sectors")
    disk = writable(conf.Layers()).get(node)
    if not disk:
        raise Refused(3, f"{node} is not a USB disk this device may write")
    return disk, int(size)


def _unmount(node: str) -> bool:
    """Nothing of the disk is mounted any more: looked at again, whatever umount said."""

    def parts() -> list[str] | None:
        """None: lsblk did not answer, which is not "nothing mounted"."""
        if (found := disks.read()) is None:
            return None
        return [part for disk in found if disk.node == node for part, folders in disk.mounts.items() if folders]

    for part in parts() or []:
        shell.succeeds("umount", part)
    return parts() == []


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
            got: int = source.readinto(block[:wanted])  # type: ignore[attr-defined]  # BinaryIO does not say it
            if got < wanted:
                return done + got
            if os.pwrite(disk, block[:got], SECTOR + done) != got:
                raise OSError("written short")  # a hole would be left behind it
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
    events.event(f"OpenThinRDP stick: {node} ({disk.size} bytes) written by the manager")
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


def _write_alone(node: str, size: str) -> None:
    with files.locked(LOCK, 0) as mine:
        if not mine:
            raise Refused(6, "another stick is being written")
        write(node, size, sys.stdin.buffer)
    print("OK")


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
                _write_alone(node, size)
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
