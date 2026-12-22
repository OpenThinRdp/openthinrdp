# The PIN of the settings: OK prints the PIN typed (exit 0); Cancel 11.
from gi.repository import Gtk
from . import leaving, page
from .icons import icon
from .leaving import leave, escape_closes
from .options import txt
from .theme import COLORS
from .widgets import label, close_save

def run(A):
    p = page.build(A, 400); win, card = p.win, p.card
    card.pack_start(icon('gear', COLORS['info'], 40, 1.0), False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 2)
    if A.text: card.pack_start(label(A.text, 'text'), False, False, 0)
    ep = Gtk.Entry(visibility=False); ep.set_input_purpose(Gtk.InputPurpose.PIN); card.pack_start(ep, False, False, 4)
    ok = lambda *_: leave(0, ep.get_text()) if ep.get_text() else ep.grab_focus()
    close_save(card, txt(A, 't_close'), txt(A, 't_save'), lambda *_: leave(11), ok)
    ep.connect('activate', ok)
    escape_closes(win, 11)
    leaving.set_code(11)
    win.show_all(); ep.grab_focus()
    leaving.run()
