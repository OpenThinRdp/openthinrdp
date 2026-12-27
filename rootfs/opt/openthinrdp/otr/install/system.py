"""What writes on the disk: partitions, file systems, the copy of the system, the boot loader."""

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from .. import files, shell
from . import layout
from .disks import MIB

MEDIUM = Path("/run/live/medium")  # the stick the installer started from
TARGET = Path("/mnt/otr-target")
EDGE = MIB  # what is read at the start and at the end of a partition before it is believed blank
UNFINISHED = "OTR-INSTALLING"  # the label of a root file system until the installation is complete
LOG = Path("/var/log/openthinrdp/install.log")
BY = Path("/dev/disk")  # the names of the disks that stay
# in EFI/debian, the one folder the signed GRUB of Debian reads: the roots it was installed for by us
MARK = "openthinrdp"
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
            env={**os.environ, "LC_ALL": "C.UTF-8"},  # what a command says is read here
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


def ask(*command: str, none: int | None = None) -> str | None:
    """What a command that only reads says. None: it ends with the code NONE and no error, which is how it says there is
    no such thing. Failed: it could not look, which is not the same."""
    answer = shell.run(*command)
    if answer.returncode == 0:
        return answer.stdout
    if answer.returncode == none and not answer.stderr.strip():
        return None
    why = files.lines(answer.stderr.strip()) or [str(answer.returncode)]
    raise Failed(f"{command[0]}: {why[-1]}")


def table(disk: str) -> dict[str, Any]:
    """The partition table of a disk; empty when it has none."""
    try:
        return cast("dict[str, Any]", json.loads(run("sfdisk", "--json", disk))["partitiontable"])
    except Failed as why:
        if "does not contain a recognized partition table" in str(why):
            return {}
        raise


def _blkid(part: str, *options: str) -> str | None:
    said = ask("blkid", *options, "-o", "value", part, none=2)
    return None if said is None else said.strip()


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
    """Nothing is on PART. Only an answer of blkid says it, and of one that can be read: of one that cannot blkid says
    the same, without a word. Failed: it could not look."""
    _read_both_ends(part)
    return _blkid(part, "-p", "-s", "TYPE") is None


def clear_unfinished(disk: str) -> None:
    """Partitions of an installation cut short (power, a failure) go, so that their space is free again: the root with
    the label of an unfinished one, and on a GPT the one cut before it had a file system (our name, nothing on it)."""
    for part in reversed(table(disk).get("partitions", [])):
        unfinished = _blkid(part["node"], "-s", "LABEL") == UNFINISHED
        if unfinished or (part.get("name") == layout.NAME and blank(part["node"])):
            run("sfdisk", "--delete", disk, str(layout.number(part["node"])))


def write_table(disk: str, parts: list[layout.Partition], whole: bool) -> dict[str, str]:
    """PARTS written: {role: device}. WHOLE: a new table over everything; else added to the one there."""
    before = set() if whole else {p["node"] for p in table(disk).get("partitions", [])}
    if whole:
        with open(disk, "r+b") as device:  # the boot code of the old system: nothing half there may start
            device.write(bytes(440))
    options = ["--wipe=always", "--wipe-partitions=always"] if whole else ["--append", "--wipe-partitions=always"]
    run("sfdisk", *options, disk, stdin=layout.script(parts, whole))
    run("udevadm", "settle")
    after = table(disk).get("partitions", [])
    new = sorted((p for p in after if p["node"] not in before), key=lambda p: p["start"])
    if len(new) != len(parts):
        raise Failed(f"sfdisk: {len(new)} partitions made, {len(parts)} wanted")
    if whole and parts[0].role == "bios":
        # the protective MBR marked active: some old BIOSes start only from such a disk
        run("sfdisk", "--activate", disk, "1")
    return {part.role: made["node"] for part, made in zip(parts, new)}


def esp_of(disk: str) -> str:
    """The EFI partition of DISK, "" when it has none."""
    parts = table(disk).get("partitions", [])
    return next((p["node"] for p in parts if p.get("type", "").upper() in (layout.ESP, "EF")), "")


def _ours(debian: Path, esp: str) -> bool:
    """The GRUB in DEBIAN (EFI/debian of ESP) was put there by us: nothing else starts from it."""
    config, mark = debian / "grub.cfg", debian / MARK
    mine = mark.read_text(encoding="utf-8").split() if mark.is_file() else []
    text = config.read_text(encoding="utf-8", errors=files.ERRORS) if config.is_file() else ""
    if not (root := re.search(r"search\.fs_uuid (\S+)", text)):
        return bool(mine)  # ours was cut before its grub.cfg
    if root[1] in mine:
        return True
    there = ask("blkid", "-t", f"UUID={root[1]}", "-o", "device", none=2)
    if there is None:  # it starts nothing any more, and the partition is one we made
        return _blkid(esp, "-s", "LABEL") == "OTR-EFI"
    return _blkid(there.split()[0], "-s", "LABEL") in ("otr-root", UNFINISHED)  # installed before the mark


def refuse_other_debian(disk: str) -> None:
    """Installed beside, our GRUB goes into EFI/debian: that of another system is never written over."""
    esp = esp_of(disk)
    if not esp or blank(esp):
        return
    folder = Path(tempfile.mkdtemp())
    run("mount", "-o", "ro", esp, folder)
    try:
        debian = folder / "EFI/debian"
        if debian.is_dir() and any(debian.iterdir()) and not _ours(debian, esp):
            raise layout.Refused("INST_DEBIAN")
    finally:
        run("umount", folder)
        folder.rmdir()


def file_systems(made: dict[str, str], disk: str) -> dict[str, str]:
    """The new partitions formatted; an EFI partition that is there already (Windows') is used as it is."""
    esp = made.get("esp") or esp_of(disk)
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


def copy(made: dict[str, str], efi: bool) -> str:
    """The system onto the new partitions; the UUID of its root."""
    run("unsquashfs", "-f", "-d", TARGET, MEDIUM / "live/filesystem.squashfs", show=True)
    root = _blkid(made["root"], "-s", "UUID")
    esp = _blkid(made["esp"], "-s", "UUID") if efi else ""
    if not root or (efi and not esp):
        raise Failed("blkid: no UUID of a new file system")  # an fstab without it would not start
    (TARGET / "etc/fstab").write_text(fstab(root, esp or ""), encoding="utf-8")
    (TARGET / "etc/machine-id").write_text("", encoding="utf-8")  # its own, at its first start
    for name in ("dev", "proc", "sys", "run/udev"):
        (TARGET / name).mkdir(parents=True, exist_ok=True)
        run("mount", "--rbind", f"/{name}", TARGET / name)
        run("mount", "--make-rslave", TARGET / name)  # its umount does not reach ours
    return root


def chroot(*command: str, stdin: str = "") -> str:
    return run("chroot", TARGET, "env", "DEBIAN_FRONTEND=noninteractive", "LC_ALL=C.UTF-8", *command, stdin=stdin)


def stable_name(disk: str) -> str:
    """The name that stays when a disk is added: GRUB is updated on it later."""
    for folder in (BY / "by-id", BY / "by-path"):
        if names := sorted(str(name) for name in folder.glob("*") if name.resolve() == Path(disk).resolve()):
            return names[0]
    return disk


def boot_loader(disk: str, efi: bool, alongside: bool, root: str) -> None:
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
    deb = next((MEDIUM / "pool").glob(f"{package}_*.deb"), None)
    if not deb:
        raise Failed(f"{package}: not on the stick")
    run("cp", deb, TARGET / "tmp" / deb.name)
    answer = (
        f"grub-efi-amd64 grub2/force_efi_extra_removable boolean {str(not alongside).lower()}"
        if efi
        else f"grub-pc grub-pc/install_devices multiselect {stable_name(disk)}"
    )
    chroot("debconf-set-selections", stdin=f"{answer}\n")
    chroot("dpkg", "-i", f"/tmp/{deb.name}")
    (TARGET / "tmp" / deb.name).unlink()
    if efi:
        mark = TARGET / "boot/efi/EFI/debian" / MARK
        mark.parent.mkdir(parents=True, exist_ok=True)
        # written before GRUB, and the roots of before kept: cut anywhere, the folder is still told as ours
        known = mark.read_text(encoding="utf-8") if mark.is_file() else ""
        mark.write_text(f"{known}{root}\n", encoding="utf-8")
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


def finish(medium_device: str) -> list[str]:
    """The firmware of this PC, what the live stick was given (site, settings), the boot menu, one initramfs. The
    keys of the texts of what could not be done and the installation is whole without."""
    firmware, at = MEDIUM / "live/firmware.squashfs", TARGET / "mnt/otr-firmware"
    if firmware.is_file():
        at.mkdir(parents=True, exist_ok=True)
        run("mount", "-t", "squashfs", "-o", "loop,ro", firmware, at)
    given = [medium_device, "/mnt/otr-firmware"] if firmware.is_file() else [medium_device]
    said = chroot("/opt/openthinrdp/run", "install.finish", *given)
    if firmware.is_file():
        run("umount", at)
        at.rmdir()
    if not (TARGET / "boot/grub/grub.cfg").is_file():
        chroot("update-grub")
    return [key for line in files.lines(said) if line.startswith("MISSING ") for key in line.split()[1:]]


def complete(made: dict[str, str]) -> None:
    run("sync")  # all of it on the disk before the label says the installation is whole
    run("e2label", made["root"], "otr-root")
    run("sync")
