# the Bluetooth page (bt.sh as root): the devices around, one paired or removed, the result on the page
# Strings on stdin as for the Wi-Fi page: heading, hint, scanning, nonefound, paired, pair, remove, refresh, close, ok, fail
import subprocess, sys, threading
from gi.repository import Gtk, GLib
from . import leaving, page
from .leaving import leave, escape_closes
from .sizes import dp, SW, SH
from .texts import stdin_texts
from .widgets import left_label, button, result_line

def run(A):
    p = page.build(A); win, mid, card, sp = p.win, p.mid, p.card, p.splash
    T = stdin_texts()
    t = lambda k: T.get(k, k)
    BT = ['sudo', '-n', '/opt/openthinrdp/bt.sh']
    PIN = T.pop('pinvalue', '')   # the PIN of the settings as typed (empty without one): bt.sh checks it again
    card.set_size_request(dp(min(640, SW - 40)), dp(min(560, SH - 40))); card.set_spacing(dp(12))
    if sp: mid.remove(sp)
    card.pack_start(left_label(t('heading'), 'heading'), False, False, 0)
    if t('hint') != 'hint': card.pack_start(left_label(t('hint'), 'text', 80), False, False, 0)
    lb = Gtk.ListBox(); lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
    sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.set_vexpand(True); sc.add(lb)
    card.pack_start(sc, True, True, 0)
    res = left_label('', 'text', 80); card.pack_start(res, False, False, 0)
    say = lambda text, cls: result_line(res, text, cls)
    bar = Gtk.Box(spacing=dp(10))
    brf = button(t('refresh'), 'secondary', lambda *_: scan()); bpair = button(t('pair'), 'primary', lambda *_: act('pair'))
    brm = button(t('remove'), 'secondary', lambda *_: act('remove'))
    bar.pack_start(brf, False, False, 0); bar.pack_end(button(t('close'), 'secondary', lambda *_: leave(11)), False, False, 0)
    bar.pack_end(bpair, False, False, 0); bar.pack_end(brm, False, False, 0); card.pack_start(bar, False, False, 0)
    def busy(on):
        for b in (brf, bpair, brm): b.set_sensitive(not on)
    def call(args, input=None):
        # bt.sh with a deadline: a hung one must not leave the page on "scanning" with the buttons off
        try:
            return subprocess.run(BT + args, input=input, capture_output=True, text=True, timeout=60)
        except Exception as e:
            print('ui.py bt: %s failed: %s' % (args[0], e), file=sys.stderr, flush=True)
            return None
    def fill(out, failed=False):
        for r in lb.get_children(): lb.remove(r)
        for line in out.splitlines():
            p = line.split('\t')
            if len(p) < 3: continue
            # the address first and the paired flag last, whatever is in between is the name (bt.sh keeps tabs out of it)
            row = Gtk.ListBoxRow(); row.mac = p[0]
            row.add(left_label(' '.join(p[1:-1]) + '  (' + p[0] + ')' + ('   · ' + t('paired') if p[-1] == '1' else ''), 'text', 70)); lb.add(row)
        lb.show_all(); busy(False)
        if failed: say(t('fail'), 'result-err')
        elif not lb.get_children(): say(t('nonefound'), 'text')
        elif res.get_text() == t('scanning'): say('', 'text')
    def scan():
        busy(True); say(t('scanning'), 'result-busy')
        def run():
            r = call(['scan'])
            GLib.idle_add(fill, r.stdout if r else '', r is None)
        threading.Thread(target=run, daemon=True).start()
    def act(what):
        row = lb.get_selected_row()
        if not row: return
        busy(True); say(t('scanning') if what == 'pair' else '', 'result-busy')
        def run():
            r = call([what, row.mac], input=PIN + '\n')
            def done():
                if r is not None and r.returncode == 0: scan(); say(t('ok'), 'result-ok')
                else: busy(False); say((r.stdout.strip().split('\n')[0] if r is not None and r.stdout.strip() else '') or t('fail'), 'result-err')
                return False
            GLib.idle_add(done)
        threading.Thread(target=run, daemon=True).start()
    escape_closes(win, 11)
    leaving.set_code(11)
    win.show_all(); scan()
    leaving.run()
