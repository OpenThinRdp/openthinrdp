"""The wrong secrets of this device, whoever they were tried for, in two counts. In a row: from the 5th on each one
brings a wait, and whoever gets in ends the row. In all: whoever gets in leaves it as it is, else one's own PIN would
pay for guesses at a colleague's; one is forgiven every hour, and at 20 the device takes no more until the manager
unblocks it.
The TPM counts on its own (lockout.py), and only those tried on the credential of somebody."""

import re
import time
from dataclasses import dataclass

from .. import files, paths

FILE = paths.STATE / "signin-fails"  # "IN-A-ROW IN-ALL WAIT-ENDS FORGIVING-SINCE"
WAIT_FROM, BLOCK_AT = 5, 20
FIRST_WAIT, LONGEST_WAIT = 60, 86400  # seconds: it doubles at every one
FORGIVEN_EVERY = 3600  # seconds


def _brought(row: int) -> int:
    """The seconds of wait the last of a row of this length brings."""
    later = row - WAIT_FROM
    return min(FIRST_WAIT << later, LONGEST_WAIT) if later >= 0 else 0


@dataclass
class Attempts:
    row: int = 0
    total: int = 0
    until: int = 0  # the time the wait ends
    since: int = 0  # the time the hour of the next one forgiven began

    @classmethod
    def read(cls) -> "Attempts":
        """As it is now. The clock of the device may have been put back since it was written: a time of the future is
        now, and a wait is never longer than its own."""
        now = int(time.time())
        first = (files.read(FILE) or "").partition("\n")[0]
        if not re.fullmatch(r"[0-9]{1,4} [0-9]{1,12}|[0-9]{1,4} [0-9]{1,4} [0-9]{1,12} [0-9]{1,12}", first):
            return cls()
        numbers = [int(word) for word in first.split()]
        if len(numbers) == 2:  # written by a version with one count: it is both
            numbers = [numbers[0], numbers[0], numbers[1], now]
        row, total, until, since = numbers
        tried = cls(row, total, min(until, now + _brought(row)), min(since, now))
        tried._forgive(now)
        return tried

    def _forgive(self, now: int) -> None:
        """A blocked device is the manager's: nothing of it is forgiven."""
        if not self.blocked:
            hours = (now - self.since) // FORGIVEN_EVERY
            self.total = max(0, self.total - hours)
            self.since += hours * FORGIVEN_EVERY

    def keep(self) -> None:
        """Written even when nothing changed: OSError says that the next wrong one could not be counted."""
        FILE.parent.mkdir(parents=True, exist_ok=True)
        files.write(FILE, f"{self.row} {self.total} {self.until} {self.since}\n", 0o600)

    @property
    def blocked(self) -> bool:
        return self.total >= BLOCK_AT

    @property
    def wait(self) -> int:
        """Seconds from now."""
        return max(0, self.until - int(time.time()))

    def add(self) -> int:
        """Returns the seconds of wait it brings."""
        now = int(time.time())
        if not self.total:
            self.since = now
        self.row += 1
        self.total += 1
        seconds = 0 if self.blocked else _brought(self.row)
        self.until = now + seconds
        self.keep()
        return seconds

    def got_in(self) -> None:
        self.row = self.until = 0
        if self.total:
            self.keep()
        else:
            forget()


def forget() -> None:
    FILE.unlink(missing_ok=True)
