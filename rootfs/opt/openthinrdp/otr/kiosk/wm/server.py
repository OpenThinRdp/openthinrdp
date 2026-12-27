"""The window manager's own connection to X: what it reads and what it does, in Python values. A request about a window
that is gone meanwhile (BadWindow) is normal for a window manager: it does nothing."""

import ctypes
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from . import xlib
from .geometry import Rect
from .properties import Properties

_ours: set[int] = set()
_refused: set[int] = set()  # our connections that had an error since they last looked
_next: Callable[[int, int], int] | None = None


def _error(display: int, event: int) -> int:
    """Xlib has one handler for all the connections of the program: ours say nothing, the others (GTK) keep theirs."""
    if display in _ours:
        _refused.add(display)
        return 0
    return _next(display, event) if _next else 0


_handler = xlib.ErrorHandler(_error)


class Server(Properties):
    def __init__(self) -> None:
        global _next
        self.lib = xlib.functions()
        self.display = self.lib.XOpenDisplay(None)
        if not self.display:
            raise OSError("no connection to the X server")
        _ours.add(self.display)
        previous = self.lib.XSetErrorHandler(ctypes.cast(_handler, ctypes.c_void_p))
        if previous != ctypes.cast(_handler, ctypes.c_void_p).value:
            _next = ctypes.cast(previous, xlib.ErrorHandler)
        super().__init__(self.lib, self.display)
        self.root = self.lib.XDefaultRootWindow(self.display)

    def fileno(self) -> int:
        """Readable when events arrive."""
        return int(self.lib.XConnectionNumber(self.display))

    def events(self) -> Iterator[Any]:
        """Those that have arrived, each as its structure of xlib.KINDS (others as AnyEvent). What we asked is sent."""
        while self.lib.XPending(self.display):
            event = xlib.Event()
            self.lib.XNextEvent(self.display, ctypes.byref(event))
            yield xlib.KINDS.get(event.type, xlib.AnyEvent).from_buffer_copy(event)

    def refused(self, window: int, mask: int) -> bool:
        """Whether X does not give us MASK on WINDOW (another window manager has the redirection)."""
        self.lib.XSync(self.display, 0)
        _refused.clear()
        self.lib.XSelectInput(self.display, window, mask)
        self.lib.XSync(self.display, 0)
        return self.display in _refused

    def geometry(self, window: int) -> tuple[Rect, bool] | None:
        """Where it is and whether it is override-redirect (not ours to manage); None = gone."""
        said = xlib.Attributes()
        if not self.lib.XGetWindowAttributes(self.display, window, ctypes.byref(said)):
            return None
        return Rect(said.x, said.y, said.width, said.height), bool(said.override_redirect)

    def configure(self, window: int, mask: int, **values: int) -> None:
        self.lib.XConfigureWindow(self.display, window, mask, ctypes.byref(xlib.Changes(**values)))

    def place(self, window: int, at: Rect) -> None:
        mask = xlib.X | xlib.Y | xlib.WIDTH | xlib.HEIGHT | xlib.BORDER
        self.configure(window, mask, x=at.x, y=at.y, width=at.width, height=at.height, border_width=0)

    def restack(self, top_first: Sequence[int]) -> None:
        """Each window right under the one before; the first stays where it is."""
        self.lib.XRestackWindows(self.display, (xlib.Window * len(top_first))(*top_first), len(top_first))

    def map(self, window: int) -> None:
        self.lib.XMapWindow(self.display, window)

    def support_window(self) -> int:
        """A window of one pixel out of sight, on top of those of before it: the sign of the window manager (EWMH), the
        place of the keyboard when no window takes it, the ceiling of the windows managed."""
        window = self.lib.XCreateSimpleWindow(self.display, self.root, -10, -10, 1, 1, 0, 0, 0)
        override = (ctypes.c_long * 15)()  # XSetWindowAttributes, only override_redirect (its bit: 1 << 9) is read
        override[11] = 1
        self.lib.XChangeWindowAttributes(self.display, window, 1 << 9, override)
        self.lib.XMapWindow(self.display, window)
        return int(window)

    def focus(self, window: int, time: int) -> None:
        self.lib.XSetInputFocus(self.display, window, xlib.REVERT_TO_POINTER_ROOT, time)

    def _send(self, window: int, mask: int, said: ctypes.Structure) -> None:
        event = xlib.Event.from_buffer_copy(bytes(said).ljust(ctypes.sizeof(xlib.Event), b"\0"))
        self.lib.XSendEvent(self.display, window, 0, mask, ctypes.byref(event))

    def message(self, window: int, name: str, *data: int) -> None:
        """A ClientMessage to the program of WINDOW."""
        said = xlib.ClientMessageEvent(xlib.CLIENT_MESSAGE, 0, 1, self.display, window, self.atom(name), 32)
        said.data[: len(data)] = data
        self._send(window, 0, said)

    def moved(self, window: int, at: Rect) -> None:
        """ICCCM: a program told no to its request, or only moved, learns where it is."""
        said = xlib.ConfigureEvent(
            *(xlib.CONFIGURE_NOTIFY, 0, 1, self.display, window, window),
            *(at.x, at.y, at.width, at.height, 0, 0, 0),
        )
        self._send(window, xlib.STRUCTURE_MASK, said)

    def kill(self, window: int) -> None:
        self.lib.XKillClient(self.display, window)

    def listen(self, window: int, mask: int) -> None:
        self.lib.XSelectInput(self.display, window, mask)

    def clicks(self, window: int, *, caught: bool) -> None:
        """The three buttons on a window without the keyboard reach us first (CAUGHT), to give it the keyboard. No
        wheel, no key."""
        for button in (1, 2, 3):
            self.lib.XUngrabButton(self.display, button, xlib.ANY_MODIFIER, window)
            if caught:
                self.lib.XGrabButton(
                    *(self.display, button, xlib.ANY_MODIFIER, window, 0),
                    *(xlib.BUTTON_MASK, xlib.SYNC, xlib.ASYNC, 0, 0),
                )

    def pass_click(self, time: int) -> None:
        """The click we caught goes on to the program."""
        self.lib.XAllowEvents(self.display, xlib.REPLAY_POINTER, time)

    def monitors(self) -> list[Rect]:
        """In the order of Xinerama, the one of _NET_WM_FULLSCREEN_MONITORS; the main one first."""
        xinerama, count = xlib.functions("libXinerama.so.1"), ctypes.c_int()
        found = xinerama.XineramaQueryScreens(self.display, ctypes.byref(count))
        screens = [Rect(s.x, s.y, s.width, s.height) for s in found[: count.value]] if found else []
        if found:
            self.lib.XFree(found)
        whole = self.geometry(self.root)
        return screens or ([whole[0]] if whole else [])
