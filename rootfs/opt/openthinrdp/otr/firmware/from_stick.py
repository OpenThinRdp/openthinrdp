"""The end of the installation, in the system on the disk: dpkg knows every firmware package there, and the disk has
none of their files. Those of the packages this hardware uses come from the stick, the others leave the records."""

import re
import shutil
from pathlib import Path

from .. import apt, events
from . import ALWAYS, catalog, drivers, installed

FIRMWARE = Path("/usr/lib/firmware")
KERNELS = Path("/usr/lib/modules")


def newest_kernel() -> str:
    """The one the system on the disk will start."""
    kernels = (folder.name for folder in KERNELS.iterdir())
    return max(kernels, key=lambda name: [int(number) for number in re.findall(r"\d+", name)])


def _used(there: set[str]) -> set[str]:
    """The packages of THERE for this hardware. No driver at all means that the hardware could not be told: then all, as
    a device without its firmware is worse than a full disk. Drivers that use none are a virtual machine."""
    kernel = newest_kernel()
    known, found = catalog.update(whole=True), drivers.of_kernel(kernel)
    try:
        wanted = drivers.declared(found, kernel)
    except OSError:
        found = set()
    if not found:
        events.event("firmware: the hardware could not be told at the installation, every firmware copied")
        return there
    return there & (ALWAYS | drivers.packages(wanted, found, known))


def _copy(folder: Path, package: str) -> None:
    """The files of PACKAGE out of FOLDER of the stick."""
    if not (names := catalog.files_of(package)):  # dpkg did not answer: it would count as copied
        raise OSError(f"dpkg lists no file of {package}")
    for name in names:
        source, target = folder / name, FIRMWARE / name
        if source.is_symlink() or source.is_file():  # an empty folder looks like a file in the records
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True)
            shutil.copy2(source, target, follow_symlinks=False)


def install(stick: Path) -> None:
    """STICK: where firmware.squashfs is mounted. A package with a file that cannot be copied leaves the records as
    those of no use do, so the device fetches it from the mirror (missing.py)."""
    there = installed()
    used = _used(there)
    for package in sorted(used):
        try:
            _copy(stick / "usr/lib/firmware", package)
        except OSError as why:
            events.event(f"firmware: {package} not copied from the stick, taken from the mirror later: {why}")
            used -= {package}
    others = there - used
    try:
        apt.remove(*others, also="firmware-")
    except apt.Refused as why:
        events.event(f"firmware: at the installation, {why}: {' '.join(sorted(others))}")
    said = f"{' '.join(sorted(used))}; left out: {' '.join(sorted(others))}"
    events.event(f"firmware: installed for this hardware: {said}")
