"""The field of a password or a PIN: it hides what is typed, with the eye that shows it."""

import cairo
from gi.repository import Gdk, Gtk

from ...colours import RGB
from .icons import draw
from .style import dp

GREY: RGB = (0.29, 0.33, 0.39)
EYE = "a .5 .83 .55 217 323  a .5 .17 .55 37 143  O .5 .5 .15"
CROSSED = "  l .14 .86 .86 .14"


def secret(entry: Gtk.Entry) -> Gtk.Entry:
    """ENTRY made one."""

    def eye() -> None:
        size = dp(18)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        draw(cairo.Context(surface), size, [(EYE + (CROSSED if entry.get_visibility() else ""), GREY, 1)])
        entry.set_icon_from_pixbuf(
            Gtk.EntryIconPosition.SECONDARY, Gdk.pixbuf_get_from_surface(surface, 0, 0, size, size)
        )

    def pressed(*_: object) -> None:
        entry.set_visibility(not entry.get_visibility())
        eye()

    entry.set_visibility(False)
    entry.connect("icon-press", pressed)
    eye()
    return entry
