"""Messages and questions: what Person promises to the session (session/person.py)."""

import asyncio
import contextlib
import time
from collections.abc import Iterator, Sequence
from typing import cast

from gi.repository import GLib, Gtk

from ...session.person import Button, Message
from . import style
from .display import Display, Page
from .icons import icon
from .style import dp
from .widgets import actions, button, column, every, fit, keep_above, label, printable, row, styled

CREEP = 25  # the bar moves on by itself this much past the last thing said: it never looks stuck


class Working:
    """A screen for work that goes on (Busy)."""

    def __init__(self, text: Gtk.Label, bar: Gtk.ProgressBar) -> None:
        self.cancelled = asyncio.Event()
        self.text, self.bar = text, bar
        self.said = self.shown = 0.0
        every(100, bar, self._creep)

    def say(self, text: str, part: int | None = None) -> None:
        self.text.set_text(printable(text))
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
    keep_above(window)
    return window


def words(text: str) -> Gtk.Label:
    """What a card in the corner says."""
    return label(text, "text", chars=34, left=True)


def corner_card(name: str, *parts: Gtk.Widget) -> Gtk.Window:
    """A popup with its icon, then PARTS side by side."""
    return popup(row(icon(name, size=28), *parts, gap=14))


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
            below = [working.bar]
            if cancel:  # by mouse or touch only: an Enter pressed twice after the password would press it
                pressed = button(cancel, "secondary", working.cancelled.set, focus=False)
                below.append(row(pressed, halign=Gtk.Align.CENTER))
            page.show(*below)
            yield working

    async def ask(self, message: Message, buttons: Sequence[Button] = (), seconds: float = 0) -> str:
        drawn = style.pixels(message.picture, 164, 164) if message.picture else None
        said: Gtk.Widget = label(message.text, "text", chars=58 if drawn else 52, left=drawn is not None)
        if drawn:
            words = label(message.beside, "small", chars=22)
            said = row(said, column(Gtk.Image.new_from_pixbuf(drawn), words, gap=6), gap=22)
        with self._page(message.icon, message.heading, said, 700 if drawn else 460) as page:
            below = []
            if seconds:
                below.append(countdown(seconds))
            if message.small:
                below.append(label(message.small, "small"))
            if buttons:
                below.append(actions(page, buttons, halign=Gtk.Align.CENTER, margin_top=dp(8)))
            page.show(*below, escape=message.left)
            # one button says something and asks nothing: left alone it goes, as a page goes back
            page.left = "" if len(buttons) == 1 else message.left
            return cast("str", await page.wait(seconds, ""))

    def toast(self, text: str, seconds: float) -> None:
        window = corner_card("info", words(text))
        GLib.timeout_add(int(seconds * 1000), lambda: window.destroy() or False)
