"""What the tests of test_report_values*.py share."""

import unittest
from pathlib import Path

import fakes
import places


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.said: dict[str, str] = {}

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def output(self, program: object, *_: object, **__: object) -> str:
        return self.said.get(Path(str(program)).name, "")
