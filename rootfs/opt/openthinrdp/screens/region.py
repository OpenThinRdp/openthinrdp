# The language and the keyboard at the first start.
# On stdin, tab separated:
#   L  code  name  keyboard  heading  text  language  keyboard  try  next   one line per language: the name it gives
#                                                                           itself, its usual keyboard, and the texts
#                                                                           of this screen in it
#   K  code  name                                                           one line per keyboard
# A language chosen shows the screen in it at once and, until a keyboard is chosen by hand, its usual keyboard. A
# keyboard chosen is set at once (setxkbmap), for the field where it is tried.
import subprocess, sys
from gi.repository import Gtk
from . import leaving, page
from .icons import icon
from .leaving import leave
from .sizes import dp, SW
from .theme import COLORS
from .widgets import label, button

def run(A):
    p = page.build(A); win, mid, card, sp = p.win, p.mid, p.card, p.splash
    langs, kbds = {}, []
    for line in sys.stdin.read().split('\n'):
        p = line.split('\t')
        if p[0] == 'L' and len(p) >= 10: langs[p[1]] = p[2:10]
        elif p[0] == 'K' and len(p) >= 3: kbds.append((p[1], p[2]))
    if not langs: sys.exit(1)
    card.set_size_request(dp(min(520, SW - 40)), dp(-1))
    card.pack_start(icon('globe', COLORS['info'], 46, 1.0), False, False, 0)
    head = label('', 'heading'); card.pack_start(head, False, False, 2)
    tx = label('', 'text'); card.pack_start(tx, False, False, 0)
    grid = Gtk.Grid(column_spacing=dp(16), row_spacing=dp(10)); grid.set_margin_top(dp(10))
    fl, fk = Gtk.Label(xalign=0), Gtk.Label(xalign=0)
    cl, ck = Gtk.ComboBoxText(), Gtk.ComboBoxText()
    for c, v in langs.items(): cl.append(c, v[0])
    for c, n in kbds: ck.append(c, n)
    tr = Gtk.Entry()
    for r, (f, w) in enumerate(((fl, cl), (fk, ck), (None, tr))):
        if f:
            f.get_style_context().add_class('field'); f.set_valign(Gtk.Align.CENTER); grid.attach(f, 0, r, 1, 1)
        w.set_hexpand(True); grid.attach(w, 1, r, 1, 1)
    card.pack_start(grid, False, False, 0)
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.END); row.set_margin_top(dp(8))
    nx = button('', 'primary', lambda *_: leave(0, '%s %s' % (cl.get_active_id() or '', ck.get_active_id() or '')))
    row.pack_start(nx, False, False, 0); card.pack_start(row, False, False, 0)
    st = {'auto': True, 'busy': False}      # auto: the keyboard follows the language; busy: set from here, not by hand
    def set_kbd(k):
        st['busy'] = True
        if not ck.set_active_id(k):
            ck.append(k, k); ck.set_active_id(k)
        st['busy'] = False
    def lang_changed(*_):
        v = langs.get(cl.get_active_id())
        if not v: return
        head.set_text(v[2].replace('\\n', '\n')); tx.set_text(v[3].replace('\\n', '\n'))
        fl.set_text(v[4]); fk.set_text(v[5]); tr.set_placeholder_text(v[6]); nx.set_label(v[7])
        if st['auto']: set_kbd(v[1])
    def kbd_changed(*_):
        k = ck.get_active_id()
        if not k: return
        if not st['busy']: st['auto'] = False
        try: subprocess.run(['setxkbmap', k], timeout=5)
        except Exception: pass
    cl.connect('changed', lang_changed); ck.connect('changed', kbd_changed)
    if not cl.set_active_id(A.lang): cl.set_active(0)
    # a keyboard other than the usual one of the language (set by the site file): kept, and no longer following it
    if A.kbd and A.kbd != langs[cl.get_active_id()][1]:
        set_kbd(A.kbd); st['auto'] = False
    leaving.set_code(1)
    win.show_all(); cl.grab_focus()
    leaving.run()
