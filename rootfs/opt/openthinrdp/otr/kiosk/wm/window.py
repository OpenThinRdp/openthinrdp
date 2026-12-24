# Derived from Openbox 3.6.1 (client.c: client_get_all and its parts), Copyright (c) 2003-2007 Dana Jansens, 2006 Mikael
# Magnusson and the Openbox authors; GPL version 2 or later. Here under GPL version 3 or later, rewritten in Python.
"""A window the manager looks after: what its program asks of it (ICCCM, EWMH, Motif)."""

from dataclasses import dataclass, field
from typing import Any

from .geometry import Rect
from .server import Server

KINDS = ("DESKTOP", "DOCK", "TOOLBAR", "MENU", "UTILITY", "SPLASH", "DIALOG", "NORMAL", "NOTIFICATION")
STATES = ("FULLSCREEN", "MAXIMIZED_VERT", "MAXIMIZED_HORZ", "ABOVE", "BELOW", "MODAL")
FRAMED = ("NORMAL", "DIALOG", "UTILITY")  # the kinds a person moves and closes
PASSIVE = ("DOCK", "SPLASH", "NOTIFICATION")  # the kinds that never take the keyboard
NAMES = ("_NET_WM_NAME", "WM_NAME")


@dataclass(eq=False)
class Window:
    id: int
    at: Rect  # where it is
    normal: Rect  # where it is when neither full screen nor maximized
    kind: str = "NORMAL"
    parent: int = 0  # the window it is a dialog of
    title: str = ""
    states: set[str] = field(default_factory=set)
    spread: list[int] = field(default_factory=list)  # _NET_WM_FULLSCREEN_MONITORS
    positioned: bool = False  # its program said where
    wants_bar: bool = True
    input: bool = True
    take_focus: bool = False
    can_delete: bool = False
    bar: Any = None  # its title bar, while it has one

    @property
    def framed(self) -> bool:
        return self.wants_bar and self.kind in FRAMED and "FULLSCREEN" not in self.states

    @property
    def maximized(self) -> bool:
        return {"MAXIMIZED_HORZ", "MAXIMIZED_VERT"} <= self.states

    @property
    def takes_keys(self) -> bool:
        return self.kind not in PASSIVE and (self.input or self.take_focus)


def read_title(x: Server, window: Window) -> None:
    window.title = next((said for name in NAMES if (said := x.text(window.id, name))), "")


def read_hints(x: Server, window: Window) -> None:
    """WM_HINTS (does it take the keyboard) and WM_PROTOCOLS (what it can be asked)."""
    hints = x.numbers(window.id, "WM_HINTS")
    window.input = bool(hints[1]) if len(hints) > 1 and hints[0] & 1 else True
    protocols = x.numbers(window.id, "WM_PROTOCOLS")
    window.take_focus = x.atom("WM_TAKE_FOCUS") in protocols
    window.can_delete = x.atom("WM_DELETE_WINDOW") in protocols


def read_decoration(x: Server, window: Window) -> None:
    """A program that draws its own frame, or wants none, says it in the Motif hints."""
    motif = x.numbers(window.id, "_MOTIF_WM_HINTS")
    window.wants_bar = not (len(motif) > 2 and motif[0] & 2 and not motif[2])


def read_kind(x: Server, window: Window) -> None:
    parent = next(iter(x.numbers(window.id, "WM_TRANSIENT_FOR")), 0)
    window.parent = 0 if parent in (x.root, window.id) else parent
    said = x.numbers(window.id, "_NET_WM_WINDOW_TYPE")
    known = {x.atom(f"_NET_WM_WINDOW_TYPE_{kind}"): kind for kind in KINDS}
    window.kind = next((known[atom] for atom in said if atom in known), "DIALOG" if window.parent else "NORMAL")


def read(x: Server, number: int, at: Rect) -> Window:
    window = Window(number, at, at)
    read_kind(x, window)
    read_title(x, window)
    read_hints(x, window)
    read_decoration(x, window)
    asked = x.numbers(number, "_NET_WM_STATE")
    window.states = {state for state in STATES if x.atom(f"_NET_WM_STATE_{state}") in asked}
    normal = x.numbers(number, "WM_NORMAL_HINTS")
    window.positioned = bool(normal and normal[0] & 5)  # USPosition, PPosition
    return window
