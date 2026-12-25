"""What writes on the disk: partitions, file systems, the copy of the system, the boot loader."""

import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .. import files, shell
from . import layout

MEDIUM = Path("/run/live/medium")  # the stick the installer started from
TARGET = Path("/mnt/otr-target")
EDGE = layout.MIB  # what is read at the start and at the end of a partition before it is believed blank
UNFINISHED = "OTR-INSTALLING"  # the label of a root file system until the installation is complete
LOG = Path("/var/log/openthinrdp/install.log")
# the chain of UEFI, useless on a classic BIOS
EFI_ONLY = [
    "shim-signed",
    "shim-helpers-amd64-signed",
    "shim-signed-common",
    "shim-unsigned",
    "mokutil",
    "grub-efi-amd64-signed",
    "grub-efi-amd64-unsigned",
    "grub-efi-amd64-bin",
]


class Failed(Exception):
    """A step did not work; the words say which command."""


def run(*command: str | Path, stdin: str = "", show: bool = False) -> str:
    """A command of the installation, its output in the log (or SHOWn: the progress of a long one)."""
    words = [str(word) for word in command]
    try:
        done = subprocess.run(
            words,
            input=stdin,
            text=True,
            check=False,
            timeout=shell.MOST,
            stderr=subprocess.PIPE,
            stdout=None if show else subprocess.PIPE,
        )
    except subprocess.TimeoutExpired:
        raise Failed(f"{Path(words[0]).name}: no answer in {shell.MOST} seconds") from None
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"$ {' '.join(words)}\n{done.stdout or ''}{done.stderr}")
    if done.returncode:
        raise Failed(f"{Path(words[0]).name}: {(files.lines(done.stderr.strip()) or [str(done.returncode)])[-1]}")
    return done.stdout or ""


def table(disk: str) -> dict[str, Any]:
    """The partition table of a disk; empty when it has none."""
    try:
        return json.loads(run("sfdisk", "--json", disk))["partitiontable"]
    except Failed:
        return {}


def _blkid(part: str, tag: str) -> str:
    return shell.output("blkid", "-s", tag, "-o", "value", part).strip()


def _read_both_ends(part: str) -> None:
    """Failed: PART cannot be read, or ends before it says."""
    try:
        with open(part, "rb") as device:
            size = device.seek(0, os.SEEK_END)
            device.seek(0)
            first = device.read(EDGE)
            device.seek(max(0, size - EDGE))
            last = device.read(EDGE)
    except OSError as why:
        raise Failed(f"{part}: {why.strerror}") from why
    if not size or min(len(first), len(last)) < min(size, EDGE):
        raise Failed(f"{part}: not read whole")


def blank(part: str) -> bool:
    """Nothing is on PART. Only an answer of blkid says it (exit 2 and no error), and of one that can be read: of one
    that cannot blkid says the same, without a word. Failed: it could not look."""
    _read_both_ends(part)
    answer = shell.run("blkid", "-p", "-s", "TYPE", "-o", "value", part)
    if answer.returncode == 0:
        return False
    if answer.returncode == 2 and not answer.stderr.strip():
        return True
    raise Failed(f"blkid: {part}: {answer.stderr.strip() or answer.returncode}")


def clear_unfinished(disk: str) -> None:
    """Partitions of an installation cut short (power, a failure) go, so that their space is free again: the root with
    the label of an unfinished one, and on a GPT the one cut before it had a file system (our name, nothing on it)."""
    for part in reversed(table(disk).get("partitions", [])):
        if _blkid(part["node"], "LABEL") == UNFINISHED or (part.get("name") == layout.NAME and blank(part["node"])):
            run("sfdisk", "--delete", disk, str(layout.number(part["node"])))


def write_table(disk: str, parts: list[layout.Partition], whole: bool) -> dict[str, str]:
    """PARTS written: {role: device}. WHOLE: a new table over everything; else added to the one there."""
    before = set() if whole else {p["node"] for p in table(disk)["partitions"]}
    if whole:
        with open(disk, "r+b") as device:  # the boot code of the old system: nothing half there may start
            device.write(bytes(440))
    options = ["--wipe=always", "--wipe-partitions=always"] if whole else ["--append", "--wipe-partitions=always"]
    run("sfdisk", *options, disk, stdin=layout.script(parts, whole))
    run("udevadm", "settle")
    new = sorted((p for p in table(disk)["partitions"] if p["node"] not in before), key=lambda p: p["start"])
    if len(new) != len(parts):
        raise Failed(f"sfdisk: {len(new)} partitions made, {len(parts)} wanted")
    if whole and parts[0].role == "bios":
        # the protective MBR marked active: some old BIOSes start only from such a disk
        run("sfdisk", "--activate", disk, "1")
    return {part.role: made["node"] for part, made in zip(parts, new)}


def file_systems(made: dict[str, str], disk: str) -> dict[str, str]:
    """The new partitions formatted; an EFI partition that is there already (Windows') is used as it is."""
    esp = made.get("esp") or next(
        (p["node"] for p in table(disk)["partitions"] if p.get("type", "").upper() in (layout.ESP, "EF")), ""
    )
    if esp and ("esp" in made or blank(esp)):  # Windows' own is never formatted
        run("mkfs.vfat", "-F", "32", "-n", "OTR-EFI", esp)
    run("mkfs.ext4", "-q", "-F", "-L", UNFINISHED, made["root"])
    return {**made, "esp": esp} if esp else made


def fstab(root_uuid: str, esp_uuid: str) -> str:
    lines = [f"UUID={root_uuid} / ext4 errors=remount-ro 0 1"]
    if esp_uuid:
        lines.append(f"UUID={esp_uuid} /boot/efi vfat umask=0077 0 1")
    return "".join(f"{line}\n" for line in lines)


@contextmanager
def mounted(made: dict[str, str], efi: bool) -> Iterator[None]:
    """The new system on TARGET; everything mounted below it goes again at the end, whatever happened."""
    TARGET.mkdir(parents=True, exist_ok=True)
    run("mount", made["root"], TARGET)
    try:
        if efi:
            (TARGET / "boot/efi").mkdir(parents=True, exist_ok=True)
            run("mount", made["esp"], TARGET / "boot/efi")
        yield
    finally:
        shell.code("umount", "-R", TARGET)


def copy(made: dict[str, str], efi: bool) -> None:
    run("unsquashfs", "-f", "-d", TARGET, MEDIUM / "live/filesystem.squashfs", show=True)
    uuids = _blkid(made["root"], "UUID"), _blkid(made["esp"], "UUID") if efi else ""
    if not uuids[0] or (efi and not uuids[1]):
        raise Failed("blkid: no UUID of a new file system")  # an fstab without it would not start
    (TARGET / "etc/fstab").write_text(fstab(*uuids), encoding="utf-8")
    (TARGET / "etc/machine-id").write_text("", encoding="utf-8")  # its own, at its first start
    for name in ("dev", "proc", "sys", "run/udev"):
        (TARGET / name).mkdir(parents=True, exist_ok=True)
        run("mount", "--rbind", f"/{name}", TARGET / name)
        run("mount", "--make-rslave", TARGET / name)  # its umount does not reach ours


def chroot(*command: str, stdin: str = "") -> str:
    return run("chroot", TARGET, "env", "DEBIAN_FRONTEND=noninteractive", "LC_ALL=C.UTF-8", *command, stdin=stdin)


def boot_loader(disk: str, efi: bool, alongside: bool, pool: Path = MEDIUM / "pool") -> None:
    """GRUB for the firmware of this PC, from the packages on the stick (they keep it up to date later); the other
    kind's programs go. On a classic BIOS also the signed chain, which GRUB for BIOS would not replace.
    On UEFI, with the disk for itself, also the name every firmware starts alone (EFI/BOOT/BOOTX64.EFI): a PC that lost
    its boot entries (a flat battery, a disk moved to another PC) starts all the same."""
    package = "grub-efi-amd64" if efi else "grub-pc"
    info = TARGET / "var/lib/dpkg/info"
    there = [
        p
        for p in (["grub-pc-bin"] if efi else EFI_ONLY)
        if any(info.glob(f"{p}.list")) or any(info.glob(f"{p}:*.list"))
    ]
    if there:
        chroot("dpkg", "--purge", "--force-remove-protected", "--force-depends", *there)
    deb = next(pool.glob(f"{package}_*.deb"), None)
    if not deb:
        raise Failed(f"{package}: not on the stick")
    run("cp", deb, TARGET / "tmp" / deb.name)
    answer = (
        f"grub-efi-amd64 grub2/force_efi_extra_removable boolean {str(not alongside).lower()}"
        if efi
        else f"grub-pc grub-pc/install_devices multiselect {disk}"
    )
    chroot("debconf-set-selections", stdin=f"{answer}\n")
    chroot("dpkg", "-i", f"/tmp/{deb.name}")
    (TARGET / "tmp" / deb.name).unlink()
    if efi:
        chroot(
            "grub-install",
            "--target=x86_64-efi",
            "--efi-directory=/boot/efi",
            "--bootloader-id=debian",
            "--uefi-secure-boot",
            *([] if alongside else ["--force-extra-removable"]),
        )
    else:
        chroot("grub-install", "--target=i386-pc", disk)
    chroot("apt-get", "check")  # no package is left needing one that went: updates would stop on it


def finish(medium_device: str) -> None:
    """The firmware of this PC, what the live stick was given (site, settings), the boot menu, one initramfs."""
    firmware, at = MEDIUM / "live/firmware.squashfs", TARGET / "mnt/otr-firmware"
    if firmware.is_file():
        at.mkdir(parents=True, exist_ok=True)
        run("mount", "-t", "squashfs", "-o", "loop,ro", firmware, at)
    given = [medium_device, "/mnt/otr-firmware"] if firmware.is_file() else [medium_device]
    chroot("/opt/openthinrdp/run", "install.finish", *given)
    if firmware.is_file():
        run("umount", at)
        at.rmdir()
    if not (TARGET / "boot/grub/grub.cfg").is_file():
        chroot("update-grub")


def complete(made: dict[str, str]) -> None:
    run("sync")  # all of it on the disk before the label says the installation is whole
    run("e2label", made["root"], "otr-root")
    run("sync")
