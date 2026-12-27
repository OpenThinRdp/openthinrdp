"""What the screens are built of."""

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from gi.repository import GLib, Gtk

from ...session.person import Button
from .style import dp

if TYPE_CHECKING:
    from .display import Page

RAISE_EVERY = 700  # ms: above a window shown later (the session starting full screen, a dialog)


def styled(widget: Gtk.Widget, *classes: str) -> Any:
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def printable(text: str) -> str:
    """Bytes of a file that are not UTF-8 (files.read keeps them as they are) stop GTK and the address of a page."""
    return text.encode(errors="replace").decode()


def label(text: str, style: str, *, chars: int = 52, left: bool = False) -> Gtk.Label:
    """Text on as many lines as it needs, CHARS wide at most."""
    made = Gtk.Label(
        label=printable(text),
        xalign=0 if left else 0.5,
        wrap=True,
        max_width_chars=chars,
        justify=Gtk.Justification.LEFT if left else Gtk.Justification.CENTER,
    )
    return styled(made, style)


def button(content: str | Gtk.Widget, style: str, pressed: Callable[[], object], *, focus: bool = True) -> Gtk.Button:
    """CONTENT: its text, or what is drawn in it."""
    made = Gtk.Button(can_focus=focus)
    if isinstance(content, str):
        made.set_label(printable(content))
    else:
        made.add(content)
    made.connect("clicked", lambda _: pressed())
    return styled(made, style)


def action(what: Button, pressed: Callable[[str], object], *, focus: bool = True) -> Gtk.Button:
    """The button of WHAT, which says its name to PRESSED."""
    return button(what.text, "primary" if what.main else "secondary", lambda: pressed(what.name), focus=focus)


def actions(page: "Page", buttons: Sequence[Button], **properties: object) -> Gtk.Box:
    """A row of buttons, each answering its name to the page; the main one has the focus."""
    made = []
    for b in buttons:
        widget = action(b, page.answer)
        if b.main:
            widget.connect("map", lambda w: w.grab_focus())
        made.append(widget)
    return row(*made, gap=10, **properties)


def scrolled(child: Gtk.Widget, **properties: object) -> Gtk.ScrolledWindow:
    made = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, **properties)
    made.add(child)
    return made


def restyle(made: Gtk.Label, text: str, style: str) -> None:
    """The line under a page, its words in one of four styles: text, result-busy, result-ok, result-err."""
    context = made.get_style_context()
    for name in ("text", "result-ok", "result-err", "result-busy"):
        context.remove_class(name)
    context.add_class(style)
    made.set_text(text)


def fit(window: Gtk.Window) -> tuple[int, int]:
    """The size of a window of its own, now set: GTK alone gives wrapped text the height of its narrowest width."""
    width = window.get_preferred_width()[1]
    height = window.get_preferred_height_for_width(width)[1]
    window.set_size_request(width, height)
    window.resize(width, height)
    return width, height


def column(*widgets: Gtk.Widget, gap: int = 0, **properties: object) -> Gtk.Box:
    return _box(Gtk.Orientation.VERTICAL, widgets, gap, properties)


def row(*widgets: Gtk.Widget, gap: int = 0, **properties: object) -> Gtk.Box:
    return _box(Gtk.Orientation.HORIZONTAL, widgets, gap, properties)


def titled(grid: Gtk.Grid, at: int, title: Gtk.Widget | None, widget: Gtk.Widget) -> None:
    """A line of a form: the title on the left, what is set on the right."""
    if title:
        grid.attach(title, 0, at, 1, 1)
    grid.attach(widget, 1, at, 1, 1)


def _box(
    orientation: Gtk.Orientation, widgets: tuple[Gtk.Widget, ...], gap: int, properties: dict[str, object]
) -> Gtk.Box:
    box = Gtk.Box(orientation=orientation, spacing=dp(gap), **properties)
    for widget in widgets:
        box.add(widget)
    return box


def every(milliseconds: int, widget: Gtk.Widget, work: Callable[[], object]) -> None:
    """WORK now and at every interval, until WIDGET is gone."""

    def again() -> bool:
        work()
        return True

    again()
    timer = GLib.timeout_add(milliseconds, again)
    widget.connect("destroy", lambda _: GLib.source_remove(timer))


def keep_above(window: Gtk.Window, milliseconds: int = RAISE_EVERY) -> None:
    """While it is shown, above whatever is shown after it."""

    def above() -> None:
        if window.get_visible() and window.get_window():
            window.get_window().raise_()

    every(milliseconds, window, above)
