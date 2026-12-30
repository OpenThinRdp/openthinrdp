"""What the updater keeps on the disk between two runs, and what it says of itself. An older version, after going back,
reads the same files."""

import re
import time
from pathlib import Path

from .. import files, paths, shell

DIR = paths.STATE / "update"
STATUS = DIR / "status"
NOW = paths.RUN / "openthinrdp-update-now"  # a job of the manager asks for the update now
MISSING = paths.STATE / "packages-missing"  # packages the last update could not install
GITHUB_ANSWERED = DIR / "github-checked"  # what GitHub was asked when it last answered: the next check waits
GITHUB_PAUSE = 3 * 3600  # seconds between two questions to GitHub, once it answered
GUESS = 50 << 10  # KB: the size of a package not downloaded yet
VERSION = re.compile(r"[0-9A-Za-z._-]+")


def say(status: str) -> None:
    files.update(STATUS, f"{status}\n")


def now() -> str:
    return time.strftime("%d/%m %H:%M")


def reaches(version: str, other: str) -> bool:
    """VERSION is OTHER or later, as Debian compares them."""
    return shell.succeeds("dpkg", "--compare-versions", version, "ge", other)


def degraded() -> str:
    missing = files.value(MISSING)
    return f", DEGRADED: missing packages {missing}" if missing else ""


def unpacked(version: str) -> Path:
    return DIR / f"pkg-{version}"


def forget_attempts() -> None:
    """Every version is tried again at once, also one given up after 3 failures."""
    for used in DIR.glob("attempts-*"):
        used.unlink(missing_ok=True)


class Attempts:
    """The installs of a version that were started: three at most, ten minutes apart (apt can be busy on a new
    device)."""

    MOST, PAUSE = 3, 600

    def __init__(self, version: str) -> None:
        self.file = DIR / f"attempts-{version}"

    @property
    def count(self) -> int:
        """OSError: not read is not "never tried"."""
        text = files.old(self.file).strip()
        return int(text) if files.digits(text) else 0

    @count.setter
    def count(self, value: int) -> None:
        if value:
            files.write(self.file, f"{value}\n")
        else:
            self.file.unlink(missing_ok=True)

    @property
    def pausing(self) -> bool:
        return files.younger(self.file, self.PAUSE)
