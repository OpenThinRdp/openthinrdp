# The corner of the USB devices above the session (kiosk-usb.sh): bottom right of the main screen, just above the
# clock of the taskbar of Windows (--above: its height in pixels), where it is in the way the least. --small: a notice
# for a few seconds (a device plugged in or out, a stick removed or still in use), one line "heading<TAB>detail" for
# each event; --text: while a stick is mounted, a thin tab on the edge of the screen that opens on "eject + the text"
# under the pointer. Pressed: exit 0; the notice alone closes by itself after 6 s (exit 1)
import math, time
from gi.repository import Gtk, Gdk, GLib
from . import leaving
from .icons import icon
from .leaving import leave
from .sizes import dp, geo

def shaped(child, radius, left_only=False):
    """A popup window around child, cut to a rectangle with round corners (the left ones only: on the edge of the
    screen). The X server takes the cut only before the window is shown: laid out hidden, cut, then shown."""
    import cairo
    w = Gtk.Window(type=Gtk.WindowType.POPUP); w.get_style_context().add_class('cornerwin')
    w.add(child); child.show_all(); w.realize()
    _, nat = w.get_preferred_size(); ww, hh = max(1, nat.width), max(1, nat.height)
    r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = 0, 0, ww, hh; w.resize(ww, hh); w.size_allocate(r)
    m = cairo.ImageSurface(cairo.FORMAT_A1, ww, hh); cr = cairo.Context(m); k = min(radius, hh / 2, ww)
    cr.new_sub_path()
    if left_only:
        cr.move_to(ww, 0); cr.line_to(ww, hh)
    else:
        cr.arc(ww - k, k, k, -math.pi / 2, 0); cr.arc(ww - k, hh - k, k, 0, math.pi / 2)
    cr.arc(k, hh - k, k, math.pi / 2, math.pi); cr.arc(k, k, k, math.pi, 3 * math.pi / 2); cr.close_path(); cr.fill()
    m.flush(); w.shape_combine_region(Gdk.cairo_region_create_from_surface(m))
    return w, ww, hh

def eject_tab(text, right, bottom):
    """The tab on the edge of the screen and the button it opens into. Returns (tab, opened)."""
    # the tab: 8 px of blue on the edge; with the pointer on it the button on top of it, gone when the pointer leaves
    stub = Gtk.Box(); stub.set_size_request(dp(8), dp(30))
    tab, tw, th = shaped(stub, dp(6), left_only=True); tab.move(right - tw, bottom - th)
    b = Gtk.Button(); b.get_style_context().add_class('ejecttab'); b.set_can_focus(False); b.set_size_request(-1, dp(30))
    bx = Gtk.Box(spacing=dp(6)); bx.pack_start(icon('eject', (1, 1, 1), 13, 1.0), False, False, 0)
    bx.pack_start(Gtk.Label(label=text), False, False, 0); b.add(bx); b.connect('clicked', lambda *_: leave(0))
    opened, ow, oh = shaped(b, dp(6), left_only=True); opened.move(right - ow, bottom - oh)
    # where the pointer is, not the enter and leave events (they do not come when a window appears under it)
    pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
    def hover():
        _, px, py = pointer.get_position()
        inside = py >= bottom - oh and py < bottom and px >= right - (ow if opened.get_visible() else tw) and px < right
        if inside and not opened.get_visible(): opened.show(); opened.get_window().raise_()
        elif not inside and opened.get_visible(): opened.hide()
        return True
    GLib.timeout_add(150, hover)
    tab.show()
    return tab, opened

def device_notice(A, right, bottom, beside_tab):
    """The notice of what was plugged in or out, one card for all the events of --small."""
    # one line "what happened<TAB>the device" for each event (kiosk-usb.sh): the first in bold, the second under it
    nb = Gtk.Box(spacing=dp(10))
    ib = icon(A.icon if A.icon == 'info' else 'usb', (1, 1, 1), 18, 1.0); ib.set_margin_start(dp(12)); ib.set_valign(Gtk.Align.CENTER)
    nb.pack_start(ib, False, False, 0)
    tx = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(1))
    tx.set_margin_top(dp(7)); tx.set_margin_bottom(dp(7)); tx.set_margin_end(dp(14))
    for line in A.small.split('\n'):
        head, _, detail = line.partition('\t')
        for t, cls in ((head, 'cornerhead'), (detail, 'cornerdetail')):
            if not t: continue
            l = Gtk.Label(label=t, xalign=0); l.get_style_context().add_class(cls); tx.pack_start(l, False, False, 0)
    nb.pack_start(tx, False, False, 0)
    note, nw, nh = shaped(nb, dp(10)); note.move(right - nw - (dp(16) if beside_tab else dp(6)), bottom - nh)
    note.show()
    return note

def run(A):
    try: above = int(A.above or 0)
    except ValueError: above = 0
    right, bottom = geo.x + geo.width, geo.y + geo.height - above - dp(6)
    tab, opened = eject_tab(A.text, right, bottom) if A.text else (None, None)
    note = device_notice(A, right, bottom, tab is not None) if A.small else None
    wins = [w for w in (tab, note) if w is not None]
    t0 = time.time()
    def poll():
        if note is not None and note.get_visible() and time.time() - t0 > 6:
            if not A.text:
                leave(1); return False
            note.hide()
        for w in wins + [opened]:
            if w is not None and w.get_visible() and w.get_window(): w.get_window().raise_()
        return True
    GLib.timeout_add(500, poll)
    leaving.run()
