"""What the fields of an operation may hold. Whatever comes from the kiosk is checked here, before any work."""

import re
from collections.abc import Callable, Mapping

from .. import files

Check = Callable[[object], bool]


def text(rule: str = r"[^\0\r\n]*", size: int = 1024) -> Check:
    """One line that is all of RULE, SIZE bytes at most."""
    pattern = re.compile(rule)
    return lambda v: isinstance(v, str) and pattern.fullmatch(v) is not None and len(files.to_bytes(v)) <= size


def several(one: Check, most: int) -> Check:
    return lambda v: isinstance(v, list) and 0 < len(v) <= most and all(one(x) for x in v)


def settings(value: object) -> bool:
    key, line = text("[A-Z][A-Z0-9_]*", 64), text(size=16384)
    return isinstance(value, dict) and 0 < len(value) <= 512 and all(key(k) and line(v) for k, v in value.items())


LINE = text()
MAC = text("[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}")
USB_ID = text("[0-9a-f]{4}:[0-9a-f]{4}")
HOST = text("[A-Za-z0-9][A-Za-z0-9.:-]{0,252}")
ACCOUNT = text(r"([A-Za-z0-9][A-Za-z0-9._@\\-]{0,103})?")
YES_NO = text("yes|no")


def wrong(fields: Mapping[str, Check], given: object) -> str | None:
    """The first thing that is not as it must be: every field, each one right, no other."""
    if not isinstance(given, dict) or not all(isinstance(k, str) for k in given):
        return "fields"
    if other := sorted(given.keys() ^ fields.keys()):
        return other[0]
    return next((name for name, right in fields.items() if not right(given[name])), None)
