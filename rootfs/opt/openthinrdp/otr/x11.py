"""What only X itself can say or do: how long nobody has touched keyboard and mouse, a key pressed for the program in
front."""

import ctypes
import functools
from typing import Any


class _Idle(ctypes.Structure):  # XScreenSaverInfo
    _fields_ = (
        ("window", ctypes.c_ulong),
        ("state", ctypes.c_int),
        ("kind", ctypes.c_int),
        ("since", ctypes.c_ulong),
        ("idle", ctypes.c_ulong),
        ("events", ctypes.c_ulong),
    )


@functools.cache
def _library(name: str) -> Any:
    return ctypes.CDLL(name)


@functools.cache
def _display() -> ctypes.c_void_p:
    """One connection, kept as long as the program."""
    open_display = _library("libX11.so.6").XOpenDisplay
    open_display.restype = ctypes.c_void_p
    return ctypes.c_void_p(open_display(None))


def idle() -> float:
    """Seconds."""
    said, x = _Idle(), _library("libX11.so.6")
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    root = ctypes.c_ulong(x.XDefaultRootWindow(_display()))
    _library("libXss.so.1").XScreenSaverQueryInfo(_display(), root, ctypes.byref(said))
    return said.idle / 1000


def press(name: str) -> None:
    """A key by the name X gives it (F5)."""
    x = _library("libX11.so.6")
    x.XStringToKeysym.restype = ctypes.c_ulong
    code = x.XKeysymToKeycode(_display(), ctypes.c_ulong(x.XStringToKeysym(name.encode())))
    for down in (1, 0):
        _library("libXtst.so.6").XTestFakeKeyEvent(_display(), code, down, ctypes.c_ulong(0))
    x.XFlush(_display())
