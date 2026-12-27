"""The widgets of a window, for the tests of the screens."""

from gi.repository import Gtk


def widgets(top: Gtk.Widget) -> list[Gtk.Widget]:
    found: list[Gtk.Widget] = [top]
    if isinstance(top, Gtk.Container):
        top.forall(lambda child: found.extend(widgets(child)))
    return found
