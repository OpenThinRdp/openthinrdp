# ui.py screens: the main screen and the order of the screens.
# --screens = "N X Y W H;..." the monitors with a picture by their number (their place among the connected outputs as X
# lists them), --primary and --default = the main one (auto or a number) and the order (empty = auto, else "2,1").
# Each monitor shows its number big for as long as the screen is open. Save prints "MAIN|ORDER" (exit 0); 11 = close.
from gi.repository import Gtk
from . import leaving, page
from .icons import icon
from .leaving import leave, escape_closes
from .options import txt
from .sizes import dp
from .theme import COLORS
from .widgets import label, left_label, close_save

def run(A):
    p = page.build(A, 460); win, card = p.win, p.card
    import itertools
    mons = []
    for m in A.screens.split(';'):
        p = m.split()
        if len(p) == 5 and all(x.lstrip('-').isdigit() for x in p): mons.append([int(x) for x in p])
    nums = sorted(m[0] for m in mons)
    for n, x, y, w, h in mons:
        b = Gtk.Window(type=Gtk.WindowType.POPUP)
        b.get_style_context().add_class('screennum')
        l = Gtk.Label(label=str(n)); l.get_style_context().add_class('screennum'); b.add(l)
        sz = max(dp(120), min(w, h) // 3); b.set_default_size(sz, sz)
        b.move(x + dp(30), y + dp(30)); b.show_all()
    card.pack_start(icon('screens', COLORS['info'], 40, 1.0), False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 2)
    if A.text: card.pack_start(label(A.text, 'text'), False, False, 0)
    grid = Gtk.Grid(column_spacing=dp(12), row_spacing=dp(10), halign=Gtk.Align.CENTER)
    main = Gtk.ComboBoxText(); main.append('auto', txt(A, 't_auto'))
    for n in nums: main.append(str(n), str(n))
    if not main.set_active_id(A.primary or 'auto'): main.set_active_id('auto')
    order = Gtk.ComboBoxText(); order.append('', txt(A, 't_auto'))
    for o in itertools.permutations(nums):
        order.append(','.join(map(str, o)), '  →  '.join(map(str, o)))
    if not order.set_active_id(A.default or ''): order.set_active_id('')
    for i, (t, w) in enumerate(((txt(A, 't_main'), main), (txt(A, 't_order'), order))):
        grid.attach(left_label(t, 'text'), 0, i, 1, 1); grid.attach(w, 1, i, 1, 1)
    card.pack_start(grid, False, False, 4)
    save = lambda *_: leave(0, (main.get_active_id() or 'auto') + '|' + (order.get_active_id() or ''))
    close_save(card, txt(A, 't_close'), txt(A, 't_save'), lambda *_: leave(11), save)
    escape_closes(win, 11)
    leaving.set_code(11)
    win.show_all()
    leaving.run()
