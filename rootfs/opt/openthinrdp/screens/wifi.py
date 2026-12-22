# The Wi-Fi: the networks around, one chosen, its password, connect and see the result here.
# The texts on stdin, "key<TAB>text" per line (kiosk.sh, in the language of the device). wifi.sh (root, through
# sudo) scans and connects: the network is tried first and saved only when it joins; a wrong password leaves the
# Wi-Fi it had. Exit: 0 = a network joined here, 11 = closed without.
import threading, types
from gi.repository import Gtk, GLib
from . import leaving, page
from .icons import net_icon
from .leaving import leave, escape_closes
from .network import net_state, net_state_async, bars
from .sizes import dp, SW, SH
from .texts import stdin_texts
from .widgets import left_label, button, result_line
from .wifi_sh import wifi_scan, wifi_forget, wifi_connect, wifi_password_ok, wifi_forget_key

def wifi_show_state(w, t, st=None):
    """Where the device is now, on the line at the top (st: the answer of net_state(), read now when not given)."""
    k, ssid, lv, ip = st or net_state()
    w.sico.st['kind'], w.sico.st['bars'] = k, lv; w.sico.queue_draw()
    w.slab.set_text(t('status_wifi', ssid, ip or '-') if k == 'wifi' else t('status_wired', ip or '-') if k == 'wired' else t('status_none'))
    return True

def wifi_build(p, t, act):
    """The Wi-Fi page in the card: where the device is now, the networks around, the one chosen with its password, the
    result line and the buttons. act holds what the buttons run (scan, connect, forget), filled by the caller after
    this returns. Returns the widgets."""
    w = types.SimpleNamespace(); card = p.card
    card.set_size_request(dp(min(760, SW - 40)), dp(min(660, SH - 40))); card.set_spacing(dp(12))
    if p.splash: p.mid.remove(p.splash)
    card.pack_start(left_label(t('heading'), 'heading'), False, False, 0)
    srow = Gtk.Box(spacing=dp(10)); w.sico = net_icon((0.15, 0.39, 0.92)); w.slab = left_label('', 'text', 80)
    srow.pack_start(w.sico, False, False, 0); srow.pack_start(w.slab, True, True, 0); card.pack_start(srow, False, False, 0)
    wifi_show_state(w, t)
    GLib.timeout_add_seconds(4, lambda: net_state_async(lambda st: wifi_show_state(w, t, st)))
    hrow = Gtk.Box(spacing=dp(10)); hrow.pack_start(left_label(t('list'), 'field'), True, True, 0)
    w.brf = button(t('refresh'), 'secondary', lambda *_: act['scan']()); hrow.pack_end(w.brf, False, False, 0)
    card.pack_start(hrow, False, False, 0)
    w.lb = Gtk.ListBox(); w.lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
    sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.add(w.lb)
    sc.set_min_content_height(200); card.pack_start(sc, True, True, 0)
    w.sel = left_label(t('choose'), 'text', 80); card.pack_start(w.sel, False, False, 0)
    w.prow = Gtk.Box(spacing=dp(10))
    w.ep = Gtk.Entry(placeholder_text=t('password'), visibility=False); w.ep.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    w.cshow = Gtk.CheckButton(label=t('show')); w.cshow.connect('toggled', lambda c: w.ep.set_visibility(c.get_active()))
    w.prow.pack_start(w.ep, True, True, 0); w.prow.pack_start(w.cshow, False, False, 0); card.pack_start(w.prow, False, False, 0)
    # (asks for no width of its own: a long result wraps at the width of the card instead of widening it)
    w.res = left_label('', 'text', 1); card.pack_start(w.res, False, False, 0)
    bar = Gtk.Box(spacing=dp(10))
    w.bcn = button(t('connect'), 'primary', lambda *_: act['connect']()); w.bcl = button(t('close'), 'secondary', lambda *_: leave(leaving.code()))
    # Forget: only a network the device keeps by itself (added here); the ones of the settings change there
    w.bfg = button(t('forget'), 'secondary', lambda *_: act['forget']()); w.bfg.set_no_show_all(True)
    bar.pack_start(w.bfg, False, False, 0)
    bar.pack_end(w.bcn, False, False, 0); bar.pack_end(w.bcl, False, False, 0); card.pack_start(bar, False, False, 0)
    return w

def wifi_say(w, text, cls):
    """The text on the result line, in the style of cls (result-ok, result-err, result-busy or text)."""
    result_line(w.res, text, cls)

def wifi_busy(w, state, on):
    """While wifi.sh works nothing on the page can be touched."""
    state['busy'] = on
    for x in (w.brf, w.bcn, w.bcl, w.bfg, w.lb, w.ep, w.cshow): x.set_sensitive(not on)

def wifi_pick(w, state, t, row):
    """A network chosen in the list: what can be done with it (join with a password, only forget, nothing)."""
    if row is None: return
    n = row.net
    # a password typed is for the network it was typed for (the same one marked again after a search keeps it)
    if state['net'] is None or state['net']['ssid'] != n['ssid']: w.ep.set_text('')
    state['net'] = n
    w.bfg.set_visible(state['known'].get(n['ssid']) == 'personal')
    if n.get('away'):
        # a saved network not around now: nothing to join, it can only be forgotten
        w.sel.set_text(t('chosen', n['ssid']) + '  —  ' + t('away')); w.prow.set_sensitive(False); w.bcn.set_sensitive(False)
    elif n['sec'] == 'psk':
        w.sel.set_text(t('chosen', n['ssid'])); w.prow.set_sensitive(True); w.bcn.set_sensitive(not state['busy']); w.ep.grab_focus()
    else:
        w.sel.set_text(t('chosen', n['ssid']) + '  —  ' + t('sec_' + n['sec'])); w.prow.set_sensitive(False); w.bcn.set_sensitive(False)

def wifi_row(n, kn, cur, t):
    """A row of the list: the signal, the name, and under it the security, whether the device knows it and whether it
    is the network in use."""
    row = Gtk.ListBoxRow(); row.net = n; box = Gtk.Box(spacing=dp(12)); box.get_style_context().add_class('wifirow')
    box.pack_start(net_icon((0.15, 0.39, 0.92), 'wifi', 0 if n.get('away') else bars(n['dbm'])), False, False, 0)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    nm = Gtk.Label(label=n['ssid'], xalign=0); nm.get_style_context().add_class('wifiname'); col.pack_start(nm, False, False, 0)
    k = kn.get(n['ssid'])
    meta = t('away') if n.get('away') else t('sec_' + n['sec'])
    meta += ('  ·  ' + t('known_' + k) if k else '') + ('  ·  ' + t('current') if n['ssid'] == cur else '')
    mt = Gtk.Label(label=meta, xalign=0); mt.get_style_context().add_class('wifimeta'); col.pack_start(mt, False, False, 0)
    box.pack_start(col, True, True, 0); row.add(box)
    return row

def wifi_fill(w, state, t, nets):
    """The list drawn from the networks found, the saved ones not around after them (they can be forgotten from
    anywhere), and the page free again. The network chosen stays chosen (Connect and Forget act on the one marked);
    without one, the network in use is marked."""
    for r in w.lb.get_children(): w.lb.remove(r)
    cur = state.get('cur', ''); kn = state['known']      # the network in use, read by the thread that searched
    want = state['net']['ssid'] if state['net'] else cur
    seen = {n['ssid'] for n in nets}
    nets = nets + [{'dbm': -100, 'sec': 'psk', 'ssid': s, 'away': True} for s in kn if s not in seen]
    for n in nets:
        row = wifi_row(n, kn, cur, t); w.lb.add(row)
        if n['ssid'] == want: w.lb.select_row(row)
    if state['net'] and not any(n['ssid'] == want for n in nets):
        # the one chosen is gone (not around and not saved): nothing chosen any more
        state['net'] = None; w.sel.set_text(t('choose')); w.bfg.hide(); w.prow.set_sensitive(False); w.ep.set_text('')
    w.lb.show_all()
    if state.pop('scan_error', False): wifi_say(w, t('error'), 'result-err')
    elif not nets: wifi_say(w, t('nonefound'), 'result-err')
    elif state.get('msg'): wifi_say(w, *state.pop('msg'))     # what was just done stays on the page after the new search
    elif w.res.get_text() == t('scanning'): wifi_say(w, '', 'text')
    wifi_busy(w, state, False)
    if state['net'] is None or state['net']['sec'] != 'psk': w.bcn.set_sensitive(False)

def wifi_forgotten(w, state, t, n, out, scan):
    """The answer of forget, on the page: the list searched again after one forgotten. False: an idle callback."""
    if out.split()[1:2] == ['forgotten']:
        state['msg'] = (t('forgotten', n['ssid']), 'result-ok'); leaving.set_code(0); w.bfg.hide(); state['net'] = None
        w.sel.set_text(t('choose')); w.ep.set_text(''); scan()
    else:
        wifi_say(w, t(wifi_forget_key(out)), 'result-err'); wifi_busy(w, state, False)
    return False

def wifi_done(w, state, t, T, out):
    """The answer of connect, on the page and in the exit code (0 once something was saved or joined)."""
    f = out.split()[1:] or ['timeout']; r = f[0]
    if r == 'ok':
        joined = t('ok', state['net']['ssid'], f[1] if len(f) > 1 else '-') + ('\n' + t('central') if 'central' in f else '')
        wifi_say(w, joined, 'result-ok'); leaving.set_code(0)
    elif r == 'added':
        # the list drawn again with the network now saved (and Forget for it), without a new search
        s = state['net']['ssid']; state['known'][s] = 'personal'
        state['msg'] = (t('added', s, f[1] if len(f) > 1 else '-'), 'result-ok'); leaving.set_code(0); wifi_fill(w, state, t, state.get('nets', []))
    elif r == 'noip':
        wifi_say(w, t('noip', state['net']['ssid']) + ('\n' + t('central') if 'central' in f else ''), 'result-err'); leaving.set_code(0)
    elif r == 'saveerror':
        wifi_say(w, t('saveerror', ' '.join(f[1:])), 'result-err')
    else:
        wifi_say(w, t(r, state['net']['ssid']) if '%s' in T.get(r, '') else t(r), 'result-err')
    wifi_busy(w, state, False); wifi_show_state(w, t)
    if r in ('wrongkey', 'invalid'): w.ep.select_region(0, -1); w.ep.grab_focus()

def run(A):
    p = page.build(A); win = p.win
    T = stdin_texts()
    t = lambda k, *a: (T.get(k, k) % a) if a else T.get(k, k)
    WIFI = ['sudo', '-n', '/opt/openthinrdp/wifi.sh']
    # the PIN of the settings as typed in the kiosk (empty without one): wifi.sh checks it again before it saves
    PIN = T.pop('pinvalue', '')
    act = {}
    w = wifi_build(p, t, act)
    state = {'busy': False, 'net': None, 'known': {}}
    def scan():
        wifi_busy(w, state, True); wifi_say(w, t('scanning'), 'result-busy')
        def run():
            nets, nowifi = wifi_scan(WIFI, state)
            state['cur'] = net_state()[1]
            if nowifi: GLib.idle_add(lambda: (wifi_say(w, t('scanfail' if nowifi == 'fail' else 'nowifi'), 'result-err'), wifi_busy(w, state, False)) and False)
            else: GLib.idle_add(lambda: wifi_fill(w, state, t, nets) and False)
        threading.Thread(target=run, daemon=True).start()
    def forget():
        n = state['net']
        if not n or state['known'].get(n['ssid']) != 'personal': return
        wifi_busy(w, state, True)
        def run():
            out = wifi_forget(WIFI, n['ssid'], PIN)
            GLib.idle_add(lambda: wifi_forgotten(w, state, t, n, out, scan))
        threading.Thread(target=run, daemon=True).start()
    def connect():
        n = state['net']
        if not n or n['sec'] != 'psk': wifi_say(w, t('choose'), 'result-err'); return
        pw = w.ep.get_text()
        if not wifi_password_ok(pw): wifi_say(w, t('invalid'), 'result-err'); w.ep.grab_focus(); return
        wifi_busy(w, state, True); wifi_say(w, t('step_stop', n['ssid']), 'result-busy')
        step = lambda s: GLib.idle_add(lambda: wifi_say(w, t('step_' + s, n['ssid']), 'result-busy') and False)
        def run():
            out = wifi_connect(WIFI, n['ssid'], pw, PIN, step)
            state['cur'] = net_state()[1]
            GLib.idle_add(lambda: wifi_done(w, state, t, T, out) and False)
        threading.Thread(target=run, daemon=True).start()
    act.update(scan=scan, connect=connect, forget=forget)
    w.lb.connect('row-selected', lambda _lb, row: wifi_pick(w, state, t, row))
    w.ep.connect('activate', lambda *_: connect())
    escape_closes(win, leaving.code, lambda: not state['busy'])
    leaving.set_code(11)
    win.show_all(); w.prow.set_sensitive(False); w.bcn.set_sensitive(False)
    scan()
    leaving.run()
