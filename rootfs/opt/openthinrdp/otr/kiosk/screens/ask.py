"""run kiosk.screens.ask: the two screens that programs of root show over whatever is there, the session too (run as the
kiosk user).

ask --heading H --text T --button TEXT:CODE ... --primary CODE [--timeout S]     exit: the CODE pressed, 70 = no answer
toast --text T --t-hide TEXT --while-file FILE      a notice and a blue frame around the screens while FILE is there
"""

import argparse
import asyncio
import sys
from pathlib import Path

import cairo
import gi
from gi.repository import Gtk

from ...conf import Layers
from . import style
from .display import Display
from .icons import icon
from .message import countdown, popup
from .style import ACCENT, Look, dp
from .widgets import button, column, label, row

NO_ANSWER = 70
FRAME = 6  # pixels at 100%
EVERY = 0.7  # seconds: above a window shown later (the session starting full screen, a dialog)


async def ask(heading: str, text: str, buttons: list[str], primary: int, seconds: float) -> int:
    pressed: asyncio.Future[int] = asyncio.get_running_loop().create_future()
    made = []
    for given in buttons:
        words, _, code = given.rpartition(":")
        kind = "primary" if int(code) == primary else "secondary"
        made.append(button(words, kind, lambda code=int(code): pressed.done() or pressed.set_result(code), focus=False))
    head = row(icon("warn", size=28), label(heading, "heading", chars=44, left=True), gap=12)
    parts = [
        head,
        label(text.replace("\\n", "\n"), "text", left=True),
        *([countdown(seconds)] if seconds else []),
        row(*made, gap=10, halign=Gtk.Align.END),
    ]
    window = popup(column(*parts, gap=10), centred=True)
    try:
        async with asyncio.timeout(seconds or None):
            return await pressed
    except TimeoutError:
        return NO_ANSWER
    finally:
        window.destroy()


def _frame() -> list[Gtk.Window]:
    """Thin, in the colour of the project (not a warning), around every screen; the clicks go through it."""
    size, windows = dp(FRAME), []
    css = Gtk.CssProvider()
    css.load_from_data(
        ("window { background-color: rgb(%d, %d, %d); }" % tuple(round(c * 255) for c in ACCENT)).encode()
    )
    for m in Display.monitors():
        for x, y, width, height in (
            (m.x, m.y, m.width, size),
            (m.x, m.y + m.height - size, m.width, size),
            (m.x, m.y, size, m.height),
            (m.x + m.width - size, m.y, size, m.height),
        ):
            window = Gtk.Window(type=Gtk.WindowType.POPUP)
            window.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            window.set_size_request(width, height)
            window.move(x, y)
            window.show()
            window.input_shape_combine_region(cairo.Region())
            windows.append(window)
    return windows


async def toast(text: str, hide: str, while_file: Path) -> int:
    """The notice can be hidden (it may cover what the person needs), the frame stays."""
    words = label(text, "text", chars=34, left=True)
    hidden = button(hide, "secondary", lambda: notice.hide(), focus=False)
    hidden.set_valign(Gtk.Align.CENTER)
    notice = popup(row(icon("warn", size=28), words, *([hidden] if hide else []), gap=14))
    windows = [*_frame(), notice]
    while while_file.exists():
        for window in windows:
            if window.get_visible() and window.get_window():
                window.get_window().raise_()
        await asyncio.sleep(EVERY)
    for window in windows:
        window.destroy()
    return 0


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ask")
    commands = parser.add_subparsers(dest="command", required=True)
    asked = commands.add_parser("ask")
    asked.add_argument("--heading", default="")
    asked.add_argument("--text", required=True)
    asked.add_argument("--button", action="append", required=True)
    asked.add_argument("--primary", type=int, default=0)
    asked.add_argument("--timeout", type=float, default=0)
    shown = commands.add_parser("toast")
    shown.add_argument("--text", required=True)
    shown.add_argument("--t-hide", default="")
    shown.add_argument("--while-file", type=Path, required=True)
    given = parser.parse_args(arguments)
    style.use(Look.of(Layers(), max(m.width for m in Display.monitors())), None)
    work = (
        ask(given.heading, given.text, given.button, given.primary, given.timeout)
        if given.command == "ask"
        else toast(given.text, given.t_hide, given.while_file)
    )
    sys.exit(gi.events.GLibEventLoopPolicy().get_event_loop().run_until_complete(work))


if __name__ == "__main__":
    main()
