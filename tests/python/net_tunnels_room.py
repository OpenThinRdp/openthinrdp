"""What the tests of test_net_tunnels*.py share."""

from typing import Any

from otr.net import openvpn
from recorder import Recorded


class Room(Recorded):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.states: list[str] = []
        self.patch(
            (openvpn.events, "event", self.events.append),
            (openvpn.shell, "checked", self.check),
        )

    def check(self, done: Any) -> bool:
        self.checked.append(done.args)
        return not done.returncode
