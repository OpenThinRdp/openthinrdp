"""A fake event loop and the fake events of the devices of the kernel."""

import asyncio
import time
from typing import Any, Self

from fakes import SPEED


class Clock(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        super().__init__()
        self.started = time.monotonic()
        select = self._selector.select  # type: ignore[attr-defined]  # the selector of the loop, not in the types

        def faster(limit: float | None = None) -> Any:
            return select(None if limit is None else limit / SPEED)

        self._selector.select = faster  # type: ignore[attr-defined]  # the same: replaced by the faster one

    def time(self) -> float:
        return self.started + (time.monotonic() - self.started) * SPEED


class Uevents:
    changed: asyncio.Queue[None]

    def __init__(self, subsystem: str) -> None:
        pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    async def next(self) -> dict[str, str]:
        await Uevents.changed.get()
        return {}
