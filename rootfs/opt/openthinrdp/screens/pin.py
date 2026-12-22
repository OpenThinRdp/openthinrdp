# The PIN of the settings: OK prints the PIN typed (exit 0); Cancel 11.
from gi.repository import Gtk
from . import leaving, page
from .icons import icon
from .leaving import leave, escape_closes
from .options import txt
from .sizes import dp, SW
from .theme import COLORS
from .widgets import label, button

def run(A):
    p = page.build(A); win, mid, card, sp = p.win, p.mid, p.card, p.splash
    card.set_size_request(dp(min(400, SW - 40)), dp(-1))
    card.pack_start(icon('gear', COLORS['info'], 40, 1.0), False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 2)
    if A.text: card.pack_start(label(A.text, 'text'), False, False, 0)
    ep = Gtk.Entry(visibility=False); ep.set_input_purpose(Gtk.InputPurpose.PIN); card.pack_start(ep, False, False, 4)
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.CENTER); row.set_margin_top(dp(6))
    ok = lambda *_: leave(0, ep.get_text()) if ep.get_text() else ep.grab_focus()
    row.pack_start(button(txt(A, 't_close'), 'secondary', lambda *_: leave(11)), False, False, 0)
    row.pack_start(button(txt(A, 't_save'), 'primary', ok), False, False, 0)
    card.pack_start(row, False, False, 0)
    ep.connect('activate', ok)
    escape_closes(win, 11)
    leaving.set_code(11)
    win.show_all(); ep.grab_focus()
    leaving.run()
