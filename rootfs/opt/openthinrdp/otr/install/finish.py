"""run install.finish CDROM [FIRMWARE]: the end of an installation, in the system on the disk (system.py runs it there).
CDROM: the device the installer started from. FIRMWARE: where the firmware of the ISO is mounted."""

import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .. import apt, boot_menu, events, files, initramfs, steps
from ..firmware import from_stick
from . import site, stick

CPU = Path("/proc/cpuinfo")
LIVE = (
    "live-boot",
    "live-boot-initramfs-tools",
    "live-config",
    "live-config-systemd",
    "live-config-sysvinit",
    "live-tools",
    "squashfs-tools",
)
# both are in the image, for any PC: the maker of the processor and the package of the other one
OTHER_MICROCODE = {"GenuineIntel": "amd64-microcode", "AuthenticAMD": "intel-microcode"}


@dataclass(frozen=True)
class Medium:
    cdrom: str
    firmware: str = ""


def firmware(medium: Medium) -> None:
    if medium.firmware:
        from_stick.install(Path(medium.firmware))


def site_of_the_stick(medium: Medium) -> None:
    site.bring(medium.cdrom)


def settings_of_the_stick(medium: Medium) -> None:
    """After the site: what was set live wins."""
    stick.bring(medium.cdrom)


def menu(_medium: Medium) -> None:
    boot_menu.set_up()


def live_packages(_medium: Medium) -> None:
    apt.remove(*LIVE)


def microcode(_medium: Medium) -> None:
    processor = files.read(CPU) or ""
    apt.remove(*(package for maker, package in OTHER_MICROCODE.items() if maker in processor))


def whole_initramfs(_medium: Medium) -> None:
    initramfs.rebuild("-k", "all")


STEPS = (firmware, site_of_the_stick, settings_of_the_stick, menu, live_packages, microcode)


def main(medium: Medium) -> None:
    started = time.monotonic()
    with initramfs.held():
        steps.each("installation", STEPS, medium)
    steps.each("installation", (whole_initramfs,), medium)
    done = "firmware, settings, boot menu, live packages, initramfs"
    events.event(f"installation: finished in {time.monotonic() - started:.0f} s ({done})")


if __name__ == "__main__":
    main(Medium(*sys.argv[1:]))
