"""The windows of the kiosk: one on each monitor, always there under the session; the page of now on the main one."""

import asyncio
import contextlib
import math
from collections.abc import Iterator
from typing import Any

import cairo
from gi.repository import Gdk, Gtk

from ... import device, tasks, x11
from . import style
from .style import Look, dp
from .widgets import column, styled

PICTURE = (0.42, 0.26)  # of the monitor: the picture of the organization above a card
IDLE_MOST = 300  # seconds without keyboard and mouse: a page with a way back takes it
IDLE_LOOK = 1  # seconds


class Page:
    """A card in the middle of the main monitor. The answers wait in line: a page may be asked again."""

    def __init__(self, display: "Display", width: int, height: int = 0) -> None:
        """WIDTH and HEIGHT at 100%; with a height the card is all there is, without it the picture stays above it."""
        self.display, self.answers = display, asyncio.Queue[Any]()
        self.left: Any = None  # the answer of a page left alone; None = it waits for ever
        self.body = Gtk.Overlay()  # what is around the card: corners.py
        across, down = display.size
        self.card = styled(column(gap=12), "card")
        self.card.set_size_request(dp(min(width, across - 40)), dp(min(height, down - 40)) if height else -1)
        middle = column(gap=26, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        picture = None if height else style.pixels(display.look.splash, across * PICTURE[0], down * PICTURE[1])
        if picture:
            middle.add(Gtk.Image.new_from_pixbuf(picture))
        middle.add(self.card)
        self.body.add_overlay(middle)
        self.has_picture = picture is not None

    def answer(self, value: Any) -> None:
        self.answers.put_nowait(value)

    def show(self, *widgets: Gtk.Widget, escape: Any = None) -> None:
        """WIDGETS added to the card, and all of the page made visible. The Esc key answers ESCAPE, and so does a page
        that nobody touches."""
        self.left = escape
        for widget in widgets:
            self.card.add(widget)
        if escape is not None:
            # not while the card is at work (insensitive): it would close once the work is done
            self.body.connect(
                "key-press-event",
                lambda _, key: key.keyval == Gdk.KEY_Escape and self.card.get_sensitive() and self.answer(escape),
            )
        self.body.show_all()

    async def wait(self, seconds: float = 0, over: Any = None) -> Any:
        """The next answer; OVER when the seconds are over (0 = no limit), what Esc says when the page is left alone."""
        waits = [self.answers.get(), *([self._left_alone()] if self.left is not None else [])]
        try:
            async with asyncio.timeout(seconds or None):
                return await tasks.first(*waits)
        except TimeoutError:
            return over

    async def _left_alone(self) -> Any:
        """Never while something goes on: a page at work (insensitive), one held open, a software update."""
        loop, held = asyncio.get_running_loop(), -math.inf
        while True:
            await asyncio.sleep(IDLE_LOOK)
            if self.display.held or not self.card.get_sensitive() or device.updating() is not None:
                held = loop.time()
            elif min(x11.idle(), loop.time() - held) >= IDLE_MOST:
                return self.left

    def __enter__(self) -> "Page":
        self.display.pages.append(self)
        self.display.turn()
        return self

    def __exit__(self, *_: object) -> None:
        self.display.pages.remove(self)
        self.display.turn()
        self.body.destroy()


class Display:
    def __init__(self, look: Look) -> None:
        self.look = look
        self.pages: list[Page] = []
        self.held = 0  # how many things go on that no page may be closed under
        self.windows: list[Gtk.Window] = []
        self.changed = asyncio.Event()  # other monitors: the page of now was drawn for those of before
        self.style: Gtk.CssProvider | None = None
        screen = Gdk.Screen.get_default()
        for signal in ("monitors-changed", "size-changed"):
            screen.connect(signal, lambda _: self.use(self.look))
        self.use(look)

    @contextlib.contextmanager
    def held_open(self) -> Iterator[None]:
        """No page closes by itself meanwhile."""
        self.held += 1
        try:
            yield
        finally:
            self.held -= 1

    @staticmethod
    def monitors() -> list[Gdk.Rectangle]:
        """The main one first."""
        display = Gdk.Display.get_default()
        monitors = [display.get_monitor(n) for n in range(display.get_n_monitors())]
        return [m.get_geometry() for m in sorted(monitors, key=lambda m: not m.is_primary())]

    @property
    def size(self) -> tuple[int, int]:
        """Of the main monitor, in the units of dp()."""
        main = self.monitors()[0]
        return int(main.width / self.look.scale), int(main.height / self.look.scale)

    def use(self, look: Look) -> None:
        self.look = look
        self.style = style.use(look, self.style)
        before, self.windows = self.windows, [self._window(monitor) for monitor in self.monitors()]
        self.turn()
        for window in before:
            window.destroy()
        self.windows[0].present()  # the keys to the main monitor, not to the window shown last
        self.changed.set()

    def _window(self, monitor: Gdk.Rectangle) -> Gtk.Window:
        window = Gtk.Window(title="OpenThinRDP", decorated=False)
        window.move(monitor.x, monitor.y)
        window.set_default_size(monitor.width, monitor.height)
        if self.look.light:
            styled(window, "light")
        window.connect("delete-event", lambda *_: True)
        window.connect("draw", self._background)
        window.set_app_paintable(True)
        window.set_keep_below(True)  # always under the session and the programs
        window.show()
        window.fullscreen()
        return window

    def _background(self, window: Gtk.Window, context: cairo.Context) -> bool:
        """The colours of the organization; its picture too where there is no page."""
        width, height = window.get_size()
        colours = cairo.LinearGradient(0, 0, 0, height)
        colours.add_color_stop_rgb(0, *self.look.top)
        colours.add_color_stop_rgb(1, *self.look.bottom)
        context.set_source(colours)
        context.paint()
        limit = 0.4 if self.look.splash.parent == style.OWN else 1  # as the boot screen shows it
        if window.get_child() is None and (
            picture := style.pixels(self.look.splash, width * limit / self.look.scale, height / self.look.scale)
        ):
            Gdk.cairo_set_source_pixbuf(
                context, picture, (width - picture.get_width()) / 2, (height - picture.get_height()) / 2
            )
            context.paint()
        return False

    def turn(self) -> None:
        """The last page opened is the one shown; the others keep what was typed in them."""
        main = self.windows[0]
        if shown := main.get_child():
            main.remove(shown)
        if self.pages:
            body = self.pages[-1].body
            if parent := body.get_parent():  # the window of before (other monitors)
                parent.remove(body)
            main.add(body)
            body.show_all()
        main.queue_draw()
