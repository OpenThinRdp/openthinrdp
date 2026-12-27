"""run install.finish CDROM [FIRMWARE]: the end of an installation, in the system on the disk (system.py runs it there).
CDROM: the device the installer started from. FIRMWARE: where the firmware of the ISO is mounted."""

import sys
import time
from collections.abc import Callable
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
# The installation is whole without these, by the text that names what is missing; the others have to work
SPARE: dict[Callable[..., object], str] = {
    firmware: "INST_PART_FIRMWARE",
    site_of_the_stick: "INST_PART_SITE",
    settings_of_the_stick: "INST_PART_SETTINGS",
    live_packages: "INST_PART_PACKAGES",
    microcode: "INST_PART_PACKAGES",
}


def main(medium: Medium) -> None:
    started = time.monotonic()
    with initramfs.held():
        failed = steps.each("installation", STEPS, medium)
    failed += steps.each("installation", (whole_initramfs,), medium)
    if broken := [step.__name__ for step in failed if step not in SPARE]:
        sys.exit(f"not done: {', '.join(broken)}")
    missing = list(dict.fromkeys(SPARE[step] for step in failed))
    without = f", without: {', '.join(step.__name__ for step in failed)}" if failed else ""
    events.event(f"installation: finished in {time.monotonic() - started:.0f} s{without}")
    if missing:
        print("MISSING", *missing)  # read by system.finish


if __name__ == "__main__":
    main(Medium(*sys.argv[1:]))
