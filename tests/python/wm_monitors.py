"""The screen of Xvfb as monitors side by side, as RandR 1.5 names them (GTK and Xinerama see them): a line of their
widths on the input each time, "done" back. X forgets them when the program that named them ends."""

import ctypes
import sys
from ctypes import c_int, c_ulong, c_void_p
from typing import Any


class Monitor(ctypes.Structure):  # XRRMonitorInfo
    _fields_ = (
        ("name", c_ulong),
        ("primary", c_int),
        ("automatic", c_int),
        ("noutput", c_int),
        ("x", c_int),
        ("y", c_int),
        ("width", c_int),
        ("height", c_int),
        ("mwidth", c_int),
        ("mheight", c_int),
        ("outputs", ctypes.POINTER(c_ulong)),
    )


class Resources(ctypes.Structure):  # the start of XRRScreenResources
    _fields_ = (
        ("timestamp", c_ulong),
        ("config", c_ulong),
        ("ncrtc", c_int),
        ("crtcs", c_void_p),
        ("noutput", c_int),
        ("outputs", ctypes.POINTER(c_ulong)),
    )


def _libraries() -> tuple[ctypes.CDLL, ctypes.CDLL]:
    x, randr = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXrandr.so.2")
    x.XOpenDisplay.restype = c_void_p
    x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [c_void_p], c_ulong
    x.XInternAtom.argtypes, x.XInternAtom.restype = [c_void_p, ctypes.c_char_p, c_int], c_ulong
    x.XSync.argtypes = [c_void_p, c_int]
    randr.XRRGetScreenResources.argtypes = [c_void_p, c_ulong]
    randr.XRRGetScreenResources.restype = ctypes.POINTER(Resources)
    randr.XRRSetMonitor.argtypes = [c_void_p, c_ulong, ctypes.POINTER(Monitor)]
    randr.XRRDeleteMonitor.argtypes = [c_void_p, c_ulong, c_ulong]
    return x, randr


def _monitors(randr: ctypes.CDLL, screen: tuple[int, int], names: list[int], widths: list[int], output: Any) -> None:
    """The monitors of these widths, side by side from the left, all shown by the one output."""
    display, root = screen
    left = 0
    for number, width in enumerate(widths):
        claimed = 0 if number else 1  # the one output of Xvfb, else X adds a monitor for it
        monitor = Monitor(names[number], not number, 0, claimed, left, 0, width, 800, 300, 200, output)
        randr.XRRSetMonitor(display, root, ctypes.byref(monitor))
        left += width


def main() -> None:
    x, randr = _libraries()
    display = x.XOpenDisplay(None)
    ignore = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)(lambda *_: 0)  # a monitor to delete that was not there
    x.XSetErrorHandler(ignore)
    root = x.XDefaultRootWindow(display)
    output = randr.XRRGetScreenResources(display, root).contents.outputs
    names = [x.XInternAtom(display, f"m{number}".encode(), 0) for number in (1, 2)]
    for line in sys.stdin:
        for name in names:
            randr.XRRDeleteMonitor(display, root, name)
        _monitors(randr, (display, root), names, list(map(int, line.split())), output)
        x.XSync(display, 0)
        print("done", flush=True)


if __name__ == "__main__":
    main()
