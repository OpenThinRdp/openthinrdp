"""The corner of the USB devices, above a session: bottom right of the main screen, just above the clock of Windows.

What is plugged in or out is said for a few seconds. While a stick is mounted here, a thin tab on the edge of the screen
opens under the pointer on the button that removes the sticks safely.
"""

import asyncio
import math
import time
from pathlib import Path
from typing import TYPE_CHECKING

import cairo
from gi.repository import Gdk, Gtk

from ... import client, events, files, hardware, uevents
from .icons import icon
from .style import WHITE, dp
from .widgets import button, column, fit, keep_above, label, row, styled

if TYPE_CHECKING:
    from ..state import Kiosk

MOUNTS = Path("/proc/mounts")
SAID = 6  # seconds a notice stays
EVERY = 0.15  # seconds between looks at the pointer: the session has it, no event says it moved
MOUNTS_EVERY = 1  # seconds
CLOCK = 48  # pixels at 100%: the taskbar of Windows


def devices() -> dict[str, str]:
    """The USB devices plugged in now, port -> name."""
    return {device.path.name: device.name or device.ident for device in hardware.usb()}


def mounted() -> bool:
    return any(
        line.startswith("/dev/sd") and line.split()[1].startswith("/media/") for line in files.lines(files.read(MOUNTS))
    )


def _shaped(child: Gtk.Widget, radius: int, *, left_only: bool = False) -> Gtk.Window:
    """A window above everything, cut to a rectangle with round corners (the left ones only: on the edge of the screen).
    The X server takes the cut only before the window is shown: laid out hidden, cut, then shown by the caller."""
    window = styled(Gtk.Window(type=Gtk.WindowType.POPUP), "cornerwin")
    window.add(child)
    child.show_all()
    window.realize()
    width, height = fit(window)
    area = Gdk.Rectangle()
    area.width, area.height = width, height
    window.size_allocate(area)
    mask = cairo.ImageSurface(cairo.FORMAT_A1, width, height)
    context, k = cairo.Context(mask), min(radius, height / 2, width)
    if left_only:
        context.move_to(width, 0)
        context.line_to(width, height)
    else:
        context.arc(width - k, k, k, -math.pi / 2, 0)
        context.arc(width - k, height - k, k, 0, math.pi / 2)
    context.arc(k, height - k, k, math.pi / 2, math.pi)
    context.arc(k, k, k, math.pi, 3 * math.pi / 2)
    context.close_path()
    context.fill()
    mask.flush()
    window.shape_combine_region(Gdk.cairo_region_create_from_surface(mask))
    return window


def _at(window: Gtk.Window, right: int, bottom: int) -> Gtk.Window:
    width, height = window.get_size()
    window.move(right - width, bottom - height)
    keep_above(window, round(EVERY * 1000))  # the session has the screen under it
    return window


def _notice(said: list[tuple[str, str]], right: int, bottom: int) -> Gtk.Window:
    """One card for all that happened: what, and under it which device."""
    lines = [
        label(text, style, left=True, chars=60)
        for head, detail in said
        for text, style in ((head, "cornerhead"), (detail, "cornerdetail"))
        if text
    ]
    drawing = icon("usb", WHITE, 18)
    drawing.set_margin_start(dp(12))
    text = column(*lines, gap=1, margin_top=dp(7), margin_bottom=dp(7), margin_end=dp(14))
    window = _at(_shaped(row(drawing, text, gap=10), dp(10)), right, bottom)
    window.show()
    return window


class UsbCorner:
    def __init__(self, kiosk: "Kiosk") -> None:
        self.kiosk = kiosk
        main = kiosk.display.monitors()[0]
        self.right = main.x + main.width
        self.bottom = main.y + main.height - round(CLOCK * kiosk.display.look.scale) - dp(6)
        self.tab: Gtk.Window | None = None
        self.opened: Gtk.Window | None = None
        self.note: Gtk.Window | None = None
        self.until = 0.0
        self.pressed = asyncio.Event()

    def say(self, *said: tuple[str, str]) -> None:
        if self.note:
            self.note.destroy()
        self.note = _notice(list(said), self.right - dp(16 if self.tab else 6), self.bottom)
        self.until = time.monotonic() + SAID

    def eject_tab(self, wanted: bool) -> None:
        if wanted and not self.tab:
            edge = Gtk.Box()
            edge.set_size_request(dp(8), dp(30))
            self.tab = _at(_shaped(edge, dp(6), left_only=True), self.right, self.bottom)
            remove = row(icon("eject", WHITE, 13), Gtk.Label(label=self.kiosk.say.show("EJECT")), gap=6)
            eject = button(remove, "ejecttab", self.pressed.set, focus=False)
            eject.set_size_request(-1, dp(30))
            self.opened = _at(_shaped(eject, dp(6), left_only=True), self.right, self.bottom)
            self.tab.show()
        elif not wanted and self.tab and self.opened:
            self.tab.destroy()
            self.opened.destroy()
            self.tab = self.opened = None

    def look(self) -> None:
        """The button under the pointer (not on enter and leave events: none comes when a window appears under it), the
        notice gone after its time."""
        if self.opened and self.tab:
            _, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
            width = (self.opened if self.opened.get_visible() else self.tab).get_size()[0]
            inside = self.right - width <= x < self.right and self.bottom - self.opened.get_size()[1] <= y < self.bottom
            self.opened.set_visible(inside)
        if self.note and time.monotonic() >= self.until:
            self.note.destroy()
            self.note = None

    async def eject(self) -> None:
        """Every write finished, unmounted, switched off; a stick still in use is said, not unmounted."""
        self.pressed.clear()
        say = self.kiosk.say
        self.say((say.show("EJECT_WAIT"), say.show("EJECT_WAIT_HINT")))  # it can take long: the stick stays in
        answer = await client.request("usb.eject")
        if answer.code:  # refused, too long or broken: what was written may not be on the stick
            self.say((say.show("EJECT_FAIL"), say.show("EJECT_FAIL_HINT")))
            events.event(f"USB sticks NOT removed from the corner: {', '.join(answer.lines)}")
            return
        busy = ", ".join(line.split(" ", 1)[1] for line in answer.lines if line.startswith("BUSY "))
        self.say((say.show("EJECT_BUSY"), say.show("EJECT_BUSY_HINT", busy)) if busy else (say.show("EJECT_OK"), ""))
        events.event(f"USB sticks removed from the corner: {', '.join(answer.lines)}")

    def changed(self, before: dict[str, str], now: dict[str, str]) -> None:
        plugged = ", ".join(name for port, name in now.items() if port not in before)
        pulled = ", ".join(name for port, name in before.items() if port not in now)
        if plugged or pulled:
            said = [
                (self.kiosk.say.show(key), names) for key, names in (("USB_IN", plugged), ("USB_OUT", pulled)) if names
            ]
            self.say(*said)
            events.event(
                "USB in the session:" + (f" in {plugged}" if plugged else "") + (f" out {pulled}" if pulled else "")
            )

    def close(self) -> None:
        self.eject_tab(False)
        if self.note:
            self.note.destroy()


async def _plugging(corner: UsbCorner, changes: uevents.Changes) -> None:
    """The devices said as the kernel announces them."""
    before = devices()
    while True:
        await changes.next()
        now = devices()
        corner.changed(before, now)
        before = now


async def _attend(corner: UsbCorner) -> None:
    """The tab there while a stick is mounted, its button answered."""
    look_at_mounts = 0.0
    while True:
        if time.monotonic() >= look_at_mounts:
            corner.eject_tab(mounted())
            look_at_mounts = time.monotonic() + MOUNTS_EVERY
        if corner.pressed.is_set():
            await corner.eject()
            look_at_mounts = 0.0  # the tab goes, or stays, at once
        corner.look()
        await asyncio.sleep(EVERY)


async def over_session(kiosk: "Kiosk") -> None:
    """Until cancelled."""
    corner = UsbCorner(kiosk)
    with uevents.Changes("usb") as changes:
        plugging = asyncio.create_task(_plugging(corner, changes))
        try:
            await _attend(corner)
        finally:
            plugging.cancel()
            corner.close()
