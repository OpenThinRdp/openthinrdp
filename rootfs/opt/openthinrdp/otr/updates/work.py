"""What the updater keeps on the disk between two runs, and what it says of itself. An older version, after going back,
reads the same files."""

import re
import subprocess
import time
from pathlib import Path

from .. import files, paths

DIR = paths.STATE / "update"
STATUS = DIR / "status"
NEWER = paths.RUN / "openthinrdp-newer"  # a band of the sign-in screen: a newer version, not for this device to install
NOW = paths.RUN / "openthinrdp-update-now"  # a job of the manager asks for the update now
MISSING = paths.STATE / "packages-missing"  # packages the last update could not install
VERSION = re.compile(r"[0-9A-Za-z._-]+")


def github_answered() -> Path:
    """What GitHub was asked when it last answered: the next check waits from then."""
    return DIR / "github-checked"


def say(status: str) -> None:
    files.write(STATUS, f"{status}\n")


def now() -> str:
    return time.strftime("%d/%m %H:%M")


def running() -> str:
    """The version of the files in place: of the image, or of the last package installed."""
    return (files.read(paths.HOME / "VERSION") or "").strip()


def reaches(version: str, other: str) -> bool:
    """VERSION is OTHER or later, as Debian compares them."""
    return (
        subprocess.run(
            ["dpkg", "--compare-versions", version, "ge", other], stderr=subprocess.DEVNULL, check=False
        ).returncode
        == 0
    )


def degraded() -> str:
    missing = (files.read(MISSING) or "").strip()
    return f", DEGRADED: missing packages {missing}" if missing else ""


def package(version: str) -> Path:
    return DIR / f"pkg-{version}"


def younger(file: Path, seconds: float) -> bool:
    """FILE is there, written less than SECONDS ago. One of the future (a clock set back) is not."""
    try:
        return 0 <= time.time() - file.stat().st_mtime < seconds
    except OSError:
        return False


class Attempts:
    """The installs of a version that were started: three at most, ten minutes apart (apt can be busy on a new
    device)."""

    MOST, PAUSE = 3, 600

    def __init__(self, version: str) -> None:
        self.file = DIR / f"attempts-{version}"

    @property
    def count(self) -> int:
        text = (files.read(self.file) or "").strip()
        return int(text) if text.isdigit() else 0

    @count.setter
    def count(self, value: int) -> None:
        if value:
            files.write(self.file, f"{value}\n")
        else:
            self.file.unlink(missing_ok=True)

    @property
    def pausing(self) -> bool:
        return younger(self.file, self.PAUSE)
