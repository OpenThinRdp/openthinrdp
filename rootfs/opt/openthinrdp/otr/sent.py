"""What the manager sends to a command over SSH, on standard input, and the line it reads back: OK= or ERROR=."""

import sys
from collections.abc import Callable

from . import files


class Refused(Exception):
    """What is wrong with what the manager sent."""


TYPED = 1 << 16  # bytes of a form


def typed() -> str:
    """What a page of the kiosk sends a program of root, on standard input. More than a form holds: nothing of it."""
    data = sys.stdin.buffer.read(TYPED + 1)
    return "" if len(data) > TYPED else data.decode(files.ENCODING, files.ERRORS)


def receive(take: Callable[[str], str], limit: int, tag: str = "") -> int:
    """TAKE is given what was sent: a .NET program may start it with a UTF-8 mark, Windows ends the lines with CR. More
    than LIMIT bytes are refused, never cut. TAG is part of the name of the line that answers."""
    try:
        sent = sys.stdin.buffer.read(limit + 1)
        if len(sent) > limit:
            raise Refused(f"more than {limit} bytes")
        print(f"OK{tag}={take(sent.decode(errors='replace').removeprefix(chr(0xFEFF)).replace(chr(13), ''))}")
    except (Refused, OSError) as why:
        print(f"ERROR{tag}={why}")
        return 1
    return 0
