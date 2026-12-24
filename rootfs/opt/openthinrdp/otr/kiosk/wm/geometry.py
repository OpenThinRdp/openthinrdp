# Derived from Openbox 3.6.1 (client.c, place.c, screen.c), Copyright (c) 2003-2007 Dana Jansens, 2006 Mikael Magnusson
# and the Openbox authors; GPL version 2 or later. Here under GPL version 3 or later, rewritten in Python.
"""Where a window goes: over its monitors, maximized, in the middle, never with its title bar out of reach."""

from collections.abc import Sequence
from typing import NamedTuple

GRIP = 100  # pixels of a window that stay on a monitor, to take it back


class Rect(NamedTuple):
    x: int
    y: int
    width: int
    height: int


def _overlap(a: Rect, b: Rect) -> int:
    across = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    down = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    return max(0, across) * max(0, down)


def monitor_of(at: Rect, monitors: Sequence[Rect]) -> Rect:
    """The one that shows most of it; the main one for a window on none."""
    return max(monitors, key=lambda monitor: _overlap(at, monitor))


def spread_over(edges: Sequence[int], monitors: Sequence[Rect]) -> Rect | None:
    """_NET_WM_FULLSCREEN_MONITORS: the numbers of the monitors at the top, bottom, left and right edge; None when one
    of them is not there (any more)."""
    if len(edges) != 4 or not all(0 <= edge < len(monitors) for edge in edges):
        return None
    top, bottom, left, right = (monitors[edge] for edge in edges)
    return Rect(left.x, top.y, right.x + right.width - left.x, bottom.y + bottom.height - top.y)


def maximized(at: Rect, area: Rect, bar: int, *, across: bool, down: bool) -> Rect:
    """AT as wide and/or as high as the monitor AREA, under a title bar BAR high."""
    if across:
        at = at._replace(x=area.x, width=area.width)
    if down:
        at = at._replace(y=area.y + bar, height=area.height - bar)
    return at


def _between(value: int, low: int, high: int) -> int:
    return min(max(value, low), high)


def fitted(at: Rect, area: Rect, bar: int) -> Rect:
    """AT, with its title bar, wholly inside AREA: smaller if it must be."""
    width, height = min(at.width, area.width), min(at.height, area.height - bar)
    x = _between(at.x, area.x, area.x + area.width - width)
    y = _between(at.y, area.y + bar, area.y + area.height - height)
    return Rect(x, y, width, height)


def centred(at: Rect, over: Rect) -> Rect:
    return at._replace(x=over.x + (over.width - at.width) // 2, y=over.y + (over.height - at.height) // 2)


def reachable(at: Rect, monitors: Sequence[Rect], bar: int) -> Rect:
    """AT where its program or the person put it, but with enough of its top on a monitor to be taken back."""
    area = monitor_of(at, monitors)
    x = _between(at.x, area.x + GRIP - at.width, area.x + area.width - GRIP)
    y = _between(at.y, area.y + bar, area.y + area.height - GRIP // 2)
    return at._replace(x=x, y=y) if bar else at
