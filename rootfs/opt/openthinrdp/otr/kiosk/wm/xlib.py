"""What the window manager needs of Xlib, for ctypes: its structures and the types of its functions. libX11 is here
anyway (GTK), and reads the key of X of the kiosk, which holds for any name of the device."""

import ctypes
import functools
from ctypes import POINTER, c_char_p, c_int, c_long, c_uint, c_ulong, c_void_p
from typing import Any

from ...x11 import library

Display = c_void_p
Window = Atom = Time = c_ulong

# events
BUTTON_PRESS, DESTROY, UNMAP, MAP_REQUEST, CONFIGURE_REQUEST, PROPERTY, CLIENT_MESSAGE = 4, 17, 18, 20, 23, 28, 33
CONFIGURE_NOTIFY = 22
FOCUS_IN, FOCUS_OUT = 9, 10
# event masks
BUTTON_MASK, STRUCTURE_MASK, SUBSTRUCTURE_MASK, REDIRECT_MASK = 1 << 2, 1 << 17, 1 << 19, 1 << 20
FOCUS_MASK, PROPERTY_MASK = 1 << 21, 1 << 22
# XConfigureWindow: which values are given
X, Y, WIDTH, HEIGHT, BORDER, SIBLING, STACK = (1 << bit for bit in range(7))
ABOVE = 0  # stack mode
ANY_MODIFIER = 1 << 15
GRAB_MODES = (1, 2)  # of a focus event: the keyboard grabbed or given back, not moved
# details of a focus event: to a window inside this one, to the one under the pointer, to the root or to nobody
INFERIOR, POINTER_WINDOW, TO_NOBODY = 2, 5, (6, 7)
SYNC, ASYNC, REPLAY_POINTER = 0, 1, 2  # grabs
REVERT_TO_POINTER_ROOT = 1


# where a window is, in the structures of Xlib that say it
_PLACE = (*((name, c_int) for name in ("x", "y", "width", "height")), ("border_width", c_int))


class _Event(ctypes.Structure):
    _fields_ = (("type", c_int), ("serial", c_ulong), ("send_event", c_int), ("display", Display))


class AnyEvent(_Event):
    _fields_ = (("window", Window),)


class MapRequestEvent(_Event):
    _fields_ = (("parent", Window), ("window", Window))


class GoneEvent(_Event):  # XUnmapEvent, XDestroyWindowEvent
    _fields_ = (("event", Window), ("window", Window))


class ConfigureRequestEvent(_Event):
    _fields_ = (
        ("parent", Window),
        ("window", Window),
        *_PLACE,
        ("above", Window),
        ("detail", c_int),
        ("value_mask", c_ulong),
    )


class ConfigureEvent(_Event):
    _fields_ = (
        ("event", Window),
        ("window", Window),
        *_PLACE,
        ("above", Window),
        ("override_redirect", c_int),
    )


class PropertyEvent(_Event):
    _fields_ = (("window", Window), ("atom", Atom), ("time", Time), ("state", c_int))


class ClientMessageEvent(_Event):
    _fields_ = (("window", Window), ("message_type", Atom), ("format", c_int), ("data", c_long * 5))


class FocusEvent(_Event):
    _fields_ = (("window", Window), ("mode", c_int), ("detail", c_int))


class ButtonEvent(_Event):
    _fields_ = (
        ("window", Window),
        ("root", Window),
        ("subwindow", Window),
        ("time", Time),
        ("x", c_int),
        ("y", c_int),
        ("x_root", c_int),
        ("y_root", c_int),
        ("state", c_uint),
        ("button", c_uint),
        ("same_screen", c_int),
    )


class Event(ctypes.Union):  # XEvent
    _fields_ = (("type", c_int), ("pad", c_long * 24))


KINDS: dict[int, type[_Event]] = {
    BUTTON_PRESS: ButtonEvent,
    FOCUS_IN: FocusEvent,
    FOCUS_OUT: FocusEvent,
    DESTROY: GoneEvent,
    UNMAP: GoneEvent,
    MAP_REQUEST: MapRequestEvent,
    CONFIGURE_REQUEST: ConfigureRequestEvent,
    CONFIGURE_NOTIFY: ConfigureEvent,
    PROPERTY: PropertyEvent,
    CLIENT_MESSAGE: ClientMessageEvent,
}


class Attributes(ctypes.Structure):  # XWindowAttributes
    _fields_ = (
        *_PLACE,
        ("depth", c_int),
        ("visual", c_void_p),
        ("root", Window),
        ("kind", c_int),
        ("bit_gravity", c_int),
        ("win_gravity", c_int),
        ("backing_store", c_int),
        ("backing_planes", c_ulong),
        ("backing_pixel", c_ulong),
        ("save_under", c_int),
        ("colormap", c_ulong),
        ("map_installed", c_int),
        ("map_state", c_int),
        ("all_event_masks", c_long),
        ("your_event_mask", c_long),
        ("do_not_propagate_mask", c_long),
        ("override_redirect", c_int),
        ("screen", c_void_p),
    )


class Changes(ctypes.Structure):  # XWindowChanges
    _fields_ = (
        *_PLACE,
        ("sibling", Window),
        ("stack_mode", c_int),
    )


class Screen(ctypes.Structure):  # XineramaScreenInfo
    _fields_ = (
        ("number", c_int),
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_short),
        ("height", ctypes.c_short),
    )


ErrorHandler = ctypes.CFUNCTYPE(c_int, Display, c_void_p)

# name: what it gives back, what it takes (a table, one function a line)
_X11: dict[str, tuple[Any, ...]] = {
    "XOpenDisplay": (Display, c_char_p),
    "XDefaultRootWindow": (Window, Display),
    "XInternAtom": (Atom, Display, c_char_p, c_int),
    "XConnectionNumber": (c_int, Display),
    "XPending": (c_int, Display),
    "XNextEvent": (c_int, Display, POINTER(Event)),
    "XSync": (c_int, Display, c_int),
    "XSelectInput": (c_int, Display, Window, c_long),
    "XSetErrorHandler": (c_void_p, c_void_p),
    "XGetWindowProperty": (
        *(c_int, Display, Window, Atom, c_long, c_long, c_int, Atom),
        *(POINTER(Atom), POINTER(c_int), POINTER(c_ulong), POINTER(c_ulong), POINTER(c_void_p)),
    ),
    "XChangeProperty": (c_int, Display, Window, Atom, Atom, c_int, c_int, c_void_p, c_int),
    "XDeleteProperty": (c_int, Display, Window, Atom),
    "XFree": (c_int, c_void_p),
    "XGetWindowAttributes": (c_int, Display, Window, POINTER(Attributes)),
    "XConfigureWindow": (c_int, Display, Window, c_uint, POINTER(Changes)),
    "XRestackWindows": (c_int, Display, POINTER(Window), c_int),
    "XMapWindow": (c_int, Display, Window),
    "XCreateSimpleWindow": (Window, Display, Window, c_int, c_int, c_uint, c_uint, c_uint, c_ulong, c_ulong),
    "XChangeWindowAttributes": (c_int, Display, Window, c_ulong, c_void_p),
    "XSetInputFocus": (c_int, Display, Window, c_int, Time),
    "XSendEvent": (c_int, Display, Window, c_int, c_long, POINTER(Event)),
    "XKillClient": (c_int, Display, Window),
    "XGrabButton": (
        *(c_int, Display, c_uint, c_uint, Window, c_int),
        *(c_uint, c_int, c_int, Window, c_ulong),
    ),
    "XUngrabButton": (c_int, Display, c_uint, c_uint, Window),
    "XAllowEvents": (c_int, Display, c_int, Time),
}
_OTHERS: dict[str, dict[str, tuple[Any, ...]]] = {
    "libXinerama.so.1": {"XineramaQueryScreens": (POINTER(Screen), Display, POINTER(c_int))},
}


@functools.cache
def functions(name: str = "libX11.so.6") -> Any:
    """The library NAME with the types of the functions used here: without them a window id or a pointer is cut to
    32 bits."""
    loaded = library(name)
    for function, (result, *arguments) in _OTHERS.get(name, _X11).items():
        getattr(loaded, function).restype = result
        getattr(loaded, function).argtypes = arguments
    return loaded
