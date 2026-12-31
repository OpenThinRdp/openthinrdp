"""The pace of the attempts made by themselves: few, after growing pauses, not all the devices at the same moment."""

from dataclasses import dataclass

PAUSES = (30, 60, 120, 300)  # seconds before each of them
SPREAD = 0.2  # a pause is this much shorter or longer by chance


@dataclass
class Backoff:
    """Those made since the last session that lasted: one reconnection after a drop, then each after a longer pause,
    then no more."""

    reconnected: bool = False
    used: int = 0  # pauses of PAUSES

    def next(self) -> float | None:
        """The pause before the next one; None = no more."""
        if self.used >= len(PAUSES):
            return None
        self.used += 1
        return PAUSES[self.used - 1]

    def dropped(self) -> float | None:
        """The pause before the reconnection after a drop: the first one at once."""
        if self.reconnected:
            return self.next()
        self.reconnected = True
        return 0

    def lasted(self) -> None:
        """A session lasted: all again."""
        self.reconnected, self.used = False, 0


def spread(seconds: float, chance: float) -> float:
    """SECONDS shorter or longer by up to SPREAD; CHANCE is from 0 to 1."""
    return seconds * (1 + SPREAD * (2 * chance - 1))
