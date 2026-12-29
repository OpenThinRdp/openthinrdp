"""The screen switched off when nobody uses the kiosk (SCREEN_OFF_MINUTES), never during a session.

A black window over every monitor holds keyboard, pointer and touch, and the monitors are put to sleep (DPMS; where
they cannot, the black stays). What wakes the screen reaches this window alone: neither a field nor a button gets it."""

import asyncio
import time

from gi.repository import Gdk, Gtk

from .. import device, x11
from . import xserver
from .screens.display import Display
from .state import Kiosk

MINUTE = 60  # seconds
LOOK = 1  # seconds between looks while the screen is on
LOOK_DARK = 0.05
SETTLE = 0.25  # seconds after what wakes the screen: the press of a tap comes after its movement
HELD_MOST = 10  # seconds: a key whose release is lost does not keep the screen black
EVENTS = (
    Gdk.EventMask.KEY_PRESS_MASK
    | Gdk.EventMask.KEY_RELEASE_MASK
    | Gdk.EventMask.BUTTON_PRESS_MASK
    | Gdk.EventMask.BUTTON_RELEASE_MASK
    | Gdk.EventMask.POINTER_MOTION_MASK
    | Gdk.EventMask.SCROLL_MASK
    | Gdk.EventMask.TOUCH_MASK
)
PRESSES = (Gdk.EventType.KEY_PRESS, Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN)
RELEASES = (
    Gdk.EventType.KEY_RELEASE,
    Gdk.EventType.BUTTON_RELEASE,
    Gdk.EventType.TOUCH_END,
    Gdk.EventType.TOUCH_CANCEL,
)
WAKES = (*PRESSES, *RELEASES, Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.TOUCH_UPDATE, Gdk.EventType.SCROLL)


def _held(event: Gdk.Event) -> object:
    """Which key, button or finger."""
    if event.type in (Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE):
        return ("key", event.key.hardware_keycode)
    if event.type in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
        return ("button", event.button.button)
    return ("finger", event.touch.sequence)


def _desktop() -> tuple[int, int, int, int]:
    """All the monitors in one rectangle."""
    monitors = Display.monitors()
    left, top = min(m.x for m in monitors), min(m.y for m in monitors)
    return left, top, max(m.x + m.width for m in monitors) - left, max(m.y + m.height for m in monitors) - top


class Shade:
    """The black window."""

    def __init__(self) -> None:
        self.woken = 0.0  # when the first thing that wakes the screen came; 0 = nothing yet
        self.down: set[object] = set()  # pressed and not released
        self.place: tuple[int, int, int, int] | None = None
        self.window = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.window.set_app_paintable(True)
        self.window.add_events(EVENTS)
        self.window.connect("draw", self._black)
        self.window.connect("event", self._event)

    @staticmethod
    def _black(_: Gtk.Widget, context: object) -> bool:
        context.set_source_rgb(0, 0, 0)  # type: ignore[attr-defined]
        context.paint()  # type: ignore[attr-defined]
        return True

    def _event(self, _: Gtk.Widget, event: Gdk.Event) -> bool:
        if event.type not in WAKES:
            return False
        self.wake()
        if event.type in PRESSES:
            self.down.add(_held(event))
        elif event.type in RELEASES:
            self.down.discard(_held(event))
        return True

    def wake(self) -> None:
        self.woken = self.woken or time.monotonic()

    def cover(self) -> bool:
        """Over the monitors as they are now; True = they are others than at the last look."""
        place = _desktop()
        if place == self.place:
            return False
        self.place = place
        self.window.move(place[0], place[1])
        self.window.resize(place[2], place[3])
        self.window.set_size_request(place[2], place[3])
        return True

    def take(self) -> bool:
        """False = keyboard and pointer cannot be had: the screen stays on, or what wakes it would reach a field."""
        self.cover()
        self.window.show()
        surface = self.window.get_window()
        nothing = Gdk.Cursor.new_for_display(surface.get_display(), Gdk.CursorType.BLANK_CURSOR)
        surface.set_cursor(nothing)
        seat = surface.get_display().get_default_seat()
        if seat.grab(surface, Gdk.SeatCapabilities.ALL, False, nothing, None, None) != Gdk.GrabStatus.SUCCESS:
            return False
        self.window.grab_add()  # not to a list or a menu that was open either
        return True

    def over(self) -> bool:
        """The screen has been woken, and nothing that woke it is still pressed."""
        if not self.woken:
            return False
        since = time.monotonic() - self.woken
        return since >= HELD_MOST or (since >= SETTLE and not self.down)

    def lift(self) -> None:
        self.window.get_display().get_default_seat().ungrab()
        self.window.destroy()


def seconds(kiosk: Kiosk) -> float:
    """Without input before the screen is switched off; 0 = never."""
    return kiosk.settings.number("SCREEN_OFF_MINUTES", 0) * MINUTE


def _in_use(kiosk: Kiosk) -> bool:
    """A session, a web page (it may be there to be read), a software update."""
    return kiosk.busy or kiosk.browsing or device.updating() is not None


async def _dark(kiosk: Kiosk) -> None:
    """From black to the screen as it was."""
    shade = Shade()
    if not shade.take():
        shade.lift()
        return
    since = time.monotonic()
    try:
        await xserver.go_dark()
        while not shade.over() and seconds(kiosk) and not _in_use(kiosk):
            if shade.cover():  # a monitor plugged in comes up lit
                await xserver.go_dark()
            await asyncio.sleep(LOOK_DARK)
            # input the window did not get: a badge shown, a question of the schedule (x11.wake)
            if x11.idle() < time.monotonic() - since:
                shade.wake()
    finally:
        shade.lift()
        await xserver.stay_on()


async def watch(kiosk: Kiosk) -> None:
    """For as long as the kiosk runs. The minutes are counted again after a session, a web page or an update."""
    used = time.monotonic()
    while True:
        await asyncio.sleep(LOOK)
        wait = seconds(kiosk)
        if not wait or _in_use(kiosk):
            used = time.monotonic()
        elif min(x11.idle(), time.monotonic() - used) >= wait:
            await _dark(kiosk)
            used = time.monotonic()
