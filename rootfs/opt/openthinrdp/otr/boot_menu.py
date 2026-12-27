"""GRUB on a PC: direct and silent, the boot splash until the sign-in screen. Installed beside Windows the menu stays, 5
seconds, with Windows in it."""

import re
from pathlib import Path

from . import files, paths, shell

SETTINGS = Path("/etc/default/grub")
QUIET = paths.HOME / "quiet-boot"  # the words for the kernel, those of the image of the Raspberry Pi too
BESIDE = paths.STATE / ".dualboot"  # written by the installer
DONE, DONE_BESIDE = paths.STATE / ".grub-silent", paths.STATE / ".grub-dualboot"


def _set(text: str, **values: str) -> str:
    for key, value in values.items():
        others = [line for line in files.lines(text) if not re.match(rf"#*{key}=", line)]
        text = "".join(f"{line}\n" for line in [*others, f"{key}={value}"])
    return text


def set_up() -> None:
    """Once. At the installation, as the first start is silent too, and at every start until it is done."""
    if not SETTINGS.exists():  # no GRUB
        return
    text, done = SETTINGS.read_text(encoding=files.ENCODING, errors=files.ERRORS), []
    if not DONE.exists():
        quiet = f'"{QUIET.read_text(encoding="utf-8").strip()}"'
        text = _set(text, GRUB_TIMEOUT="0", GRUB_TIMEOUT_STYLE="hidden", GRUB_CMDLINE_LINUX_DEFAULT=quiet)
        done.append(DONE)
    if BESIDE.exists() and not DONE_BESIDE.exists():
        text = _set(text, GRUB_TIMEOUT="5", GRUB_TIMEOUT_STYLE="menu", GRUB_DISTRIBUTOR="OpenThinRDP")
        text = _set(text, GRUB_DISABLE_OS_PROBER="false")
        done.append(DONE_BESIDE)
    if not done:
        return
    files.write(SETTINGS, text)
    if not shell.succeeds("update-grub"):
        raise OSError("update-grub failed, tried again at the next start")
    for mark in done:
        mark.touch()
