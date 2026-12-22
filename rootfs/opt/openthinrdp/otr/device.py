"""What the device is and does now."""
from pathlib import Path

from . import files, paths

UPDATE = paths.RUN / "openthinrdp-update-progress"          # percent and version; its program holds the lock
APPLYING = paths.RUN / "openthinrdp-apply.lock"             # the settings being put in place
INSTALLED = (Path("/boot/grub/grub.cfg"), Path("/boot/firmware/config.txt"))      # how a PC starts, and a Raspberry Pi


def updating() -> int | None:
    """How much of the software update is done, 0-100; None = there is none now."""
    if not files.held(UPDATE):
        return None
    done = (files.read(UPDATE) or "").split(" ")[0]
    return int(done) if done.isdigit() else 0


def on_stick() -> bool:
    """The live system, started from the USB stick."""
    return (paths.RUN / "live/medium").is_dir() and not any(file.is_file() for file in INSTALLED)


def forgets() -> bool:
    """A stick that cannot keep the settings."""
    return on_stick() and (files.read(paths.RUN / "openthinrdp-persist") or "").strip() in ("not a live stick", "no room")


def keeps_nothing() -> bool:
    """A stick whose settings partition is not in use: what is written now is gone at the next start."""
    return on_stick() and " /run/live/persistence/" not in (files.read(Path("/proc/mounts")) or "")
