# A message: icon, heading, text, buttons; a picture beside the text, a countdown, a progress bar.
import os, sys
from gi.repository import Gtk, GLib
from . import leaving, page
from .icons import icon
from .leaving import leave, countdown
from .pictures import picture
from .progress import update_poll
from .sizes import dp, SW
from .theme import COLORS
from .widgets import label

def add_text(card, A, qr, wide):
    """The text, beside (or above) the picture when there is one. Returns its label."""
    if qr:
        tx = Gtk.Label(label=A.text.replace('\\n', '\n'), xalign=0); tx.get_style_context().add_class('text')
        tx.set_line_wrap(True); tx.set_max_width_chars(58 if wide else 52); tx.set_justify(Gtk.Justification.LEFT)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if wide else Gtk.Orientation.VERTICAL, spacing=dp(22))
        body.pack_start(tx, True, True, 0)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(6), valign=Gtk.Align.START, halign=Gtk.Align.CENTER)
        side.pack_start(qr, False, False, 0)
        if A.note: side.pack_start(label(A.note.replace('\\n', '\n'), 'small', chars=22), False, False, 0)
        body.pack_start(side, False, False, 0)
        card.pack_start(body, False, False, 4)
    else:
        tx = label(A.text.replace('\\n', '\n'), 'text'); card.pack_start(tx, False, False, 0)
    return tx

def add_buttons(card, A):
    """The buttons of --button LABEL:CODE. Returns them by code."""
    buttons = {}
    if not A.button:
        return buttons
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.CENTER); row.set_margin_top(dp(8))
    for b in A.button:
        text, _, c = b.rpartition(':')
        bt = Gtk.Button(label=text); bt.get_style_context().add_class('primary' if c == A.primary else 'secondary')
        # a progress screen: its buttons only by mouse or touch (before show_all, or GTK focuses the first one).
        # An Enter pressed twice after the password would otherwise press Cancel on the screen that follows it.
        if A.progress: bt.set_can_focus(False)
        bt.connect('clicked', lambda _b, c=int(c): leave(c)); row.pack_start(bt, False, False, 0); buttons[c] = bt
    card.pack_start(row, False, False, 0)
    return buttons

def follow_stdin(bar, tx):
    """--progress: the bar and the text follow what comes on stdin, until 100 or the end of the input."""
    # the yad progress protocol on stdin: a number = percent, "# text" = text; 100 or end of input = done.
    # Between two steps the bar keeps moving slowly towards the next one, so it never looks stuck.
    st = {'target': 0.0, 'shown': 0.0}
    def creep():
        cap = min(st['target'] + 25.0, 95.0)
        if st['shown'] < cap:
            st['shown'] += max(0.05, (cap - st['shown']) * 0.012)
        bar.set_fraction(min(st['shown'], 100.0) / 100.0); return True
    GLib.timeout_add(100, creep)
    # Every line that has arrived, not one per wake-up: a percent and its text come together, and a buffered
    # second line would wait for the next write, so the text would stay one step behind (and stick while waiting).
    pending = {'b': ''}
    def on_input(src, cond):
        try: data = os.read(sys.stdin.fileno(), 65536).decode('utf-8', 'replace')
        except BlockingIOError: return True
        if not data:
            leave(0); return False
        lines = (pending['b'] + data).split('\n'); pending['b'] = lines.pop()
        for line in (l.strip() for l in lines):
            if line.startswith('#'):
                tx.set_text(line[1:].strip())
                continue
            try: v = max(0.0, min(100.0, float(line)))
            except ValueError: continue
            st['target'] = v; st['shown'] = max(st['shown'], v)
            if v >= 100:
                bar.set_fraction(1.0); GLib.timeout_add(250, lambda: leave(0) or False); return False
        return True
    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, on_input)

def run(A):
    p = page.build(A); win, card = p.win, p.card
    # a picture beside the text (the help to connect): wider, the steps left aligned and the picture on the right; on a
    # narrow screen the picture goes below them
    qr = picture(A.image, 164, 164) if A.image else None
    wide = qr is not None and SW >= 760
    card.set_size_request(dp(min(700 if qr else 460, SW - 40)), dp(-1))
    if A.icon:
        ic = icon(A.icon, COLORS.get(A.icon, COLORS['info']), 46, 1.0); ic.set_margin_bottom(dp(2)); card.pack_start(ic, False, False, 0)
    if A.heading: card.pack_start(label(A.heading, 'heading', chars=60 if qr else 52), False, False, 2)
    tx = add_text(card, A, qr, wide)
    bar = None
    if A.progress or A.update or A.timeout:
        bar = Gtk.ProgressBar(); bar.set_margin_top(dp(6)); card.pack_start(bar, False, False, 0)
    if A.small: card.pack_start(label(A.small.replace('\\n', '\n'), 'small'), False, False, 2)
    buttons = add_buttons(card, A)
    if A.timeout:
        countdown(bar, A.seconds, 70)
    if A.progress:
        follow_stdin(bar, tx)
    if A.update:
        base = A.text.replace('\\n', '\n')
        poll = lambda: update_poll(bar, tx, base)
        poll(); GLib.timeout_add(700, poll)
    win.show_all()
    if A.progress: pass                     # no button takes the keyboard there (above)
    elif A.default in buttons: buttons[A.default].grab_focus()
    elif buttons: list(buttons.values())[0].grab_focus()
    leaving.run()
