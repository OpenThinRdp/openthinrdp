"""What the tests of test_net_join*.py share."""

from otr.net import wifi_adapter
from recorder import Recorded


class Room(Recorded):
    def setUp(self) -> None:
        super().setUp()
        self.slept: list[float] = []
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
