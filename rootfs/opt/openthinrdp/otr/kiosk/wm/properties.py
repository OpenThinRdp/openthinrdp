"""What is written on a window, read and written: the properties of X."""

import ctypes
from collections.abc import Sequence
from typing import Any

from . import xlib


class Properties:
    def __init__(self, lib: Any, display: int) -> None:
        self.lib, self.display = lib, display
        self.atoms: dict[str, int] = {}

    def atom(self, name: str) -> int:
        if name not in self.atoms:
            self.atoms[name] = self.lib.XInternAtom(self.display, name.encode(), 0)
        return self.atoms[name]

    def _property(self, window: int, name: str) -> tuple[int, ctypes.c_void_p, int]:
        """Its format (8 or 32, 0 = not there), its items and how many; the caller frees them."""
        kind, form, count, after = xlib.Atom(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
        data = ctypes.c_void_p()
        status = self.lib.XGetWindowProperty(
            *(self.display, window, self.atom(name), 0, 1024, 0, 0),
            *(ctypes.byref(out) for out in (kind, form, count, after, data)),
        )
        return (0, data, 0) if status else (form.value, data, count.value)

    def numbers(self, window: int, name: str) -> list[int]:
        """A property of 32-bit values: atoms, windows, hints."""
        form, data, count = self._property(window, name)
        found = ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[:count] if form == 32 else []
        if data:
            self.lib.XFree(data)
        return found

    def text(self, window: int, name: str) -> str:
        """A property of text; some programs end it with a NUL, or write more texts after one."""
        form, data, count = self._property(window, name)
        found = ctypes.string_at(data, count).partition(b"\0")[0].decode(errors="replace") if form == 8 else ""
        if data:
            self.lib.XFree(data)
        return found

    def set_numbers(self, window: int, name: str, kind: str, values: Sequence[int]) -> None:
        items = (ctypes.c_ulong * len(values))(*values)
        self.lib.XChangeProperty(self.display, window, self.atom(name), self.atom(kind), 32, 0, items, len(values))

    def set_text(self, window: int, name: str, value: str) -> None:
        said = value.encode()
        utf8 = self.atom("UTF8_STRING")
        self.lib.XChangeProperty(self.display, window, self.atom(name), utf8, 8, 0, said, len(said))

    def delete(self, window: int, name: str) -> None:
        self.lib.XDeleteProperty(self.display, window, self.atom(name))
