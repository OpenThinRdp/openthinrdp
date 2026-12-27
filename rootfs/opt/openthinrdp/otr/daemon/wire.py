"""The words between the kiosk and otrd: a JSON object per line. The kiosk sends one, {"do": NAME, "with": {FIELD:
VALUE}}; otrd answers {"line": TEXT} for each line of the work, then {"done": CODE}, or {"refused": WHY} and nothing was
done."""

import json
from io import BufferedIOBase
from pathlib import Path

SOCKET = Path("/run/openthinrdp/otrd.sock")
LIMIT = 131072  # bytes of a message


class Bad(ValueError):
    """Not a message."""


def write(stream: BufferedIOBase, **message: object) -> None:
    stream.write(json.dumps(message).encode("ascii") + b"\n")
    stream.flush()


def read(stream: BufferedIOBase) -> dict[str, object] | None:
    """The next message; None when there are no more."""
    line = stream.readline(LIMIT + 1)
    if not line:
        return None
    if not line.endswith(b"\n"):
        raise Bad("too long or cut")
    try:
        message = json.loads(line)
    except (ValueError, RecursionError) as e:
        raise Bad("not JSON") from e
    if not isinstance(message, dict):
        raise Bad("not an object")
    return message
