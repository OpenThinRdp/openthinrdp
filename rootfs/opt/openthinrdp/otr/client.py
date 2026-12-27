"""An operation asked to otrd (daemon/operations.py has the list)."""

import asyncio
import socket
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BufferedIOBase
from typing import cast

from . import events
from .daemon import wire


class Refused(Exception):
    """Nothing was done, or the work broke: the reason, for the events and never for a person."""


@dataclass
class Answer:
    code: int = 0
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _read(stream: BufferedIOBase, operation: str, answer: Answer, on_line: Callable[[str], None] | None) -> None:
    """The messages of otrd into ANSWER, up to "done"."""
    while (message := wire.read(stream)) is not None:
        match message:
            case {"line": str(line)}:
                answer.lines.append(line)
                if on_line:
                    on_line(line)
            case {"done": int(code)}:
                answer.code = code
                return
            case {"refused": why}:
                raise Refused(f"{operation}: {why}")
    raise Refused(f"{operation}: no answer")


def ask(operation: str, *, on_line: Callable[[str], None] | None = None, **fields: object) -> Answer:
    """Waits for the end: every operation has its own limit, kept by otrd. ON_LINE has each line as it comes."""
    answer = Answer()
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(str(wire.SOCKET))
            with connection.makefile("rwb") as stream:
                wire.write(stream, **{"do": operation, "with": fields})
                _read(stream, operation, answer, on_line)
    except (OSError, wire.Bad) as e:
        raise Refused(f"{operation}: {e}") from e
    return answer


async def request(operation: str, **fields: object) -> Answer:
    """The same without stopping the others who wait. A refusal is an event, and code 1."""
    try:
        # FIELDS are those of the operation, never ON_LINE
        return await asyncio.to_thread(cast("Callable[..., Answer]", ask), operation, **fields)
    except Refused as e:
        events.event(str(e))
        return Answer(code=1)
