"""What the screens are built of."""
from collections.abc import Callable
from typing import Any

from gi.repository import GLib, Gtk

from .style import dp


def styled(widget: Gtk.Widget, *classes: str) -> Any:
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def label(text: str, style: str, *, chars: int = 52, left: bool = False) -> Gtk.Label:
    """Text on as many lines as it needs, CHARS wide at most."""
    made = Gtk.Label(label=text, xalign=0 if left else 0.5, wrap=True, max_width_chars=chars,
                     justify=Gtk.Justification.LEFT if left else Gtk.Justification.CENTER)
    return styled(made, style)


def button(text: str, style: str, pressed: Callable[[], object], *, focus: bool = True) -> Gtk.Button:
    made = Gtk.Button(label=text, can_focus=focus)
    made.connect("clicked", lambda _: pressed())
    return styled(made, style)


def column(*widgets: Gtk.Widget, gap: int = 0, **properties: object) -> Gtk.Box:
    return _box(Gtk.Orientation.VERTICAL, widgets, gap, properties)


def row(*widgets: Gtk.Widget, gap: int = 0, **properties: object) -> Gtk.Box:
    return _box(Gtk.Orientation.HORIZONTAL, widgets, gap, properties)


def _box(orientation: Gtk.Orientation, widgets: tuple[Gtk.Widget, ...], gap: int, properties: dict[str, object]) -> Gtk.Box:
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
