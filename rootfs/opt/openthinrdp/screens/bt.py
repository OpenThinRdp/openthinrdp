# the Bluetooth page (bt.sh as root): the devices around, one paired or removed, the result on the page
# Strings on stdin as for the Wi-Fi page: heading, hint, scanning, nonefound, paired, pair, remove, refresh, close, ok, fail
import subprocess, sys, types
from gi.repository import Gtk
from . import leaving, page
from .leaving import leave, escape_closes
from .sizes import dp
from .options import stdin_texts
from .widgets import left_label, button, result_line, in_background

BT = ['sudo', '-n', '/opt/openthinrdp/bt.sh']

def call_bt(args, input=None):
    """bt.sh with a deadline: a hung one must not leave the page on "scanning" with the buttons off. None = no answer."""
    try:
        return subprocess.run(BT + args, input=input, capture_output=True, text=True, timeout=60)
    except Exception as e:
        print('ui.py bt: %s failed: %s' % (args[0], e), file=sys.stderr, flush=True)
        return None

def build(p, t, act):
    """The page in the card. act holds what the buttons run (scan, pair, remove), filled by the caller after this
    returns. Returns the widgets."""
    card = p.card
    card.pack_start(left_label(t('heading'), 'heading'), False, False, 0)
    if t('hint') != 'hint': card.pack_start(left_label(t('hint'), 'text', 80), False, False, 0)
    lb = Gtk.ListBox(); lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
    sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.set_vexpand(True); sc.add(lb)
    card.pack_start(sc, True, True, 0)
    res = left_label('', 'text', 80); card.pack_start(res, False, False, 0)
    bar = Gtk.Box(spacing=dp(10))
    brf = button(t('refresh'), 'secondary', lambda *_: act['scan']()); bpair = button(t('pair'), 'primary', lambda *_: act['pair']())
    brm = button(t('remove'), 'secondary', lambda *_: act['remove']())
    bar.pack_start(brf, False, False, 0); bar.pack_end(button(t('close'), 'secondary', lambda *_: leave(11)), False, False, 0)
    bar.pack_end(bpair, False, False, 0); bar.pack_end(brm, False, False, 0); card.pack_start(bar, False, False, 0)
    return types.SimpleNamespace(lb=lb, res=res, brf=brf, bpair=bpair, brm=brm)

def busy(w, on):
    for b in (w.brf, w.bpair, w.brm): b.set_sensitive(not on)

def fill(w, t, out, failed=False):
    """The list from the lines bt.sh printed (address, name, paired), and the page free again."""
    for r in w.lb.get_children(): w.lb.remove(r)
    for line in out.splitlines():
        p = line.split('\t')
        if len(p) < 3: continue
        # the address first and the paired flag last, whatever is in between is the name (bt.sh keeps tabs out of it)
        row = Gtk.ListBoxRow(); row.mac = p[0]
        row.add(left_label(' '.join(p[1:-1]) + '  (' + p[0] + ')' + ('   · ' + t('paired') if p[-1] == '1' else ''), 'text', 70)); w.lb.add(row)
    w.lb.show_all(); busy(w, False)
    if failed: result_line(w.res, t('fail'), 'result-err')
    elif not w.lb.get_children(): result_line(w.res, t('nonefound'), 'text')
    elif w.res.get_text() == t('scanning'): result_line(w.res, '', 'text')

def run(A):
    p = page.build(A, 640, 560); win = p.win
    T = stdin_texts()
    t = lambda k: T.get(k, k)
    PIN = T.pop('pinvalue', '')   # the PIN of the settings as typed (empty without one): bt.sh checks it again
    act = {}
    w = build(p, t, act)
    def scan():
        busy(w, True); result_line(w.res, t('scanning'), 'result-busy')
        in_background(lambda: call_bt(['scan']), lambda r: fill(w, t, r.stdout if r else '', r is None))
    def change(what):
        row = w.lb.get_selected_row()
        if not row: return
        busy(w, True); result_line(w.res, t('scanning') if what == 'pair' else '', 'result-busy')
        def done(r):
            if r is not None and r.returncode == 0:
                scan(); result_line(w.res, t('ok'), 'result-ok')
            else:
                busy(w, False)
                said = r.stdout.strip().split('\n')[0] if r is not None and r.stdout.strip() else ''
                result_line(w.res, said or t('fail'), 'result-err')
        in_background(lambda: call_bt([what, row.mac], input=PIN + '\n'), done)
    act.update(scan=scan, pair=lambda: change('pair'), remove=lambda: change('remove'))
    escape_closes(win, 11)
    leaving.set_code(11)
    win.show_all(); scan()
    leaving.run()
