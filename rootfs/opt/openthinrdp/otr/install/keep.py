"""What a live stick keeps for the system installed from it: which files, of which machine, brought onto the disk."""

import os
import re
import shutil
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

from .. import conf, events, files
from ..settings import save
from ..ssh_keys import well_formed
from . import disks

MACHINE_ID = "var/lib/openthinrdp/device.id"
SETTINGS = "etc/openthinrdp/openthinrdp.conf"
SSH_ALLOWED = "etc/openthinrdp/authorized_keys"
# The machine the stick was set up on gets everything it set: settings, certificates, Wi-Fi, VPN, 802.1X, the secrets
# sealed by its TPM (only this TPM opens them), its SSH host keys (the manager still knows it), its pairings.
SAME_MACHINE = (
    "etc/openthinrdp",
    "etc/wpa_supplicant/openthinrdp-wifi.conf",
    "var/lib/openthinrdp",
    "var/lib/bluetooth",
    "etc/timezone",
    "etc/ssh/ssh_host_*",
)
# Another machine (a stick prepared on one device to install many) gets only what is the same for all of them.
ANY_MACHINE = (
    SETTINGS,
    "etc/openthinrdp/site.conf",
    "etc/openthinrdp/settings-pin",
    "etc/openthinrdp/settings-pin-site",
    "etc/openthinrdp/ca",
    "etc/openthinrdp/update-key.asc",
    "etc/openthinrdp/update-key-mldsa.pem",
    SSH_ALLOWED,
    "etc/timezone",
    "var/lib/openthinrdp/lang*",
)
# Never brought: the installation has its own.
NEVER = (
    "var/lib/openthinrdp/update*",  # the state of the updates,
    "var/lib/openthinrdp/firmware*",  # of the firmware
    "var/lib/openthinrdp/.initramfs-*",  # and of the boot
    "var/lib/openthinrdp/.grub-*",
    "var/lib/openthinrdp/.dualboot",
    "var/lib/openthinrdp/.apt-updated",
    "var/lib/openthinrdp/diag*",
    "var/lib/openthinrdp/said-*",
    "var/lib/openthinrdp/network",  # the switch to networkd is made by each system
    "var/lib/openthinrdp/wifi-on",
    "var/lib/openthinrdp/pin-fails",
    MACHINE_ID,
    "etc/openthinrdp/build.env",
    "*.lock",
    "*.new",
)
# Board UUIDs that many units share tell nothing.
SHARED_UUID = "03000200-0400-0500-0006-000700080009"


@dataclass(frozen=True)
class Machine:
    """A computer, as far as it can be told apart: the UUID of its board, its network cards."""

    uuid: str
    macs: frozenset[str]

    @classmethod
    def here(cls, system: Path = Path("/sys")) -> "Machine":
        cards = [card for card in system.glob("class/net/*") if (card / "device").exists()]
        # A USB adapter moves from one computer to another: it tells a computer apart only when there is nothing else
        inside = [card for card in cards if not disks.OUTSIDE.search((card / "device").resolve().as_posix())]
        found = [files.read(card / "address") for card in inside or cards]
        uuid = files.read(system / "class/dmi/id/product_uuid") or ""
        return cls(uuid.strip().lower(), frozenset(mac.strip().lower() for mac in found if mac and mac.strip()))

    @classmethod
    def parse(cls, line: str) -> "Machine":
        words = line.split()
        uuid = words.pop(0) if words and len(words[0]) == 36 else ""
        return cls(uuid, frozenset(words))

    def line(self) -> str:
        return " ".join([self.uuid, *sorted(self.macs)]) + "\n"

    def real_uuid(self) -> str:
        real = re.fullmatch(r"[0-9a-f-]{36}", self.uuid) and not re.fullmatch(r"[0-]+|[f-]+", self.uuid)
        return self.uuid if real and self.uuid != SHARED_UUID else ""

    def same(self, other: "Machine") -> bool:
        """Two real board UUIDs decide; otherwise one network card in common."""
        if self.real_uuid() and other.real_uuid():
            return self.uuid == other.uuid
        return bool(self.macs & other.macs)


def tree(top: Path) -> Iterator[Path]:
    """TOP and all that is in it, no link followed."""
    yield top
    if top.is_dir() and not top.is_symlink():
        for child in sorted(top.iterdir()):
            yield from tree(child)


def _valid(settings: Path) -> bool:
    """By the rules of the settings page."""
    return save.save(conf.parse(files.read(settings)), save.Device(), only_check=True)[0]


class Import:
    """The files a live system wrote (the upper folder of its settings partition) onto the system installed."""

    def __init__(self, kept: Path, root: Path, here: Machine) -> None:
        self.kept, self.root = kept, root
        self.same = here.same(Machine.parse(files.read(kept / MACHINE_ID) or ""))
        self.copied = self.deleted = self.left = 0

    def run(self) -> None:
        """OSError when something was left behind; all the rest is brought first."""
        for pattern in SAME_MACHINE if self.same else ANY_MACHINE:
            for top in sorted(self.kept.glob(pattern)):
                for found in tree(top):
                    self._tried(found.relative_to(self.kept).as_posix())
        if self.copied or self.deleted:
            if not self.same:
                self.forget_name()
            self.log_summary()
        if self.left:
            raise OSError(f"{self.left} files of the live stick not brought")

    def _tried(self, name: str) -> None:
        try:
            self.take(name)
        except OSError as why:  # a stick pulled out while it wrote: the other files are still brought
            events.event(f"installation: {name} of the live stick not brought: {why}")
            self.left += 1

    def take(self, name: str) -> None:
        if any(fnmatch(name, pattern) for pattern in NEVER):
            return
        source, target = self.kept / name, self.root / name
        found = source.lstat()
        if stat.S_ISCHR(found.st_mode):
            self.delete(found, target)
        elif stat.S_ISDIR(found.st_mode):
            target.mkdir(parents=True, exist_ok=True)
            self.owned(found, target)
        elif stat.S_ISREG(found.st_mode):  # a link on a stick prepared elsewhere could point at a file of this system
            self.copy(name, source, target)

    def delete(self, found: os.stat_result, target: Path) -> None:
        """A character device 0/0 is what an overlay leaves of a file deleted in the live system."""
        if found.st_rdev:
            return
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
        self.deleted += 1

    def copy(self, name: str, source: Path, target: Path) -> None:
        # a stick of another machine holds a file nobody checked
        if name == SETTINGS and not self.same and not _valid(source):
            events.event("installation: the settings of the live stick are not valid, not taken")
            self.left += 1
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        if name == SSH_ALLOWED:
            self.allow(source, target)
            return
        target.unlink(missing_ok=True)
        shutil.copy2(source, target)
        self.owned(source.stat(), target)
        self.copied += 1

    def allow(self, source: Path, target: Path) -> None:
        """Well-formed public key lines only, as the folder of the manager gets them."""
        if keys := well_formed(source.read_bytes()):
            files.write(target, "".join(f"{key}\n" for key in keys))
            self.copied += 1

    @staticmethod
    def owned(like: os.stat_result, target: Path) -> None:
        os.chown(target, like.st_uid, like.st_gid)
        target.chmod(stat.S_IMODE(like.st_mode))

    def log_summary(self) -> None:
        if self.same:
            what = "set up live on this machine: everything kept"
        else:
            what = (
                "set up live on another machine: its settings and the site, without its name, passwords, keys and "
                "pairings (they are entered again here)"
            )
        removed = f", {self.deleted} deleted there" if self.deleted else ""
        events.event(
            f"installation: the settings of the live stick brought over ({self.copied} files{removed}), {what}"
        )

    def forget_name(self) -> None:
        settings = self.root / SETTINGS
        if settings.exists():
            text = settings.read_text(encoding=files.ENCODING, errors=files.ERRORS)
            kept = [line for line in text.split("\n") if not line.startswith("HOSTNAME=")]
            files.write(settings, "\n".join(kept), settings.stat().st_mode & 0o777)
