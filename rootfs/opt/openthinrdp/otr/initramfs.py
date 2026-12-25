"""The initramfs of the system on the disk."""

import contextlib
import re
from collections.abc import Iterator
from pathlib import Path

from . import files, hardware, net, paths, shell

ETC = Path("/etc/initramfs-tools")
LOCK, WAIT = paths.RUN / "openthinrdp-initramfs.lock", 900  # seconds: a slow device takes minutes for one
FITTED = paths.STATE / ".initramfs-dep"


def rebuild(*options: str) -> None:
    """One at a time: the first start fits it to the machine while the boot splash may be changing in it."""
    with files.locked(LOCK, WAIT) as mine:
        if not mine:
            raise OSError("another update of the initramfs held the lock")
        if not shell.succeeds("update-initramfs", "-u", *options):
            raise OSError("update-initramfs failed")


@contextlib.contextmanager
def held() -> Iterator[None]:
    """Packages that come and go in the block do not make it again each."""
    settings = ETC / "update-initramfs.conf"
    ours = "update_initramfs=no # held by OpenThinRDP"
    before = settings.read_text(encoding="utf-8")  # not read is not empty: it would be written back so
    # a block cut in the middle (power off) left our line: it was "yes", as Debian has it
    before = before.replace(ours, "update_initramfs=yes")
    files.write(settings, re.sub("^update_initramfs=.*", ours, before, flags=re.MULTILINE))
    try:
        yield
    finally:
        files.write(settings, before)


def _is_wifi(module: str) -> bool:
    """Nothing uses it before the disk, and loaded there it misses the half it asks for later (iwlwifi without
    iwlmvm): after a kernel update the device would have no Wi-Fi at all."""
    said = shell.run("modinfo", "-F", "depends", module)
    if said.returncode:  # not known is not "no Wi-Fi": fitted at a later start
        raise OSError(f"modinfo {module}: {said.stderr.strip() or said.returncode}")
    needed = said.stdout.strip().split(",")
    return bool({"cfg80211", "mac80211"} & set(needed))


def fit() -> None:
    """Once, on a PC: only the drivers of this machine, 18 MB instead of 137, some seconds less at every start from an
    eMMC. Those of the screen and of the wired network by name, for the boot splash and an early network."""
    if FITTED.exists():
        return
    settings, listed = ETC / "initramfs.conf", ETC / "modules"
    text = settings.read_text(encoding="utf-8")
    files.update(settings, re.sub("^MODULES=.*", "MODULES=dep", text, flags=re.MULTILINE))
    adapters = [*(hardware.SYS / "class/drm").glob("card[0-9]/device"), *net.SYS.glob("*/device")]
    in_use = {hardware.driver(adapter) for adapter in adapters}
    wanted = {name for name in in_use if name and shell.succeeds("modinfo", name) and not _is_wifi(name)}
    there = files.lines(listed.read_text(encoding="utf-8")) if listed.exists() else []
    files.update(listed, "".join(f"{line}\n" for line in [*there, *sorted(wanted - set(there))]))
    rebuild()
    FITTED.touch()
