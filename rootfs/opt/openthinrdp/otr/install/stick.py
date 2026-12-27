"""run install.stick [seed | status | import DEVICE]: a USB stick keeps what its live system writes
(LIVE_PERSISTENCE=on).

With no word, at boot: the partition "persistence" (live-boot, "/ union") is made in the free space of the stick the
system started from, when there is room; used from the next start. Never on an installed system or on another disk, nor
on a stick started through Ventoy or from a CD. seed: at shutdown after that, this first start copied onto it.
status: one line: on, made, not copied (made, without this start), no room, off or not a live stick. import: at the end
of an installation, what the stick the installer started from (DEVICE) kept goes onto the disk (keep.py).

The ext4 of the stick is not encrypted, whoever has the stick reads it: the copy of the first start leaves out the
secrets that are plain files. What the live system writes later goes through the overlay as it is: for secrets on a
stick, TPM_SECRETS=on with a TPM is the way.
"""

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from .. import conf, device, events, files, paths, secret, shell
from . import keep, layout, system

PARTITION = paths.RUN / "openthinrdp-persist.part"  # the one made now, for seed
ROOT = Path("/")
EVENTS = Path("var/log/openthinrdp/events.log")  # as SEEDED
LABEL = "persistence"
SMALLEST = 2 * 1024 * 1024  # sectors of 512 bytes: 1 GiB
# What the copy of the first start takes, beside what the live system writes later
SEEDED = (
    "etc/openthinrdp",
    "var/lib/openthinrdp",
    "etc/wpa_supplicant",
    "etc/hostname",
    "etc/hosts",
    "etc/timezone",
    "etc/localtime",
    "etc/ssh/ssh_host_*",
    "var/lib/bluetooth",  # with the pairings
    "var/log/openthinrdp/selftest.md",  # and the hardware test already shown
)


def source_of(where: Path) -> str:
    """The partition of a disk or of a card mounted at WHERE; "" for anything else (a CD, Ventoy, nothing)."""
    source = (system.ask("findmnt", "-no", "SOURCE", str(where), none=1) or "").strip()
    return source if source.startswith(("/dev/sd", "/dev/nvme", "/dev/mmcblk", "/dev/vd")) else ""


def disk_of(source: str) -> str:
    """The disk of a partition; a disk mounted whole is itself."""
    parent = (system.ask("lsblk", "-no", "PKNAME", source) or "").split()
    return f"/dev/{parent[0]}" if parent else source


def settings_partition(disk: str) -> str:
    found = (system.ask("blkid", "-t", f"LABEL={LABEL}", "-o", "device", none=2) or "").split()
    return next((part for part in found if disk_of(part) == disk), "")


@contextlib.contextmanager
def mounted(part: str, *options: str) -> Iterator[Path | None]:
    """PART in a folder of its own for the time of the block; None when it cannot be mounted."""
    folder = tempfile.mkdtemp()
    done = shell.succeeds("mount", *options, part, folder)
    try:
        yield Path(folder) if done else None
    finally:
        if done:
            shell.succeeds("umount", folder)
        with contextlib.suppress(OSError):  # never emptied: what did not unmount is still the partition
            os.rmdir(folder)


def stick_disk() -> str:
    """The USB stick this system started from, "" when it is none that can hold a partition more."""
    source = source_of(system.MEDIUM)
    if not source:
        return ""
    disk = disk_of(source)
    # mounted whole (not from partition 1 as the images write it): no partition can be made or mounted while it is
    usb = (system.ask("lsblk", "-dno", "TRAN", disk) or "").strip() == "usb"
    return disk if usb and source != disk else ""


def partitions(disk: str) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", system.table(disk).get("partitions", []))


def image_end(disk: str) -> int:
    """The last sector of the partitions of the image ("sfdisk -F" sees no free space after an ISO: its GPT ends
    there)."""
    return max((part["start"] + part["size"] - 1 for part in partitions(disk)), default=0)


def add_partition(disk: str, end: int) -> str:
    """A partition after the image, "" when it could not be made."""
    # its exit code says nothing here: what counts is what the table holds afterwards
    shell.run("sfdisk", "--append", "--no-reread", "--force", "-q", disk, stdin=",,L\n")
    newest = max(partitions(disk), key=lambda part: part["start"], default=None)
    if not newest or newest["start"] <= end:
        return ""
    part, number = newest["node"], layout.number(newest["node"])
    # the new one alone handed to the kernel: "partx -u" would drop the EFI partition, which is inside partition 1
    shell.succeeds("partx", "-a", "-n", f"{number}:{number}", disk)
    shell.succeeds("udevadm", "settle")
    return part if Path(part).is_block_device() else ""


def cut_short(disk: str) -> str:
    """The partition add_partition() made at a start that was cut before its file system: the last one, of Linux, with
    nothing on it. "" when there is none."""
    last = max(partitions(disk), key=lambda part: part["start"], default=None)
    if not last or last.get("type", "").upper() not in ("83", layout.LINUX):
        return ""
    return last["node"] if system.blank(last["node"]) else ""


def filesystem(part: str) -> str:
    """The UUID of what is on PART, "" for none."""
    return (system.ask("blkid", "-s", "UUID", "-o", "value", part, none=2) or "").strip()


def usable(part: str) -> bool:
    """The live system keeps "/" in PART at the next start: persistence.conf is there, or written now."""
    with contextlib.suppress(OSError), mounted(part) as folder:
        if folder:
            how = folder / "persistence.conf"
            if not files.value(how):
                files.write(how, "/ union\n")
            return True
    events.event(f"live persistence: {part} cannot be used")
    return False


def make(disk: str) -> str:
    """The partition of the settings on DISK: what paths.PERSIST says of it."""
    if part := settings_partition(disk):
        # made at a start before, and not used: a boot entry without "persistence", or that start was cut
        return "made" if usable(part) else device.NO_ROOM
    if not (part := cut_short(disk)):
        end = image_end(disk)
        size = system.ask("blockdev", "--getsz", disk) or ""
        if int(size) - end - 2048 < SMALLEST:
            return device.NO_ROOM
        part = add_partition(disk, end)
        if not part:
            events.event(f"live persistence: the partition could not be made on {disk}")
            return device.NO_ROOM
    if not shell.succeeds("mkfs.ext4", "-q", "-F", "-L", LABEL, part):
        events.event(f"live persistence: {part} could not be formatted")
        return device.NO_ROOM
    if not usable(part):
        return device.NO_ROOM
    # with its UUID: the name may be another disk's by the time of the copy
    files.write(PARTITION, f"{part}\n{filesystem(part)}\n")
    mib = int(shell.output("blockdev", "--getsz", part).strip() or 0) // 2048
    events.event(
        f"live persistence: partition {part} made on the stick ({mib} MiB), the settings stay from the next start"
    )
    seeding = shell.succeeds(
        "systemd-run",
        "--quiet",
        "--unit=openthinrdp-persist-seed",
        "-p",
        "RemainAfterExit=yes",
        "-p",
        f"ExecStop={paths.HOME / 'run'} install.stick seed",
        "/bin/true",
    )
    if not seeding:
        events.event("live persistence: what is set now will not be copied onto the stick (systemd-run failed)")
        return "not copied"
    return "made"


def at_boot(settings: conf.Layers) -> None:
    if not device.on_stick():
        return
    here = keep.Machine.here().line()  # for an installation from this stick later
    if files.read(ROOT / keep.MACHINE_ID) != here:
        files.write(ROOT / keep.MACHINE_ID, here)
    if device.persisted():
        state = "on"
    elif settings.get("LIVE_PERSISTENCE") == "off":
        state = "off"
    else:
        try:
            disk = stick_disk()
            state = make(disk) if disk else device.NOT_A_STICK
        except system.Failed as why:  # what cannot be read is not written on
            events.event(f"live persistence: {why}")
            state = device.NO_ROOM
    paths.PERSIST.write_text(f"{state}\n")


def status() -> str:
    """The boot writes the state beside the kiosk: whoever asks before it is there waits for it."""
    if device.persisted():
        return "on"
    for _ in range(60):
        if (
            paths.PERSIST.is_file()
            or shell.output("systemctl", "is-active", "openthinrdp-boot").strip() != "activating"
        ):
            break
        time.sleep(1)
    return (files.read(paths.PERSIST) or device.NOT_A_STICK).strip()


def seed() -> None:
    part, made = [*files.lines(files.old(PARTITION)), "", ""][:2]
    if not Path(part).is_block_device():
        return
    if made and filesystem(part) != made:  # the stick pulled out: another one is written over and emptied otherwise
        events.event(f"live persistence: {part} is not the partition made at this start, nothing is copied onto it")
        return
    with mounted(part) as folder:
        if not folder:
            events.event(f"live persistence: {part} cannot be mounted, this start is not copied onto it")
            return
        # beside, and renamed once whole: a start never takes a copy that was cut
        upper, new = folder / "rw", folder / "rw.new"  # "rw" is "/" of the next start (union): its mode the usual one
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir()

        def copied(path: Path) -> bool:
            """From ROOT: it keeps its name under new/."""
            return subprocess.run(["cp", "-a", "--parents", path, new], cwd=ROOT, check=False).returncode == 0

        found = sorted(path.relative_to(ROOT) for pattern in SEEDED for path in ROOT.glob(pattern))
        if left := [str(path) for path in found if not copied(path)]:
            events.event(f"live persistence: not copied onto the stick: {' '.join(left)}")
            copied(EVENTS)  # this start and its log end here
        # without the secrets that are plain files, and the record of networkd: its links are not in this copy
        for name in [*secret.PLAIN.values(), Path("/var/lib/openthinrdp/network")]:
            (new / name.relative_to("/")).unlink(missing_ok=True)
        shell.succeeds("sync")
        shutil.rmtree(upper, ignore_errors=True)  # no start has used it yet
        new.rename(upper)
        shell.succeeds("sync")


def bring(installed_from: str) -> None:
    if not Path(installed_from).is_block_device():
        return
    part = settings_partition(disk_of(installed_from))
    if not part:
        return
    # noload: the journal of a stick pulled out is not replayed; not every file system takes it
    for options in (("-o", "ro,noload"), ("-o", "ro")):
        with mounted(part, *options) as folder:
            if folder:
                keep.Import(folder / "rw", ROOT, keep.Machine.here()).run()
                return
    raise OSError(f"{part} of the live stick cannot be mounted")


def main(arguments: list[str]) -> int:
    match arguments:
        case []:
            at_boot(conf.Layers())
        case ["seed"]:
            seed()
        case ["status"]:
            print(status())
        case ["import", installed_from]:
            bring(installed_from)
        case _:
            print("usage: run install.stick [seed | status | import DEVICE]", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
