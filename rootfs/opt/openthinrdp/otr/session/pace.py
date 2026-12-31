"""The pace of the attempts made by themselves to a session collection of RDS: few, after growing pauses, not all the
devices at the same moment. Elsewhere (a pool of virtual machines, one PC, no broker) the attempts are not paced."""

from dataclasses import dataclass

PAUSES = (30, 60, 120, 300)  # seconds before each of them
SPREAD = 0.2  # a pause is this much shorter or longer by chance
# how LOAD_BALANCE_INFO of a session collection starts with the broker of Windows; a pool of VMs is tsv://VMResource
SESSION_COLLECTION = "tsv://ms terminal services plugin"


def session_hosts(load_balance_info: str) -> bool:
    return load_balance_info.lstrip().lower().startswith(SESSION_COLLECTION)


@dataclass
class Backoff:
    """Those made since the last session that lasted: one reconnection after a drop, then each after a longer pause,
    then no more."""

    reconnected: bool = False
    used: int = 0  # pauses of PAUSES
    drops: int = 0  # in a row, where the attempts are not paced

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

    def after_a_drop(self, *, paced: bool, counted: bool, lasted: bool, most: int) -> float | None:
        """Seconds before the reconnection after a drop, 0 = at once; None = not opened again by itself. COUNTED: a
        drop, not opened again from here on purpose. Not PACED (as before 0.5.1): at once, up to MOST in a row."""
        if not paced:
            if counted:
                self.drops = 1 if lasted else self.drops + 1
            return 0 if self.drops <= most else None
        if not counted:
            return 0
        if lasted:
            self.lasted()
        return self.dropped()

    def lasted(self) -> None:
        """A session lasted: all again."""
        self.reconnected, self.used = False, 0


def spread(seconds: float, chance: float) -> float:
    """SECONDS shorter or longer by up to SPREAD; CHANCE is from 0 to 1."""
    return seconds * (1 + SPREAD * (2 * chance - 1))
