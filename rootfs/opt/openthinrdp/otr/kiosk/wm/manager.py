# Derived from Openbox 3.6.1 (client.c: client_manage, client_unmanage, client_try_configure; focus.c; stacking.c;
# screen.c), Copyright (c) 2003-2007 Dana Jansens, 2006 Mikael Magnusson and the Openbox authors; GPL version 2 or
# later. Here under GPL version 3 or later, rewritten in Python.
"""The window manager of the kiosk: no frames around the programs, one desktop, no keys and no wheel of its own. The
keyboard goes to the window that arrives, back when it leaves, and to the one clicked."""

import asyncio
import traceback
from typing import Any, Protocol

from ... import events
from . import requests, xlib
from .geometry import Rect, centred, fitted, maximized, monitor_of, reachable, spread_over
from .server import Server
from .stacking import Stack
from .window import FRAMED, STATES, Window, read

NAME = "OpenThinRDP"
SUPPORTED = (
    *("_NET_SUPPORTED", "_NET_SUPPORTING_WM_CHECK", "_NET_WM_NAME", "_NET_CLIENT_LIST", "_NET_ACTIVE_WINDOW"),
    *("_NET_CLOSE_WINDOW", "_NET_WORKAREA", "_NET_CURRENT_DESKTOP", "_NET_NUMBER_OF_DESKTOPS", "_NET_FRAME_EXTENTS"),
    *("_NET_WM_STATE", "_NET_WM_FULLSCREEN_MONITORS", "_NET_WM_WINDOW_TYPE"),
    *(f"_NET_WM_STATE_{state}" for state in STATES),
)


class Bars(Protocol):
    """The title bars, drawn by whoever starts the manager (titlebar.py)."""

    @property
    def height(self) -> int: ...

    def make(self, manager: "Manager", window: Window) -> Any: ...


class Manager:
    def __init__(self, bars: Bars) -> None:
        """From now on every window of the screen comes through here, on the loop that runs."""
        self.x, self.bars = Server(), bars
        mask = xlib.REDIRECT_MASK | xlib.SUBSTRUCTURE_MASK | xlib.STRUCTURE_MASK | xlib.FOCUS_MASK
        if self.x.refused(self.x.root, mask):
            raise OSError("another window manager has the screen")
        self.windows: dict[int, Window] = {}
        self.stack = Stack(self.windows)
        self.support = self.x.support_window()
        self.monitors = self.x.monitors()
        self.focused, self.time = 0, 0  # the window that has the keyboard, the time of the last event of X
        self._announce()
        asyncio.get_running_loop().add_reader(self.x.fileno(), self.pump)
        self.pump()

    def _announce(self) -> None:
        """What programs ask before they rely on a window manager."""
        x = self.x
        for window in (x.root, self.support):
            x.set_numbers(window, "_NET_SUPPORTING_WM_CHECK", "WINDOW", [self.support])
        x.set_text(self.support, "_NET_WM_NAME", NAME)
        x.set_numbers(x.root, "_NET_SUPPORTED", "ATOM", [x.atom(name) for name in SUPPORTED])
        x.set_numbers(x.root, "_NET_NUMBER_OF_DESKTOPS", "CARDINAL", [1])
        x.set_numbers(x.root, "_NET_CURRENT_DESKTOP", "CARDINAL", [0])
        x.set_numbers(x.root, "_NET_ACTIVE_WINDOW", "WINDOW", [0])
        x.set_numbers(x.root, "_NET_CLIENT_LIST", "WINDOW", [])
        self._workarea()
        x.focus(self.support, 0)

    def _workarea(self) -> None:
        """No panel: the whole screen."""
        if found := self.x.geometry(self.x.root):
            self.x.set_numbers(self.x.root, "_NET_WORKAREA", "CARDINAL", [0, 0, found[0].width, found[0].height])

    def pump(self) -> None:
        """Every event that has arrived. Also after a request from a title bar: an answer read from X may have left
        events waiting in Xlib, which the loop cannot see. An error in one costs that event, not the manager."""
        for event in self.x.events():
            try:
                self._handle(event)
            except Exception as e:  # noqa: BLE001 - an error costs that event, not the window manager
                traceback.print_exc()
                events.event(f"window manager: {type(e).__name__} at event {event.type}")

    def _handle(self, event: Any) -> None:
        match event:
            case xlib.MapRequestEvent():
                self.manage(event.window)
            case xlib.ConfigureRequestEvent():
                requests.configure(self, event)
            case xlib.GoneEvent() if event.type == xlib.DESTROY or event.send_event or event.event == self.x.root:
                self.unmanage(event.window)
            case xlib.PropertyEvent():
                self.time = event.time
                requests.changed(self, event)
            case xlib.ClientMessageEvent():
                requests.message(self, event)
            case xlib.FocusEvent() if event.mode not in xlib.GRAB_MODES:
                self._focus_moved(event)
            case xlib.ButtonEvent():
                self.time = event.time
                try:
                    self.activate(event.window)
                finally:  # the pointer of the whole screen waits for this
                    self.x.pass_click(event.time)
            case xlib.ConfigureEvent() if event.window == self.x.root:
                self.refit()  # the screen changed: other monitors

    def manage(self, number: int) -> None:
        """A program shows a new window."""
        found = self.x.geometry(number)
        if not found or number in self.windows:
            self.x.map(number)
            return
        self.x.listen(number, xlib.PROPERTY_MASK | xlib.FOCUS_MASK)
        window = self.windows[number] = read(self.x, number, found[0])
        window.normal = self._first_place(window)
        self.arrange(window)
        self.x.set_numbers(number, "WM_STATE", "WM_STATE", [1, 0])  # NormalState
        self.x.clicks(number, caught=True)
        self.stack.arrive(number)
        self.x.map(number)
        self.settle()

    def _first_place(self, window: Window) -> Rect:
        """A dialog in the middle of its window, one that did not say where in the middle of the main monitor; every
        one with its title bar on a monitor."""
        at, bar = window.at, self.bars.height if window.framed else 0
        if "FULLSCREEN" in window.states or window.kind not in FRAMED:
            return at
        if parent := self.windows.get(window.parent):
            at = centred(at, parent.at)
        elif not window.positioned:
            at = centred(at, self.monitors[0])
        return fitted(at, monitor_of(at, self.monitors), bar)

    def _target(self, window: Window) -> Rect:
        states = window.states
        if "FULLSCREEN" in states:
            return spread_over(window.spread, self.monitors) or monitor_of(window.normal, self.monitors)
        across, down = "MAXIMIZED_HORZ" in states, "MAXIMIZED_VERT" in states
        area, bar = monitor_of(window.normal, self.monitors), self.bars.height if window.framed else 0
        return maximized(window.normal, area, bar, across=across, down=down)

    def arrange(self, window: Window) -> None:
        """Puts it where its state says, with or without a title bar, and tells its program."""
        window.at = self._target(window)
        if window.framed and not window.bar:
            window.bar = self.bars.make(self, window)
        elif not window.framed and window.bar:
            window.bar.destroy()
            window.bar = None
        if window.bar:
            window.bar.place(window.at)
        height = self.bars.height if window.bar else 0
        self.x.set_numbers(window.id, "_NET_FRAME_EXTENTS", "CARDINAL", [0, 0, height, 0])
        self.x.place(window.id, window.at)
        self.x.moved(window.id, window.at)

    def unmanage(self, number: int) -> None:
        """Its program took it away, or it is gone."""
        window = self.windows.get(number)
        if not window:
            return
        self.stack.remove(number)
        del self.windows[number]
        if window.bar:
            window.bar.destroy()
        self.x.clicks(number, caught=False)
        self.x.set_numbers(number, "WM_STATE", "WM_STATE", [0, 0])  # WithdrawnState
        self.x.delete(number, "_NET_WM_STATE")
        if self.focused == number:
            self.focused = -1  # the keyboard is nobody's: given anew, to nobody if need be
        self.settle()

    def activate(self, number: int) -> None:
        """The person wants this one."""
        if number in self.windows:
            self.stack.pick(number)
            self.settle()

    def ask(self, number: int) -> None:
        """Its program wants it in front: as if it arrived now."""
        if number in self.windows:
            self.stack.arrive(number)
            self.settle()

    def settle(self) -> None:
        """The screen and the keyboard as the stack says. The support window is the ceiling: what others show above
        every window (menus, notices) stays above."""
        order = [self.support]
        for number in reversed(self.stack.order):
            bar = self.windows[number].bar
            order += [bar.id, number] if bar else [number]
        self.x.restack(order)
        self.x.set_numbers(self.x.root, "_NET_CLIENT_LIST", "WINDOW", list(self.windows))
        self._give_keyboard(self.stack.keyboard())

    def _give_keyboard(self, number: int) -> None:
        if number == self.focused:
            return
        self._note_keyboard(number)
        window = self.windows.get(number)
        if window:
            if window.input:
                self.x.focus(number, 0)
            if window.take_focus:
                self.x.message(number, "WM_PROTOCOLS", self.x.atom("WM_TAKE_FOCUS"), self.time)
        else:
            self.x.focus(self.support, 0)

    def _note_keyboard(self, number: int) -> None:
        """Which window has the keyboard (0 = none). Its clicks are not caught: they never wait for the kiosk."""
        if self.focused in self.windows and self.focused != number:
            self.x.clicks(self.focused, caught=True)
        self.focused = number
        if number in self.windows:
            self.x.clicks(number, caught=False)
        self.x.set_numbers(self.x.root, "_NET_ACTIVE_WINDOW", "WINDOW", [number if number in self.windows else 0])

    def _focus_moved(self, event: Any) -> None:
        """A program may take the keyboard by itself (FreeRDP when the pointer enters it): we follow, else a click on
        the window we believe has it would not give it back."""
        number, arrived = event.window, event.type == xlib.FOCUS_IN
        if number == self.x.root:
            if arrived and event.detail in xlib.TO_NOBODY:  # the window that had it is gone
                self.focused = -1
                self.settle()
        elif arrived and number in self.windows and event.detail != xlib.POINTER_WINDOW:
            self.stack.used(number)
            self._note_keyboard(number)
        elif not arrived and number == self.focused and event.detail not in (xlib.INFERIOR, xlib.POINTER_WINDOW):
            self.x.clicks(number, caught=True)
            self.focused = -1

    def close(self, number: int) -> None:
        """Asked to close; a program that cannot be asked loses its connection."""
        if not (window := self.windows.get(number)):
            return
        if window.can_delete:
            self.x.message(number, "WM_PROTOCOLS", self.x.atom("WM_DELETE_WINDOW"), self.time)
        else:
            self.x.kill(number)

    def move(self, window: Window, to: Rect) -> None:
        window.normal = reachable(to, self.monitors, self.bars.height if window.framed else 0)
        self.arrange(window)

    def drag(self, number: int, x: int, y: int) -> None:
        """Moved by its title bar; a maximized window stays."""
        if (window := self.windows.get(number)) and not window.maximized:
            self.move(window, window.at._replace(x=x, y=y))

    def refit(self) -> None:
        """Monitors added, gone or moved: full screen and maximized windows follow, the others stay within reach."""
        self.monitors = self.x.monitors()
        self._workarea()
        for window in self.windows.values():
            if window.kind in FRAMED:  # with or without a title bar; full screen: where it goes back to
                area = monitor_of(window.normal, self.monitors)
                window.normal = fitted(window.normal, area, self.bars.height if window.wants_bar else 0)
            self.arrange(window)
        self.settle()
