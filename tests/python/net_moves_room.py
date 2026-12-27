"""What the tests of test_net_moves*.py share."""

import unittest
from typing import Any

import fakes
import places
from otr.net.migrate_device import Reach
from recorder import Commands, settings

ALL = Reach(True, True, frozenset({"fs:445"}))


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.ran = Commands()
        self.said: list[str] = []
        self.values: dict[str, str] = {}
        self.wired, self.wireless = ["enp1s0"], ["wlan0"]

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def layers(self, *_: object) -> Any:
        return settings(self.values)
