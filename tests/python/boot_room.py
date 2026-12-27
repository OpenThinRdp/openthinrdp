"""What the tests of test_boot*.py share."""

from fakes import Device
from otr import (
    shell,
)

NAME = "thinclient-3af1d7"


class Started(Device):
    def setUp(self) -> None:
        super().setUp()
        self.ran: list[str] = []
        self.failing = ""
        self.patch(shell, "succeeds", self.succeeds)

    def succeeds(self, *command: object, **_: object) -> bool:
        line = " ".join(map(str, command))
        self.ran.append(line)
        return not (self.failing and self.failing in line)
