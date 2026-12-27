"""What the tests of test_session*.py share."""

import asyncio
import json
from typing import Any

from otr.session.after import (
    Attempt,
    Memory,
    Next,
    judge,
)
from otr.session.progress import End, Progress, Stage


def told(*events: dict[str, object]) -> Progress:
    """One line a second."""
    p = Progress(0.0)
    for second, event in enumerate(events, 1):
        p.line(json.dumps(event), float(second))
    return p


def to(name: str) -> dict[str, object]:
    return {"event": "connecting", "server": name, "port": 3389}


ANSWERED: dict[str, object] = {"event": "answered"}


WINDOW: dict[str, object] = {"event": "window"}


def alive(received: int, rtt: int, *, udp: bool = False) -> dict[str, object]:
    return {"event": "alive", "udp": udp, "received": received, "sent": 0, "rtt": rtt, "bandwidth": 0}


def judged(code: int, stage: Stage = Stage.WINDOW, seconds: float = 600, **given: Any) -> Next:
    """GIVEN: memory, info and error of the end, there (the computer answers); the rest is of the attempt."""
    memory = given.pop("memory", None) or Memory()
    end = End(code, given.pop("info", 0), given.pop("error", ""))
    there = given.pop("there", False)

    async def still_there() -> bool:
        return bool(there)

    return asyncio.run(judge(Attempt(end, stage, seconds, **given), memory, 1000.0, still_there))
