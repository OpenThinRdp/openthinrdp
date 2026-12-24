"""The wrong secrets of this device in a row, whoever they were tried for: from the 5th on each one brings a wait, at 20
the device takes no more until the manager unblocks it. They are the only limits: a fingerprint needs no authorization
of the TPM, which counts none."""

import re
import time
from collections.abc import Collection
from dataclasses import dataclass, field

from .. import files, paths

FILE = paths.STATE / "signin-fails"  # "HOW-MANY UNTIL", then a line with the name of each
WAIT_FROM, BLOCK_AT = 5, 20
FIRST_WAIT, LONGEST_WAIT = 60, 86400  # seconds: it doubles at every one
NOBODY = "-"  # tried for no name


@dataclass
class Attempts:
    wrong: int = 0
    until: int = 0  # the time the wait ends
    names: list[str] = field(default_factory=list)  # in small letters

    @classmethod
    def read(cls) -> "Attempts":
        first, *names = (files.read(FILE) or "").splitlines() or [""]
        found = re.fullmatch(r"([0-9]{1,4}) ([0-9]{1,12})", first)
        return cls(int(found[1]), int(found[2]), names) if found else cls()

    def keep(self) -> None:
        """Written even when nothing changed: OSError says that the next wrong one could not be counted."""
        FILE.parent.mkdir(parents=True, exist_ok=True)
        files.write(FILE, "\n".join((f"{self.wrong} {self.until}", *self.names, "")), 0o600)

    @property
    def blocked(self) -> bool:
        return self.wrong >= BLOCK_AT

    @property
    def wait(self) -> int:
        """Seconds from now."""
        return max(0, self.until - int(time.time()))

    def add(self, name: str) -> int:
        """Returns the seconds of wait it brings."""
        self.wrong += 1
        later = self.wrong - WAIT_FROM
        seconds = min(FIRST_WAIT << later, LONGEST_WAIT) if later >= 0 and not self.blocked else 0
        self.until = int(time.time()) + seconds
        self.names.append(name.lower() or NOBODY)
        self.keep()
        return seconds

    def got_in(self, user: str, enrolled: Collection[str], *, pin_alone: bool) -> None:
        """Forgotten are the ones tried for the name of who got in, else one's own PIN would pay for guesses at a
        colleague's, and those that could open nobody. Those for no name go too where a badge has to be held, as a bad
        reading cannot be told from a guess; with a PIN alone they could open anybody's."""
        others = {name.lower() for name in enrolled} - {user.lower()} | ({NOBODY} if pin_alone else set())
        self.names = [name for name in self.names if name in others]
        self.wrong, self.until = len(self.names), 0
        if self.names:
            self.keep()
        else:
            forget()


def forget() -> None:
    FILE.unlink(missing_ok=True)
