"""What the tests of test_clock_work*.py share."""

import unittest
from datetime import datetime
from typing import Any

import fakes
import places
from otr import jobs


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.events: list[str] = []
        self.done: list[str] = []
        self.patch((jobs.events, "event", self.events.append))

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)


NOW = datetime(2026, 12, 28, 10, 0)  # a Monday


def job(**more: Any) -> jobs.Job:
    made = {"id": "a", "when": "10:00", "repeat": "daily", "days": "", "action": "message", "targets": frozenset("*")}
    return jobs.Job(**{**made, "forced": False, "text": "hi", **more})
