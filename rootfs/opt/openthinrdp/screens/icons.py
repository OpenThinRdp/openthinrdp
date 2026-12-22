# Icons drawn here: the image has no icon theme. White on the background, coloured in a card.
import math
from gi.repository import Gtk, Gdk, GLib
from .sizes import dp

def _ring(cr, s, c):
    cr.arc(c, c, s * 0.42, 0, 2 * math.pi); cr.stroke()

def _info(cr, s, c):
    _ring(cr, s, c)
    cr.arc(c, s * 0.30, s * 0.06, 0, 2 * math.pi); cr.fill()
    cr.move_to(c, s * 0.44); cr.line_to(c, s * 0.74); cr.stroke()

def _exclamation(cr, s, c):
    _ring(cr, s, c)
    cr.move_to(c, s * 0.26); cr.line_to(c, s * 0.58); cr.stroke()
    cr.arc(c, s * 0.72, s * 0.06, 0, 2 * math.pi); cr.fill()

def _power(cr, s, c):
    cr.arc(c, c + s * 0.04, s * 0.36, -math.pi / 2 + 0.75, 3 * math.pi / 2 - 0.75); cr.stroke()
    cr.move_to(c, s * 0.09); cr.line_to(c, c + s * 0.04); cr.stroke()

def _ok(cr, s, c):
    _ring(cr, s, c)
    cr.move_to(s * 0.30, s * 0.52); cr.line_to(s * 0.45, s * 0.66); cr.line_to(s * 0.71, s * 0.37); cr.stroke()

def _globe(cr, s, c):
    R = s * 0.42
    cr.arc(c, c, R, 0, 2 * math.pi); cr.stroke()
    cr.save(); cr.translate(c, c); cr.scale(0.45, 1); cr.arc(0, 0, R, 0, 2 * math.pi); cr.restore(); cr.stroke()
    cr.move_to(c - R, c); cr.line_to(c + R, c); cr.stroke()
    for y in (-0.5, 0.5):
        w = R * math.sqrt(1 - y * y); cr.move_to(c - w, c + y * R); cr.line_to(c + w, c + y * R); cr.stroke()

def _screens(cr, s, c):
    # two monitors side by side, the left one in front
    cr.set_line_width(max(1.6, s / 14))
    cr.rectangle(s * 0.36, s * 0.16, s * 0.56, s * 0.40); cr.stroke()
    cr.rectangle(s * 0.08, s * 0.34, s * 0.56, s * 0.40); cr.stroke()
    cr.move_to(s * 0.36, s * 0.74); cr.line_to(s * 0.36, s * 0.86); cr.stroke()
    cr.move_to(s * 0.22, s * 0.86); cr.line_to(s * 0.50, s * 0.86); cr.stroke()

def _eject(cr, s, c):
    cr.move_to(c, s * 0.18); cr.line_to(s * 0.82, s * 0.58); cr.line_to(s * 0.18, s * 0.58); cr.close_path(); cr.fill()
    cr.rectangle(s * 0.18, s * 0.68, s * 0.64, s * 0.12); cr.fill()

def _usb(cr, s, c):
    # the USB trident: the stem with its arrow, a round branch on the left, a square one on the right
    cr.set_line_width(max(1.4, s / 11)); cr.set_line_join(1)
    cr.move_to(c, s * 0.90); cr.line_to(c, s * 0.14); cr.stroke()
    cr.move_to(c - s * 0.12, s * 0.26); cr.line_to(c, s * 0.10); cr.line_to(c + s * 0.12, s * 0.26); cr.stroke()
    cr.move_to(c, s * 0.62); cr.line_to(s * 0.26, s * 0.48); cr.line_to(s * 0.26, s * 0.36); cr.stroke()
    cr.arc(s * 0.26, s * 0.32, s * 0.07, 0, 2 * math.pi); cr.fill()
    cr.move_to(c, s * 0.52); cr.line_to(s * 0.74, s * 0.40); cr.line_to(s * 0.74, s * 0.30); cr.stroke()
    cr.rectangle(s * 0.67, s * 0.20, s * 0.14, s * 0.12); cr.fill()
    cr.arc(c, s * 0.88, s * 0.09, 0, 2 * math.pi); cr.fill()

def _gear(cr, s, c):
    for i in range(8):
        cr.save(); cr.translate(c, c); cr.rotate(i * math.pi / 4); cr.rectangle(-2, -s * 0.47, 4, s * 0.2)
        cr.fill(); cr.restore()
    cr.arc(c, c, s * 0.30, 0, 2 * math.pi); cr.stroke()
    cr.arc(c, c, s * 0.11, 0, 2 * math.pi); cr.stroke()

# the shapes that stand still, by their name; the two that turn are drawn by _spinner
SHAPES = {'power': _power, 'info': _info, 'error': _exclamation, 'warn': _exclamation,
          'ok': _ok, 'globe': _globe, 'screens': _screens, 'eject': _eject,
          'usb': _usb, 'gear': _gear}
SPINNING = ('busy', 'update')

def _spinner(cr, s, c, color, alpha, angle):
    r, g, b = color
    cr.set_source_rgba(r, g, b, 0.18); cr.arc(c, c, s * 0.40, 0, 2 * math.pi); cr.stroke()
    cr.set_source_rgba(r, g, b, alpha); cr.arc(c, c, s * 0.40, angle, angle + 1.6); cr.stroke()

def icon(kind, color, size=22, alpha=0.92):
    size = dp(size)
    d = Gtk.DrawingArea(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER); d.set_size_request(size, size)
    state = {'a': 0.0}
    def draw(w, cr):
        r, g, b = color
        cr.set_source_rgba(r, g, b, alpha); cr.set_line_width(max(2.0, size / 11)); cr.set_line_cap(1)
        if kind in SPINNING:
            _spinner(cr, size, size / 2, color, alpha, state['a'])
        elif kind in SHAPES:
            SHAPES[kind](cr, size, size / 2)
    d.connect('draw', draw)
    if kind in SPINNING:
        def spin():
            state['a'] = (state['a'] + 0.25) % (2 * math.pi); d.queue_draw(); return True
        GLib.timeout_add(50, spin)
    return d

# the icon of a network, its kind and bars changed later (st['kind'], st['bars']): wifi (arcs, the empty ones faint),
# wired (a plug), none (a Wi-Fi crossed out)
def net_icon(color, kind='none', level=0, size=20):
    size = dp(size)
    d = Gtk.DrawingArea(valign=Gtk.Align.CENTER); d.set_size_request(size, size)
    st = {'kind': kind, 'bars': level, 'color': color}
    def draw(w, cr):
        s = size; r, g, b = st['color']; cr.set_line_width(max(2.0, s / 10)); cr.set_line_cap(1)
        if st['kind'] == 'wired':
            cr.set_source_rgba(r, g, b, 0.95)
            cr.rectangle(s * 0.28, s * 0.22, s * 0.44, s * 0.34); cr.stroke()
            cr.move_to(s * 0.40, s * 0.22); cr.line_to(s * 0.40, s * 0.08); cr.stroke()
            cr.move_to(s * 0.60, s * 0.22); cr.line_to(s * 0.60, s * 0.08); cr.stroke()
            cr.move_to(s * 0.50, s * 0.56); cr.line_to(s * 0.50, s * 0.92); cr.stroke()
            return
        cx, cy = s / 2, s * 0.86
        for k in range(1, 4):
            on = st['kind'] == 'wifi' and st['bars'] >= k + 1
            cr.set_source_rgba(r, g, b, 0.95 if on else 0.30)
            cr.arc(cx, cy, s * 0.22 * k, -math.pi * 0.78, -math.pi * 0.22); cr.stroke()
        cr.set_source_rgba(r, g, b, 0.95 if st['kind'] == 'wifi' else 0.30); cr.arc(cx, cy, s * 0.07, 0, 2 * math.pi); cr.fill()
        if st['kind'] == 'none':
            # the slash red in a card, white on the red pill of the sign-in screen
            cr.set_source_rgba(*((1, 1, 1, 1.0) if st['color'] == (1, 1, 1) else (0.94, 0.27, 0.27, 1.0)))
            cr.move_to(s * 0.15, s * 0.15); cr.line_to(s * 0.85, s * 0.85); cr.stroke()
    d.connect('draw', draw); d.st = st
    return d

# the eye in the field, as on the sign-in of Windows: the password shows while it is on, hidden again by itself
# when the screen leaves
# drawn here as the other icons: the icons of the theme are SVG, and the image has no SVG loader for GTK (the eye of
# the icon theme would come out as a broken picture on the device, though the theme is there)
def eye(shown):
    import cairo
    s = dp(18); c = s / 2
    sf = cairo.ImageSurface(cairo.FORMAT_ARGB32, s, s); cr = cairo.Context(sf)
    cr.set_source_rgba(0.29, 0.33, 0.39, 1.0); cr.set_line_width(max(1.5, s / 12)); cr.set_line_cap(1)
    cr.move_to(s * 0.06, c); cr.curve_to(s * 0.30, s * 0.16, s * 0.70, s * 0.16, s * 0.94, c)
    cr.curve_to(s * 0.70, s * 0.84, s * 0.30, s * 0.84, s * 0.06, c); cr.stroke()
    cr.arc(c, c, s * 0.15, 0, 2 * math.pi); cr.fill()
    if shown:
        cr.move_to(s * 0.14, s * 0.86); cr.line_to(s * 0.86, s * 0.14); cr.stroke()
    return Gdk.pixbuf_get_from_surface(sf, 0, 0, s, s)
def reveal(e, *_):
    e.set_visibility(not e.get_visibility())
    e.set_icon_from_pixbuf(Gtk.EntryIconPosition.SECONDARY, eye(e.get_visibility()))
