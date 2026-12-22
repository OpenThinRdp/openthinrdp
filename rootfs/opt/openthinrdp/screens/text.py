# A text read from stdin as it comes (diagnostics, the changes of an update).
import os, sys
from gi.repository import Gtk, GLib
from . import leaving, page
from .leaving import leave, countdown, escape_closes
from .options import txt
from .sizes import dp, SW, SH
from .widgets import left_label, button

def run(A):
    p = page.build(A); win, mid, card, splash = p.win, p.mid, p.card, p.splash
    if splash: mid.remove(splash)      # the card takes the screen: no background picture above it
    card.set_size_request(dp(min(900, SW - 40)), dp(min(600, SH - 40))); card.set_spacing(dp(12))
    card.pack_start(left_label(A.heading, 'heading'), False, False, 0)
    if A.text: card.pack_start(left_label(A.text, 'small', 120), False, False, 0)
    tv = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    tv.get_style_context().add_class('mono'); tv.set_left_margin(4)
    sc = Gtk.ScrolledWindow(); sc.add(tv); card.pack_start(sc, True, True, 0)
    buf = tv.get_buffer()
    def on_text(src, cond):
        data = os.read(sys.stdin.fileno(), 65536)
        if not data: return False
        buf.insert(buf.get_end_iter(), data.decode('utf-8', 'replace')); return True
    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, on_text)
    # --timeout N: ends with 70 after N seconds, a bar shows the time left
    if A.timeout:
        bar = Gtk.ProgressBar(); card.pack_start(bar, False, False, 0)
        countdown(bar, A.seconds, 70)
    row = Gtk.Box(spacing=dp(10)); bc = button(txt(A, 't_close'), 'secondary' if A.primary else 'primary', lambda *_: leave(0))
    row.pack_end(bc, False, False, 0)
    # more buttons (--button LABEL:CODE), left of Close: the code they end with; --primary CODE is the main one, with
    # the focus (Enter presses it)
    focus = bc
    for b in A.button:
        lbl, _, c = b.rpartition(':')
        if lbl and c.isdigit():
            bb = button(lbl, 'primary' if c == A.primary else 'secondary', lambda *_, c=int(c): leave(c)); row.pack_start(bb, False, False, 0)
            if c == A.primary: focus = bb
    card.pack_start(row, False, False, 0)
    escape_closes(win, 0)
    leaving.set_code(0)
    win.show_all(); focus.grab_focus()
    leaving.run()
