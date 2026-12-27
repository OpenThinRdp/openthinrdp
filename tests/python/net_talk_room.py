"""What the tests of test_net_talk*.py share."""

import unittest

import fakes
import places
from otr.net import dot1x_port
from recorder import Commands


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.pub, self.private, self.sys = self.room / "pub", self.room / "run/private", self.room / "sys"
        self.said: list[str] = []
        self.renewed: list[str] = []
        self.ran = Commands()
        self.clock = 1000.0
        self.patch(
            (dot1x_port, "PUB", self.pub),
            (dot1x_port, "PRIVATE", self.private),
            (dot1x_port, "SYS", self.sys),
            (dot1x_port.events, "event", self.said.append),
            (dot1x_port, "renew", self.renewed.append),
            (dot1x_port, "run", self.ran),
            (dot1x_port.time, "monotonic", lambda: self.clock),
            (dot1x_port.time, "sleep", self.sleep),
        )

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def sleep(self, seconds: float) -> None:
        self.clock += seconds
