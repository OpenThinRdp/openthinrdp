# The full screen of the sign-in and of the pages: background, the picture of the site, a card.
import types
from gi.repository import Gtk
from .widgets import picture
from .sizes import dp, geo, SW, SH
from .theme import rgb

def build(A, width, height=None):
    """The window, not yet shown: win, ov (overlay), card (empty, width wide), splash (picture or None). With a height
    the card takes the screen: no picture of the site above it."""
    win = Gtk.Window(title=A.title or 'OpenThinRDP')
    win.set_decorated(False); win.move(geo.x, geo.y); win.set_default_size(geo.width, geo.height); win.fullscreen()
    top, bottom = rgb(A.top, '#1b2733'), rgb(A.bottom, '#000000')
    ov = Gtk.Overlay(); win.add(ov)
    bg = Gtk.DrawingArea()
    def draw_bg(w, cr):
        import cairo
        h = w.get_allocated_height(); g = cairo.LinearGradient(0, 0, 0, h)
        g.add_color_stop_rgb(0, top.red, top.green, top.blue); g.add_color_stop_rgb(1, bottom.red, bottom.green, bottom.blue)
        cr.set_source(g); cr.paint()
    bg.connect('draw', draw_bg); ov.add(bg)

    mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(26), halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    splash = picture(A.splash, SW * 0.42, SH * 0.26) if A.splash and not height else None
    if splash: mid.pack_start(splash, False, False, 0)
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(12)); card.get_style_context().add_class('card')
    card.set_size_request(dp(min(width, SW - 40)), dp(min(height, SH - 40) if height else -1))
    mid.pack_start(card, False, False, 0)
    ov.add_overlay(mid)
    win.connect('delete-event', lambda *_: True)        # only the buttons close it
    return types.SimpleNamespace(win=win, ov=ov, card=card, splash=splash)
