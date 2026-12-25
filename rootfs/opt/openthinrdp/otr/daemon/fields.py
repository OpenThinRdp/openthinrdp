"""What the fields of an operation may hold. Whatever comes from the kiosk is checked here, before any work."""

import re
from collections.abc import Callable, Mapping

from .. import files
from ..settings import values
from ..signin import USER

Check = Callable[[object], bool]


def text(rule: str = rf"[^{values.CONTROL}]*", size: int = 1024) -> Check:
    """One line that is all of RULE, SIZE bytes at most."""
    pattern = re.compile(rule)
    return lambda v: isinstance(v, str) and pattern.fullmatch(v) is not None and len(files.to_bytes(v)) <= size


def several(one: Check, most: int) -> Check:
    return lambda v: isinstance(v, list) and 0 < len(v) <= most and all(one(x) for x in v)


def settings(value: object) -> bool:
    key, line = text("[A-Z][A-Z0-9_]*", 64), text(size=16384)
    return isinstance(value, dict) and 0 < len(value) <= 512 and all(key(k) and line(v) for k, v in value.items())


LINE = text()
MAC = text(values.MAC)
USB_ID = text(values.USB_ID)
HOST = text(values.HOST)
ACCOUNT = text(f"({USER.pattern})?")
YES_NO = text("yes|no")


def wrong(fields: Mapping[str, Check], given: object) -> str | None:
    """The first thing that is not as it must be: every field, each one right, no other."""
    if not isinstance(given, dict) or not all(isinstance(k, str) for k in given):
        return "fields"
    if other := sorted(given.keys() ^ fields.keys()):
        return other[0]
    return next((name for name, right in fields.items() if not right(given[name])), None)
