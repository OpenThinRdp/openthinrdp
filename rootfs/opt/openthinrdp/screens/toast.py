# The small notice in the top right corner (no background): the progress of an update; --while-file: the
# remote screen, while FILE is there; --timeout: a notice for that many seconds (a webcam plugged in).
import os, time
from gi.repository import Gtk, GLib
from . import leaving
from .icons import icon
from .leaving import leave
from .progress import update_poll
from .sizes import dp, geo, screen
from .theme import ACCENT, COLORS, rgb
from .widgets import label

def run(A):
    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=dp(14)); box.get_style_context().add_class('toast')
    kind = 'info' if A.timeout else 'warn' if A.while_file else 'update'
    box.pack_start(icon(kind, COLORS[kind], 28, 1.0), False, False, 0)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(6))
    # one line for the remote screen notice: a wrapped label in a popup is given room for lines it does not use
    tl = label(A.text, 'text', wrap=not A.while_file, xalign=0, chars=34); col.pack_start(tl, False, False, 0)
    bar = Gtk.ProgressBar(); bar.set_size_request(dp(260), dp(-1))
    if not A.while_file and not A.timeout: col.pack_start(bar, False, False, 0)
    t0 = time.time()
    box.pack_start(col, True, True, 0); win.add(box)
    frame = []
    if A.while_file:
        # the remote screen: a blue frame around every screen while an administrator can see it (the colour of the
        # project, not a warning), thin, above the session, the clicks going through it to what is under. The
        # notice can be hidden (#4: on IGEL it can be moved, here it covered what the user needed); the frame stays
        col.set_valign(Gtk.Align.CENTER)
        if A.t_hide:
            hb = Gtk.Button(label=A.t_hide); hb.get_style_context().add_class('secondary'); hb.set_can_focus(False)
            hb.set_valign(Gtk.Align.CENTER); hb.connect('clicked', lambda _b: win.hide()); box.pack_start(hb, False, False, 0)
        import cairo
        T = dp(6); fc = rgb(ACCENT, ACCENT)
        disp = screen.get_display()
        for i in range(disp.get_n_monitors()):
            g = disp.get_monitor(i).get_geometry()
            for x, y, w, h in ((g.x, g.y, g.width, T), (g.x, g.y + g.height - T, g.width, T),
                               (g.x, g.y, T, g.height), (g.x + g.width - T, g.y, T, g.height)):
                f = Gtk.Window(type=Gtk.WindowType.POPUP)
                f.override_background_color(Gtk.StateFlags.NORMAL, fc)
                f.set_default_size(w, h); f.set_size_request(w, h); f.move(x, y); f.show()
                f.input_shape_combine_region(cairo.Region())
                frame.append(f)
    def poll():
        if A.timeout:
            if time.time() - t0 >= A.seconds: leave(0); return False
            if win.get_window(): win.get_window().raise_()
            return True
        if A.while_file:
            if not os.path.exists(A.while_file): leave(0); return False
            # above a window shown after it (the session starting full screen, a dialog)
            for f in frame + [win]:
                if f.get_visible() and f.get_window(): f.get_window().raise_()
            return True
        return update_poll(bar, tl, A.text)
    poll(); GLib.timeout_add(700, poll)
    win.show_all()
    w, h = win.get_size(); win.move(geo.x + geo.width - w - dp(24), geo.y + dp(24))
    leaving.run()
