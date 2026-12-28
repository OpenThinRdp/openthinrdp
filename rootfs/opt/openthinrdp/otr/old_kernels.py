"""run old_kernels: what is left of the kernels Debian's updates removed. apt removes them without purging, so dpkg
keeps their settings, and with them the folder of their modules with the indexes depmod wrote (and wl, which we
build). After Debian's updates (apt-daily-upgrade.service) and after one of ours (install.sh). Never the kernel in use,
nor an installed one: the one before it, to start from should the new one fail, is installed. On a Raspberry Pi that
moved to Raspberry Pi's kernel, Debian's goes first (otr/rpi.py)."""

import os
import re
import sys
from pathlib import Path

from . import apt, device, events, rpi

MODULES = Path("/usr/lib/modules")
BOOT = Path("/boot")
PACKAGE = re.compile(r"linux-image-([0-9].*?)(-unsigned)?")  # not the meta packages, as linux-image-amd64
LEFT_BEHIND = ("modules.*", "extra/wl.ko*")  # what depmod and otr/broadcom write: nothing else is deleted


def _version(package: str) -> str:
    """Of the kernel a package is; "" when it is none."""
    found = PACKAGE.fullmatch(package)
    return found[1] if found else ""


def bootable(folder: Path, boot: Path) -> bool:
    """A folder of modules of a kernel that can be started: one without image in BOOT nor modules of its own is what a
    removed kernel left."""
    return (boot / f"vmlinuz-{folder.name}").exists() or (folder / "kernel").is_dir()


def _purge(running: str) -> None:
    left = apt.removed("linux-image-*")
    apt.purge(*(name for name in left if _version(name) not in ("", running)))


def _empty(folder: Path) -> None:
    """The folder goes when nothing but what we know was in it."""
    for pattern in LEFT_BEHIND:
        for file in folder.glob(pattern):
            file.unlink()
    for directory in (folder / "extra", folder):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()


def _sweep(running: str) -> None:
    """The folders of modules of no kernel: no package, no image in /boot, no modules of its own."""
    installed = {_version(name) for name in apt.installed("linux-image-*")} - {""}
    if not installed:  # a kernel of somebody else: nothing is judged
        return
    for folder in sorted(MODULES.iterdir()):
        if folder.name not in {running, *installed} and not bootable(folder, BOOT):
            _empty(folder)


def main() -> int:
    """Never a failed update: what goes wrong is said, and nothing else is removed."""
    if device.installed():
        try:
            rpi.drop_debian(os.uname().release)
            _purge(os.uname().release)
            _sweep(os.uname().release)
        except (apt.Refused, OSError) as why:
            events.event(f"old kernels kept: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
