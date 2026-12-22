# A question at the top of the screen, above the session (remote-screen.sh: REMOTE_CONSENT=ask; schedule.sh).
from gi.repository import Gtk
from . import leaving
from .icons import icon
from .leaving import leave, countdown
from .sizes import dp, geo
from .theme import COLORS
from .widgets import label

def run(A):
    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(10)); box.get_style_context().add_class('toast')
    head = Gtk.Box(spacing=dp(12)); head.pack_start(icon('warn', COLORS['warn'], 28, 1.0), False, False, 0)
    # a wrapped label in a popup gets the height of its narrowest width, lines it does not use: the width it needs as
    # its minimum too
    def fixed(l, text, chars): l.set_width_chars(min(chars, max(len(s) for s in text.split('\n')))); return l
    head.pack_start(fixed(label(A.heading, 'heading', xalign=0, chars=44), A.heading, 44), True, True, 0)
    box.pack_start(head, False, False, 0)
    TX = A.text.replace('\\n', '\n')
    tx = fixed(label(TX, 'text', xalign=0, chars=52), TX, 52); tx.set_justify(Gtk.Justification.LEFT)
    box.pack_start(tx, False, False, 0)
    bar = Gtk.ProgressBar()
    if A.timeout: box.pack_start(bar, False, False, 0)
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.END)
    for b in A.button:
        text, _, c = b.rpartition(':')
        bt = Gtk.Button(label=text); bt.get_style_context().add_class('primary' if c == A.primary else 'secondary')
        bt.set_can_focus(False)
        bt.connect('clicked', lambda _b, c=int(c): leave(c)); row.pack_start(bt, False, False, 0)
    box.pack_start(row, False, False, 0); win.add(box)
    if A.timeout:
        countdown(bar, A.seconds, 70)
    win.show_all()
    w, h = win.get_size(); win.move(geo.x + (geo.width - w) // 2, geo.y + dp(24))
    leaving.run()
