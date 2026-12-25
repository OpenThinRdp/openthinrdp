"""run usb.mount PARTITION ("sda1"), from udev (70-openthinrdp-usb-mount.rules, in a unit of its own): a stick or a
disk mounted in /media/LABEL when its storage is used here, never one of the disk of the running system. FreeRDP
(/drive:hotplug,*) shows it in Windows, also during a session."""

import pwd
import re
import sys
from pathlib import Path

from .. import conf, events, files, hardware, paths, shell
from . import MEDIA, device_of, disks, mounted, stays

LOCK = paths.RUN / "openthinrdp-mount.lock"
MOUNT_SECONDS = 60
LOCK_WAIT = 90  # longer than one mount may take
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
    asked = shell.run("blkid", "-o", "value", "-s", name, node)
    if asked.returncode in (shell.NOT_RUN, shell.TOO_LONG):  # 2 is its "none"
        events.event(f"USB storage {node.name}: blkid did not answer, plug it in again")
    return asked.stdout.strip("\n")


def folder(label: str, partition: str) -> str:
    """/media/LABEL. A label that is no safe name there ("..", ".x", none at all) gives the partition's instead."""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", label).rstrip("_")
    if not name or name.startswith("."):
        name = f"USB-{partition}"
    taken = {where for _, where in mounted()}
    return f"{MEDIA}{name}-{partition}" if MEDIA + name in taken else MEDIA + name


def mount(partition: str, settings: conf.Layers) -> None:
    """One partition at a time: the next one sees where this one went, two sticks of one label get two folders."""
    with files.locked(LOCK, LOCK_WAIT) as mine:
        if mine:
            _mount(partition, settings)
        else:
            events.event(f"USB storage {partition} not mounted: another one is still being mounted")


def _mount(partition: str, settings: conf.Layers) -> None:
    """Once: udev says it at "add" and at "change"."""
    node = Path("/dev") / partition
    if f"{node} " in (files.read(hardware.PROC / "mounts") or "") or not (kind := tag(node, "TYPE")):
        return
    if not stays(device_of(partition), settings):
        return
    if (system := disks.system_blocks()) is None:
        events.event(f"USB storage {partition} not mounted: the disks of the device cannot be read")
        return
    if partition in system:  # not said: udev asks for it at every start
        return
    where = folder(tag(node, "LABEL"), partition)
    what = f"USB storage {partition} ({kind}, {where.removeprefix(MEDIA)})"
    if kind not in SYSTEMS:
        events.event(f"{what} not mounted: only FAT, exFAT, NTFS and discs (ISO 9660, UDF)")
        return
    system, options = SYSTEMS[kind]
    kiosk = pwd.getpwnam(paths.KIOSK_USER)
    Path(where).mkdir(parents=True, exist_ok=True)
    options = options.format(uid=kiosk.pw_uid, gid=kiosk.pw_gid)
    # a unit of its own: it goes away by itself with the stick. Waited for, so that what is said is what happened; this
    # program is itself started apart from udev, which would otherwise wait for its own event to end
    if shell.succeeds("systemd-mount", "--collect", "-t", system, "-o", options, node, where, timeout=MOUNT_SECONDS):
        events.event(f"{what} mounted on {where}")
    else:
        events.event(f"{what} could not be mounted on {where} (journalctl -b)")


def unmount_passed(settings: conf.Layers) -> None:
    """After a change of the settings: what Windows gets now is unmounted. Disks on USB only, an internal SATA disk is
    sd* too."""
    for partition, where in mounted():
        if (device := device_of(partition)) and not stays(device, settings):
            shell.succeeds("systemd-mount", "--umount", where)


def main(arguments: list[str]) -> int:
    match arguments:
        case [partition]:
            if (settings := conf.for_a_program()) is None:
                return 1
            mount(partition, settings)
        case _:
            print("usage: run usb.mount PARTITION", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
