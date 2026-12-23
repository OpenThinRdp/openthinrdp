"""The icons, drawn here: the image has no icon theme and no reader of SVG.

A drawing is written on a square of side 1: o = circle, O = disc (x y radius), a = arc (x y radius, from and to in
degrees), l = line through points, L = the same closed and filled."""

import math
import re

import cairo
from gi.repository import Gdk, Gtk

from .style import ACCENT, COLOURS, RGB, WHITE, dp
from .widgets import every

RED: RGB = (0.94, 0.27, 0.27)
GREY: RGB = (0.29, 0.33, 0.39)
ALERT = "o .5 .5 .42  l .5 .26 .5 .58  O .5 .72 .06"
TEETH = (
    "l .5 .03 .5 .23  l .5 .77 .5 .97  l .03 .5 .23 .5  l .77 .5 .97 .5  "
    "l .17 .17 .31 .31  l .83 .83 .69 .69  l .17 .83 .31 .69  l .83 .17 .69 .31"
)
EYE = "a .5 .83 .55 217 323  a .5 .17 .55 37 143  O .5 .5 .15"
SHAPES = {
    "info": "o .5 .5 .42  O .5 .3 .06  l .5 .44 .5 .74",
    "warn": ALERT,
    "error": ALERT,
    "ok": "o .5 .5 .42  l .3 .52 .45 .66 .71 .37",
    "power": "a .5 .54 .36 -47 227  l .5 .09 .5 .54",
    "globe": "o .5 .5 .42  l .08 .5 .92 .5  l .14 .29 .86 .29  l .14 .71 .86 .71  a .13 .5 .56 -49 49  a .87 .5 .56 "
    "131 229",
    "gear": f"o .5 .5 .3  o .5 .5 .11  {TEETH}",
    "screens": "l .36 .16 .92 .16 .92 .56 .36 .56 .36 .16  l .08 .34 .64 .34 .64 .74 .08 .74 .08 .34  l .36 .74 .36 "
    ".86  l .22 .86 .5 .86",
    "eject": "L .5 .18 .82 .58 .18 .58  L .18 .68 .82 .68 .82 .8 .18 .8",
    "usb": "l .5 .9 .5 .14  l .38 .26 .5 .1 .62 .26  l .5 .62 .26 .48 .26 .36  O .26 .32 .07  l .5 .52 .74 .4 .74 .3"
    "  L .67 .2 .81 .2 .81 .32 .67 .32  O .5 .88 .09",
    "wired": "l .28 .22 .72 .22 .72 .56 .28 .56 .28 .22  l .4 .22 .4 .08  l .6 .22 .6 .08  l .5 .56 .5 .92",
}
TURNING = {"busy", "update"}
Part = tuple[str, RGB, float]  # a drawing, its colour, how much of it is seen (0-1)


def _path(context: cairo.Context, size: float, kind: str, at: list[float]) -> None:
    """One shape: an arc (o, O, a) or a line (l, L); the capitals are filled."""
    context.new_path()
    if kind in "oOa":
        first, last = at[3:] or (0, 360)
        context.arc(at[0] * size, at[1] * size, at[2] * size, math.radians(first), math.radians(last))
    else:
        for x, y in zip(at[::2], at[1::2]):
            context.line_to(x * size, y * size)
    if kind in "OL":
        context.fill()
    else:
        context.stroke()


def draw(context: cairo.Context, size: float, parts: list[Part]) -> None:
    context.set_line_width(max(1.5, size / 11))
    context.set_line_cap(cairo.LineCap.ROUND)
    context.set_line_join(cairo.LineJoin.ROUND)
    for shapes, colour, seen in parts:
        context.set_source_rgba(*colour, seen)
        for kind, numbers in re.findall(r"([oOalL])([^a-zA-Z]+)", shapes):
            _path(context, size, kind, [float(n) for n in numbers.split()])


class Icon(Gtk.DrawingArea):
    def __init__(self, size: int, *parts: Part) -> None:
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.parts = list(parts)
        self.set_size_request(dp(size), dp(size))
        self.connect("draw", lambda _, context: draw(context, dp(size), self.parts))

    def change(self, *parts: Part) -> None:
        self.parts = list(parts)
        self.queue_draw()


def icon(name: str, colour: RGB | None = None, size: int = 22) -> Icon:
    colour = colour or COLOURS.get(name, ACCENT)
    if name not in TURNING:
        return Icon(size, (SHAPES[name], colour, 1))
    made, angle = Icon(size), 0

    def turn() -> None:
        nonlocal angle
        angle = (angle + 14) % 360
        made.change(("o .5 .5 .4", colour, 0.18), (f"a .5 .5 .4 {angle} {angle + 92}", colour, 1))

    every(50, made, turn)
    return made


def network(kind: str, bars: int, colour: RGB) -> list[Part]:
    """KIND: wired, wifi (BARS 1-4), or none: a Wi-Fi crossed out."""
    if kind == "wired":
        return [(SHAPES["wired"], colour, 1)]
    waves = [(f"a .5 .86 {0.22 * n} -140 -40", colour, 1 if kind == "wifi" and bars > n else 0.3) for n in (1, 2, 3)]
    dot = ("O .5 .86 .07", colour, 1 if kind == "wifi" else 0.3)
    crossed = [("l .15 .15 .85 .85", WHITE if colour == WHITE else RED, 1)] if kind == "none" else []
    return [*waves, dot, *crossed]


def secret(entry: Gtk.Entry) -> Gtk.Entry:
    """A field that hides what is typed, with the eye that shows it."""

    def eye() -> None:
        size = dp(18)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        draw(cairo.Context(surface), size, [(EYE + ("  l .14 .86 .86 .14" if entry.get_visibility() else ""), GREY, 1)])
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
