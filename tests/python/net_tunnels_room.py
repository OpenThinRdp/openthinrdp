"""What the tests of test_net_tunnels*.py share."""

import unittest
from typing import Any

import fakes
import places
from otr.net import openvpn
from recorder import Commands


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.ran = Commands()
        self.said: list[str] = []
        self.states: list[str] = []
        self.events: list[str] = []
        self.checked: list[str] = []
        self.patch(
            (openvpn.events, "event", self.events.append),
            (openvpn.shell, "checked", self.check),
        )

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def check(self, done: Any) -> bool:
        self.checked.append(done.args)
        return not done.returncode
