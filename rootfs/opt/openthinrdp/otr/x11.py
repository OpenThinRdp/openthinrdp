"""What only X itself can say or do: how long nobody has touched keyboard and mouse, a key pressed for the program in
front."""

import asyncio
import ctypes
import functools
import math
from collections.abc import Callable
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


_DISPLAY, _ID = ctypes.c_void_p, ctypes.c_ulong
# library -> name: what it gives back, what it takes. Without them a pointer or a window id is cut to 32 bits.
_TYPES: dict[str, dict[str, tuple[Any, ...]]] = {
    "libX11.so.6": {
        "XOpenDisplay": (_DISPLAY, ctypes.c_char_p),
        "XDefaultRootWindow": (_ID, _DISPLAY),
        "XStringToKeysym": (_ID, ctypes.c_char_p),
        "XKeysymToKeycode": (ctypes.c_ubyte, _DISPLAY, _ID),
        "XFlush": (ctypes.c_int, _DISPLAY),
        "XResetScreenSaver": (ctypes.c_int, _DISPLAY),
    },
    "libXss.so.1": {"XScreenSaverQueryInfo": (ctypes.c_int, _DISPLAY, _ID, ctypes.POINTER(_Idle))},
    "libXtst.so.6": {"XTestFakeKeyEvent": (ctypes.c_int, _DISPLAY, ctypes.c_uint, ctypes.c_int, _ID)},
}


def declare(loaded: Any, table: dict[str, tuple[Any, ...]]) -> None:
    """The types of the functions of TABLE, set on the library LOADED."""
    for function, (result, *arguments) in table.items():
        getattr(loaded, function).restype = result
        getattr(loaded, function).argtypes = arguments


@functools.cache
def library(name: str) -> Any:
    loaded = ctypes.CDLL(name)
    declare(loaded, _TYPES.get(name, {}))
    return loaded


@functools.cache
def _display() -> int:
    """One connection, kept as long as the program."""
    return int(library("libX11.so.6").XOpenDisplay(None))


def idle() -> float:
    """Seconds."""
    said, x = _Idle(), library("libX11.so.6")
    library("libXss.so.1").XScreenSaverQueryInfo(_display(), x.XDefaultRootWindow(_display()), ctypes.byref(said))
    return float(said.idle) / 1000


def wake() -> None:
    """As if somebody had touched the keyboard: a screen switched off comes back (kiosk/screen_off.py)."""
    library("libX11.so.6").XResetScreenSaver(_display())
    library("libX11.so.6").XFlush(_display())


async def untouched(most: float, look: float, going_on: Callable[[], bool] = lambda: False) -> None:
    """Over once nobody has touched keyboard and mouse for MOST seconds, looked at every LOOK seconds; never while
    something is GOING_ON, and counted again after it."""
    loop, busy_at = asyncio.get_running_loop(), -math.inf
    while True:
        await asyncio.sleep(look)
        if going_on():
            busy_at = loop.time()
        elif min(idle(), loop.time() - busy_at) >= most:
            return


def press(name: str) -> None:
    """A key by the name X gives it (F5)."""
    x = library("libX11.so.6")
    code = x.XKeysymToKeycode(_display(), x.XStringToKeysym(name.encode()))
    for down in (1, 0):
        library("libXtst.so.6").XTestFakeKeyEvent(_display(), code, down, 0)
    x.XFlush(_display())
