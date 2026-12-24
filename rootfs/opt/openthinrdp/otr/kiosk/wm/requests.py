# Derived from Openbox 3.6.1 (event.c: event_handle_client, event_handle_root), Copyright (c) 2003-2007 Dana Jansens,
# 2006 Mikael Magnusson and the Openbox authors; GPL version 2 or later. Here under GPL version 3 or later, rewritten in
# Python.
"""What programs ask the manager for: a place, a state, the front, to be closed."""

from typing import TYPE_CHECKING

from . import xlib
from .geometry import Rect
from .window import NAMES, STATES, Window, read_decoration, read_hints, read_title

if TYPE_CHECKING:
    from .manager import Manager

REMOVE, ADD = 0, 1  # of _NET_WM_STATE; 2 = the other way round


def configure(manager: "Manager", event: xlib.ConfigureRequestEvent) -> None:
    """A program that wants another place or size. Not ours: done as asked. Full screen or maximized: told no."""
    window, mask = manager.windows.get(event.window), event.value_mask
    if not window:
        manager.x.configure(
            event.window,
            mask,
            x=event.x,
            y=event.y,
            width=event.width,
            height=event.height,
            border_width=event.border_width,
            sibling=event.above,
            stack_mode=event.detail,
        )
        return
    if "FULLSCREEN" in window.states or window.maximized:
        manager.x.moved(window.id, window.at)
        # where it goes back to, or on which monitor it goes full screen: FreeRDP moves first, then asks
        window.normal = _asked(window.normal, event)
    elif mask & (xlib.X | xlib.Y | xlib.WIDTH | xlib.HEIGHT):
        manager.move(window, _asked(window.normal, event))
    if mask & xlib.STACK and event.detail == xlib.ABOVE:
        manager.ask(window.id)


def _asked(now: Rect, event: xlib.ConfigureRequestEvent) -> Rect:
    given = ((xlib.X, "x"), (xlib.Y, "y"), (xlib.WIDTH, "width"), (xlib.HEIGHT, "height"))
    return now._replace(**{name: getattr(event, name) for bit, name in given if event.value_mask & bit})


def changed(manager: "Manager", event: xlib.PropertyEvent) -> None:
    """A property of a window that we go by."""
    if not (window := manager.windows.get(event.window)):
        return
    x = manager.x
    if event.atom in (x.atom(name) for name in NAMES):
        read_title(x, window)
        if window.bar:
            window.bar.title(window.title)
    elif event.atom in (x.atom("WM_HINTS"), x.atom("WM_PROTOCOLS")):
        read_hints(x, window)
    elif event.atom == x.atom("_MOTIF_WM_HINTS"):
        read_decoration(x, window)
        manager.arrange(window)
        manager.settle()


def message(manager: "Manager", event: xlib.ClientMessageEvent) -> None:
    """A ClientMessage (EWMH). A wish to be iconified (WM_CHANGE_STATE) is not granted: with no list of the windows it
    could never come back."""
    if not (window := manager.windows.get(event.window)):
        return
    x, kind = manager.x, event.message_type
    if kind == x.atom("_NET_ACTIVE_WINDOW"):
        manager.ask(window.id)
    elif kind == x.atom("_NET_CLOSE_WINDOW"):
        manager.close(window.id)
    elif kind == x.atom("_NET_WM_STATE"):
        _state(manager, window, event.data[0], (event.data[1], event.data[2]))
    elif kind == x.atom("_NET_WM_FULLSCREEN_MONITORS"):
        window.spread = list(event.data[:4])
        manager.arrange(window)


def _state(manager: "Manager", window: Window, action: int, atoms: tuple[int, int]) -> None:
    asked = {state for state in STATES if manager.x.atom(f"_NET_WM_STATE_{state}") in atoms}
    before = set(window.states)
    if action == ADD:
        window.states |= asked
    elif action == REMOVE:
        window.states -= asked
    else:
        window.states ^= asked
    if window.states != before:
        write_states(manager, window)
        manager.arrange(window)
        manager.stack.lift(window.id)
        manager.settle()


def write_states(manager: "Manager", window: Window) -> None:
    atoms = [manager.x.atom(f"_NET_WM_STATE_{state}") for state in STATES if state in window.states]
    manager.x.set_numbers(window.id, "_NET_WM_STATE", "ATOM", atoms)
