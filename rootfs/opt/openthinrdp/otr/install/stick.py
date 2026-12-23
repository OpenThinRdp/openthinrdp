"""run install.stick [seed | status | import DEVICE]: a USB stick keeps what its live system writes (LIVE_PERSISTENCE=on).

With no word, at boot: the partition "persistence" (live-boot, "/ union") is made in the free space of the stick the
system started from, when there is room; used from the next start. Never on an installed system or on another disk, nor
on a stick started through Ventoy or from a CD. seed: at shutdown after that, this first start copied onto it. status:
one line, on, made, no room, off or not a live stick. import: at the end of an installation, what the stick the
installer started from (DEVICE) kept goes onto the disk (keep.py).

The ext4 of the stick is not encrypted, whoever has the stick reads it: the copy of the first start leaves out the
secrets that are plain files. What the live system writes later goes through the overlay as it is: for secrets on a
stick, TPM_SECRETS=on with a TPM is the way.
"""
import contextlib
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

from .. import conf, device, events, files, paths, shell
from . import keep

STATE = paths.RUN / "openthinrdp-persist"
PARTITION = paths.RUN / "openthinrdp-persist.part"          # the one made now, for seed
ROOT = Path("/")
LABEL = "persistence"
SMALLEST = 2 * 1024 * 1024          # sectors of 512 bytes: 1 GiB
# What the copy of the first start takes, beside what the live system writes later
SEEDED = (
    "etc/openthinrdp", "var/lib/openthinrdp", "etc/wpa_supplicant", "etc/hostname", "etc/hosts", "etc/timezone",
    "etc/localtime", "etc/ssh/ssh_host_*", "var/lib/bluetooth",     # with the pairings
    "var/log/openthinrdp/selftest.md",                              # and the hardware test already shown
)


def disk_of(source: str) -> str:
    """The disk of a partition; a disk mounted whole is itself."""
    parent = shell.output("lsblk", "-no", "PKNAME", source).split()
    return f"/dev/{parent[0]}" if parent else source


def settings_partition(disk: str) -> str:
    found = shell.output("blkid", "-t", f"LABEL={LABEL}", "-o", "device").split()
    return next((part for part in found if disk_of(part) == disk), "")


@contextlib.contextmanager
def mounted(part: str, *options: str) -> Iterator[Path | None]:
    """PART in a folder of its own for the time of the block; None when it cannot be mounted."""
    with tempfile.TemporaryDirectory() as folder:
        done = shell.succeeds("mount", *options, part, folder)
        try:
            yield Path(folder) if done else None
        finally:
            if done:
                shell.succeeds("umount", folder)


def stick_disk() -> str:
    """The USB stick this system started from, "" when it is none that can hold a partition more."""
    source = shell.output("findmnt", "-no", "SOURCE", "/run/live/medium").strip()
    if not source.startswith(("/dev/sd", "/dev/nvme", "/dev/mmcblk")):
        return ""
    disk = disk_of(source)
    # mounted whole (not from partition 1 as the images write it): no partition can be made or mounted while it is
    usb = shell.output("lsblk", "-dno", "TRAN", disk).strip() == "usb"
    return disk if usb and source != disk else ""


def image_end(disk: str) -> int:
    """The last sector of the partitions of the image ("sfdisk -F" sees no free space after an ISO: its GPT ends there)."""
    words = shell.output("sfdisk", "-lq", "-o", "End", disk).split()
    return max((int(word) for word in words if word.isdigit()), default=0)


def newest_partition(disk: str) -> tuple[str, int]:
    """The partition that starts last, and its first sector."""
    listed = shell.output("sfdisk", "-lq", "-o", "Device,Start", disk).splitlines()
    rows = [(line.split()[0], int(line.split()[1])) for line in listed if line.split()[1:2] and line.split()[1].isdigit()]
    return max(rows, key=lambda row: row[1], default=("", 0))


def add_partition(disk: str, end: int) -> str:
    """A partition after the image, "" when it could not be made."""
    subprocess.run(["sfdisk", "--append", "--no-reread", "--force", "-q", disk], input=b",,L\n",
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    part, start = newest_partition(disk)
    number = part[len(part.rstrip("0123456789")):]
    if not number or start <= end:
        return ""
    # the new one alone handed to the kernel: "partx -u" would drop the EFI partition, which is inside partition 1
    shell.succeeds("partx", "-a", "-n", f"{number}:{number}", disk)
    shell.succeeds("udevadm", "settle")
    return part if Path(part).is_block_device() else ""


def make(disk: str) -> str:
    """The partition of the settings on DISK: what STATE says of it."""
    if settings_partition(disk):
        return "made"               # at a start before, not used (a boot entry without "persistence")
    end = image_end(disk)
    size = shell.output("blockdev", "--getsz", disk).strip()
    free = int(size or 0) - end - 2048
    if free < SMALLEST:
        return "no room"
    part = add_partition(disk, end)
    if not part:
        events.event(f"live persistence: the partition could not be made on {disk}")
        return "no room"
    if not shell.succeeds("mkfs.ext4", "-q", "-F", "-L", LABEL, part):
        events.event(f"live persistence: {part} could not be formatted")
        return "no room"
    with mounted(part) as folder:
        if folder:
            (folder / "persistence.conf").write_text("/ union\n")
    PARTITION.write_text(f"{part}\n")
    events.event(f"live persistence: partition {part} made on the stick ({free // 2048} MiB), the settings stay from the next start")
    shell.succeeds("systemd-run", "--quiet", "--unit=openthinrdp-persist-seed", "-p", "RemainAfterExit=yes",
                   "-p", f"ExecStop={paths.HOME / 'persist.sh'} seed", "/bin/true")
    return "made"


def at_boot(settings: conf.Layers) -> None:
    if not device.on_stick():
        return
    here = keep.Machine.here().line()       # for an installation from this stick later
    if files.read(ROOT / keep.MACHINE_ID) != here:
        files.write(ROOT / keep.MACHINE_ID, here)
    if device.persisted():
        state = "on"
    elif settings.get("LIVE_PERSISTENCE") == "off":
        state = "off"
    else:
        disk = stick_disk()
        state = make(disk) if disk else "not a live stick"
    STATE.write_text(f"{state}\n")


def status() -> str:
    """The boot writes the state beside the kiosk: whoever asks before it is there waits for it."""
    if device.persisted():
        return "on"
    for _ in range(60):
        if STATE.is_file() or shell.output("systemctl", "is-active", "openthinrdp-boot").strip() != "activating":
            break
        time.sleep(1)
    return (files.read(STATE) or "not a live stick").strip()


def plain_secrets() -> list[str]:
    return shell.fields("common secrets", r'printf "%s\0" "${OTR_SECRET_FILES[@]}"')


def seed() -> None:
    part = (files.read(PARTITION) or "").strip()
    if not Path(part).is_block_device():
        return
    with mounted(part) as folder:
        if not folder:
            return
        upper = folder / "rw"               # "/" of the next start (union): its mode stays the usual one
        upper.mkdir(exist_ok=True)
        for found in sorted(path for pattern in SEEDED for path in ROOT.glob(pattern)):
            # from ROOT: the copy keeps each name under upper/
            subprocess.run(["cp", "-a", "--parents", found.relative_to(ROOT), upper], cwd=ROOT, check=False)
        # without the secrets that are plain files, and the record of networkd: its links are not in this copy
        for name in [*plain_secrets(), "/var/lib/openthinrdp/network"]:
            (upper / name.lstrip("/")).unlink(missing_ok=True)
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
            print("usage: persist.sh [seed | status | import DEVICE]", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
