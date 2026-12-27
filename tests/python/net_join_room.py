"""What the tests of test_net_join*.py share."""

import unittest

import fakes
import places
from otr.net import wifi_adapter
from recorder import Commands


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.ran = Commands()
        self.events: list[str] = []
        self.slept: list[float] = []
        self.checked: list[str] = []
        self.switched = True
        self.addresses: list[str] = []
        self.renewed: list[str] = []
        self.patch(
            (wifi_adapter, "run", self.ran),
            (wifi_adapter, "switched", lambda: self.switched),
            (wifi_adapter, "address", lambda _: self.addresses.pop(0) if self.addresses else ""),
            (wifi_adapter, "renew", self.renewed.append),
            (wifi_adapter.time, "sleep", self.slept.append),
            (wifi_adapter.events, "event", self.events.append),
            (wifi_adapter.shell, "checked", lambda done: self.checked.append(done.args)),
        )

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)
