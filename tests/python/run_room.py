"""What the tests of test_run*.py share."""

import asyncio
from collections.abc import Callable, Coroutine
from pathlib import Path
from unittest import mock

from fake_events import Clock
from fakes import Device, Person
from otr.freerdp import Who
from otr.net import ports
from otr.session.run import Kept, Result, session

PASSWORD = "S3cret pass|w"


class SessionRoom(Device):
    beside: Callable[[], Coroutine[None, None, None]] | None = None

    def setUp(self) -> None:
        super().setUp()
        # the machine of a session answers, unless a test says otherwise: the addresses of the tests are nobody's
        self.patch(ports, "state", mock.AsyncMock(return_value="open"))

    def sign_in(self, person: Person | None = None, who: Who | None = None, kept: Kept | None = None) -> Result:
        self.person = person or Person()
        self.kept = kept or Kept()

        async def run() -> Result:
            self.reading = asyncio.ensure_future(self.beside()) if self.beside else None
            async with asyncio.timeout(3000):
                return await session(who or Who("frank", PASSWORD), self.desk(), self.person, self.kept)

        with asyncio.Runner(loop_factory=Clock) as runner:
            return runner.run(run())

    def said(self, *texts: str) -> None:
        for text in texts:
            self.assertIn(text, self.events())

    def tap_when(self, flag: Path) -> None:
        """A badge is shown once FreeRDP has made FLAG."""

        async def reader() -> None:
            while not flag.exists():
                await asyncio.sleep(1)
            self.badges.put_nowait("1234")

        self.beside = reader
