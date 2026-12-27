"""What the tests of test_system_steps*.py share."""

import unittest

import fakes
import places
from otr import apply
from recorder import settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.done: list[str] = []
        self.events: list[str] = []
        self.values: dict[str, str] = {}
        self.patch((apply.events, "event", self.events.append))

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def note(self, *words: object) -> bool:
        self.done.append(" ".join(str(word) for word in words))
        return True

    def run_of(self, now: bool = True, **values: str) -> apply.Run:
        return apply.Run(settings(values), now)
