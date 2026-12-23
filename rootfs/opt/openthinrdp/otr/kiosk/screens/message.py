"""Messages and questions: what Person promises to the session (session/person.py)."""

import asyncio
import contextlib
import time
from collections.abc import Iterator, Sequence
from pathlib import Path

from gi.repository import GLib, Gtk

from ...session.person import Button
from . import style
from .display import Display, Page
from .icons import icon
from .style import dp
from .widgets import actions, button, column, every, fit, label, row, styled

CREEP = 25  # the bar moves on by itself this much past the last thing said: it never looks stuck


class Working:
    """A screen for work that goes on (Busy)."""

    def __init__(self, text: Gtk.Label, bar: Gtk.ProgressBar) -> None:
        self.cancelled = asyncio.Event()
        self.text, self.bar = text, bar
        self.said = self.shown = 0.0
        every(100, bar, self._creep)

    def say(self, text: str, part: int | None = None) -> None:
        self.text.set_text(text)
        if part is not None:
            self.said, self.shown = part, max(self.shown, part)

    def _creep(self) -> None:
        self.shown += max(0.0, (min(self.said + CREEP, 95) - self.shown) * 0.012)
        self.bar.set_fraction(self.shown / 100)


def countdown(seconds: float) -> Gtk.ProgressBar:
    bar, end = Gtk.ProgressBar(), time.monotonic() + seconds
    every(100, bar, lambda: bar.set_fraction(max(0.0, end - time.monotonic()) / seconds))
    return bar


def popup(content: Gtk.Widget, *, centred: bool = False) -> Gtk.Window:
    """A card above everything, a session too: at the top of the main monitor, in its corner or in the middle."""
    window = Gtk.Window(type=Gtk.WindowType.POPUP)
    window.add(styled(content, "toast"))
    content.show_all()
    main, (width, _) = Display.monitors()[0], fit(window)
    window.show_all()
    window.move(
        main.x + (main.width - width) // 2 if centred else main.x + main.width - width - dp(24), main.y + dp(24)
    )
    every(700, window, lambda: window.get_window().raise_())  # a session that starts full screen comes above it
    return window


class Screens:
    """The Person of the session."""

    def __init__(self, display: Display) -> None:
        self.display = display

    def _page(self, name: str, heading: str, text: Gtk.Widget, width: int = 460) -> Page:
        page = Page(self.display, width)
        page.card.add(icon(name, size=46))
        if heading:
            page.card.add(label(heading, "heading", chars=60))
        page.card.add(text)
        return page

    @contextlib.contextmanager
    def busy(self, heading: str, text: str, cancel: str = "") -> Iterator[Working]:
        said = label(text, "text")
        with self._page("busy", heading, said) as page:
            working = Working(said, Gtk.ProgressBar())
            page.card.add(working.bar)
            if cancel:  # by mouse or touch only: an Enter pressed twice after the password would press it
                page.card.add(
                    row(button(cancel, "secondary", working.cancelled.set, focus=False), halign=Gtk.Align.CENTER)
                )
            page.body.show_all()
            yield working

    async def ask(
        self,
        name: str,
        heading: str,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        seconds: float = 0,
        small: str = "",
        picture: Path | None = None,
        beside: str = "",
    ) -> str:
        drawn = style.pixels(picture, 164, 164) if picture else None
        said: Gtk.Widget = label(text, "text", chars=58 if drawn else 52, left=drawn is not None)
        if drawn:
            said = row(said, column(Gtk.Image.new_from_pixbuf(drawn), label(beside, "small", chars=22), gap=6), gap=22)
        with self._page(name, heading, said, 700 if drawn else 460) as page:
            if seconds:
                page.card.add(countdown(seconds))
            if small:
                page.card.add(label(small, "small"))
            if buttons:
                page.card.add(actions(page, buttons, halign=Gtk.Align.CENTER, margin_top=dp(8)))
            page.body.show_all()
            return await page.wait(seconds, "")

    def toast(self, text: str, seconds: float) -> None:
        window = popup(row(icon("info", size=28), label(text, "text", chars=34, left=True), gap=14))
        GLib.timeout_add(int(seconds * 1000), lambda: window.destroy() or False)
