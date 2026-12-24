"""run usb.mount PARTITION ("sda1"), from udev (70-openthinrdp-usb-mount.rules): a stick or a disk mounted in
/media/LABEL when its storage is used here. FreeRDP (/drive:hotplug,*) shows it in Windows, also during a session."""

import pwd
import re
import sys
from pathlib import Path

from .. import conf, files, hardware, paths, shell
from ..events import event
from . import MEDIA, device_of, mounted, stays

# never a program, a device node or a set-user-ID file of a stick: one with a root shell on it would make anyone at the
# device root
SAFE = "nosuid,nodev,noexec"
OWN = "uid={uid},gid={gid},umask=022"
# the file systems of sticks, disks and discs: how the kernel calls them, their options. NTFS, a parser of what anyone
# wrote, is accepted: sticks from Windows PCs often have it
SYSTEMS = {
    "vfat": ("vfat", f"{SAFE},{OWN},utf8,flush"),
    "exfat": ("exfat", f"{SAFE},{OWN},utf8,flush"),
    "ntfs": ("ntfs3", f"{SAFE},{OWN}"),
    "ntfs3": ("ntfs3", f"{SAFE},{OWN}"),
    "iso9660": ("iso9660", f"{SAFE},ro"),
    "udf": ("udf", f"{SAFE},ro"),
}


def tag(node: Path, name: str) -> str:
    return shell.output("blkid", "-o", "value", "-s", name, node).strip("\n")


def folder(label: str, partition: str) -> str:
    """/media/LABEL. A label that is no safe name there ("..", ".x", none at all) gives the partition's instead."""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", label).rstrip("_")
    if not name or name.startswith("."):
        name = f"USB-{partition}"
    taken = {where for _, where in mounted()}
    return f"{MEDIA}{name}-{partition}" if MEDIA + name in taken else MEDIA + name


def mount(partition: str, settings: conf.Layers) -> None:
    """Once: udev says it at "add" and at "change"."""
    node = Path("/dev") / partition
    if f"{node} " in (files.read(hardware.PROC / "mounts") or "") or not (kind := tag(node, "TYPE")):
        return
    if not stays(device_of(partition), settings):
        return
    where = folder(tag(node, "LABEL"), partition)
    what = f"USB storage {partition} ({kind}, {where.removeprefix(MEDIA)})"
    if kind not in SYSTEMS:
        event(f"{what} not mounted: only FAT, exFAT, NTFS and discs (ISO 9660, UDF)")
        return
    system, options = SYSTEMS[kind]
    kiosk = pwd.getpwnam(paths.KIOSK_USER)
    Path(where).mkdir(parents=True, exist_ok=True)
    # a unit of its own, not a child of udev: it goes away by itself with the stick
    options = options.format(uid=kiosk.pw_uid, gid=kiosk.pw_gid)
    shell.succeeds("systemd-mount", "--no-block", "--collect", "-t", system, "-o", options, node, where)
    event(f"{what} mounted on {where}")


def unmount_passed(settings: conf.Layers) -> None:
    """After a change of the settings: what Windows gets now is unmounted. Disks on USB only, an internal SATA disk is
    sd* too."""
    for partition, where in mounted():
        if (device := device_of(partition)) and not stays(device, settings):
            shell.succeeds("systemd-mount", "--umount", where)


if __name__ == "__main__":
    mount(sys.argv[1], conf.Layers())
