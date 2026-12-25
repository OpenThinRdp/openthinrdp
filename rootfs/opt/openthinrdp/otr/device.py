"""What the device is and does now."""

import os
import platform
import stat
import time
from pathlib import Path

from . import files, paths, shell

UPDATE = paths.RUN / "openthinrdp-update-progress"  # percent and version; its program holds the lock
UPDATE_LOCK = paths.RUN / "openthinrdp-update.lock"  # one update at a time (UPDATE only shows it: the kiosk reads it)
APPLYING = paths.RUN / "openthinrdp-applying"  # held while the settings are put in place, for who waits for the end
APPLY_LOCK = paths.RUN / "openthinrdp-apply.lock"  # one apply at a time
GRUB = Path("/boot/grub/grub.cfg")  # how a PC starts
PI_CONFIG = Path("/boot/firmware/config.txt")  # and a Raspberry Pi
UNNAMED = "thinclient"  # the host name of every image: the first start gives the device its own
NOT_A_STICK, NO_ROOM = "not a live stick", "no room"  # in paths.PERSIST: why nothing can be kept
UPDATE_MOST = 900  # seconds a switch off waits for a software update: one that takes longer is stuck


def updating() -> int | None:
    """How much of the software update is done, 0-100; None = there is none now."""
    if not files.held(UPDATE):
        return None
    done = (files.read(UPDATE) or "").split(" ")[0]
    return int(done) if files.digits(done) else 0


def still_updating(since: float) -> int | None:
    """updating() for who has waited for it since SINCE (time.monotonic): None also once it is taken for stuck."""
    return updating() if time.monotonic() - since < UPDATE_MOST else None


def version() -> str:
    """Of the files in place: of the image, or of the last package installed."""
    return files.value(paths.HOME / "VERSION")


def architecture() -> str:
    """amd64 on a PC, arm64 on a Raspberry Pi, as Debian calls them."""
    return shell.output("dpkg", "--print-architecture").strip()


def codename() -> str:
    """The release of Debian: "trixie"."""
    return platform.freedesktop_os_release()["VERSION_CODENAME"]


def installed() -> bool:
    """The system on a disk, which starts with an initramfs of its own."""
    return GRUB.is_file() or PI_CONFIG.is_file()


def on_stick() -> bool:
    """The live system, started from the USB stick."""
    return (paths.RUN / "live/medium").is_dir() and not installed()


def cannot_keep() -> bool:
    """A stick that cannot keep the settings."""
    return on_stick() and files.value(paths.PERSIST) in (NOT_A_STICK, NO_ROOM)


def not_kept_now() -> bool:
    """A stick whose settings partition is not in use: what is written now is gone at the next start."""
    return on_stick() and not persisted()


def persisted() -> bool:
    """The settings partition of the stick is in use."""
    return " /run/live/persistence/" in (files.read(Path("/proc/mounts")) or "")


def kiosk_file(name: str, last: int) -> str:
    """The last bytes of a file the kiosk wrote, read as data: never through a link it put there to a file of
    root."""
    try:
        with open(os.open(paths.KIOSK_RUN / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            found = os.fstat(f.fileno())
            if not stat.S_ISREG(found.st_mode):
                return ""
            f.seek(max(0, found.st_size - last))
            return f.read(last).decode(files.ENCODING, files.ERRORS)
    except OSError:
        return ""


def freerdp() -> str:
    """The version of FreeRDP, as its package says it: "~udp" in it = built with the UDP transport. Never asked of the
    program: stopped while it answers it can hang for good, and a shutdown waited 90 seconds for it."""
    return shell.output("dpkg-query", "-W", "-f", "${Version}", "libfreerdp-client3-3")


def session() -> str | None:
    """The user of the remote session open now ("" when the kiosk did not say it), None without one: a FreeRDP
    that takes its arguments through a pipe, as the kiosk starts it (no user or password on its command line)."""
    for process in shell.output("pgrep", "-x", "xfreerdp3").split():
        if "\0/args-from:" in (files.read(Path("/proc") / process / "cmdline") or ""):
            user = kiosk_file(paths.SESSION_USER, 256).split("\n")[0]
            return files.printable(user)
    return None
