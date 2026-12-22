# ui.py form: the settings of the device, sections on the left, every field with its hint.
# On stdin, one line per section and per field, tab separated:
#   S  title
#   F  KEY  type  label  value  choices  hint        type: text, password, choice (choices "value=label|..."), tz, ro
#   A  ACTION  label  KEYS  working                   a button that runs ACTION (only those of ACTIONS) with the values
#                                                     of KEYS (comma separated) on its standard input, its answer under it
#   P  PIN                                            the PIN of the settings as typed (empty without one): the actions
#                                                     get it as SETTINGS_PIN and check it again; never saved
# Save prints KEY=value for every field but ro, in their order. --small = a status line under the heading.
# Exit codes of the admin screens: 0 = save / OK, 11 = close / cancel, 12 = terminal. Anything else (a Python error)
# makes kiosk.sh fall back to its yad dialogs: the settings are also how a device in trouble is put right.
import subprocess, sys, threading
from gi.repository import Gtk, GLib
from . import leaving, page
from .leaving import leave, escape_closes
from .options import txt
from .sizes import dp, SW, SH
from .widgets import left_label, button

# the actions a button of the settings may run: fixed here, never taken from the input
ACTIONS = {'share-test': ['sudo', '-n', '/opt/openthinrdp/share-test.sh']}

def tz_list():
    # UTC and every zone of tzdata (zone1970.tab, the list timedatectl shows), sorted
    zs = set(['UTC'])
    try:
        with open('/usr/share/zoneinfo/zone1970.tab', encoding='utf-8') as f:
            for l in f:
                p = l.split('\t')
                if len(p) > 2 and not l.startswith('#'): zs.add(p[2].strip())
    except OSError:
        pass
    return sorted(zs)

def field_value(typ, w):
    return (w.get_active_id() or '') if typ == 'choice' else w.get_child().get_text() if typ in ('tz', 'combo') else w.get_text()

def form_widget(typ, val, ch):
    """The widget of one field: a list (choice), a time zone or free text with suggestions (tz, combo), or an entry."""
    if typ == 'choice':
        w = Gtk.ComboBoxText()
        for c in ch.split('|'):
            v, _, t = c.partition('='); w.append(v, t or v)
        # A stored value the list does not know (a language of a newer version, a mode this build does not offer) is
        # added as it is and stays selected: selecting the first entry instead would show the dialog with a value the
        # device does not have, and Save would write it back, so the setting changed without anybody touching it. An
        # empty value is the list's first entry.
        if not w.set_active_id(val):
            if val:
                w.append(val, val)
                w.set_active_id(val)
            else: w.set_active(0)
    elif typ in ('tz', 'combo'):
        # the time zones of tzdata in a list, with a search while typing ("rome" finds Europe/Rome); combo: free text
        # with suggestions (the PCs found on the network)
        w = Gtk.ComboBoxText.new_with_entry()
        zones = tz_list() if typ == 'tz' else [c for c in ch.split('|') if c]
        for z in zones: w.append(z, z)
        w.get_child().set_text(val)
        store = Gtk.ListStore(str)
        for z in zones: store.append([z])
        comp = Gtk.EntryCompletion(model=store, text_column=0, minimum_key_length=2)
        comp.set_match_func(lambda c, k, it, _: k.lower() in c.get_model()[it][0].lower(), None)
        w.get_child().set_completion(comp)
    else:
        w = Gtk.Entry(); w.set_text(val)
        if typ == 'password':
            w.set_visibility(False); w.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        if typ == 'ro':
            w.set_editable(False); w.set_can_focus(False); w.get_style_context().add_class('readonly')
    w.set_hexpand(True); w.set_valign(Gtk.Align.CENTER)
    return w

def form_row(A, grid, row, typ, lab, w, hint):
    """A field in the grid of its section: the label, the widget (a password with Show next to it, so what was typed
    can be read before Save: the field starts empty, the password saved is never put back in it) and the hint under
    it. Returns the next free row."""
    fl = Gtk.Label(label=lab, xalign=0); fl.get_style_context().add_class('field'); fl.set_size_request(dp(230), dp(-1))
    fl.set_line_wrap(True); fl.set_max_width_chars(28); fl.set_margin_top(dp(10))
    w.set_margin_top(dp(10))
    cell = w
    if typ == 'password':
        cell = Gtk.Box(spacing=dp(10)); cell.set_hexpand(True); cell.pack_start(w, True, True, 0)
        cs = Gtk.CheckButton(label=txt(A, 't_show')); cs.set_valign(Gtk.Align.CENTER); cs.set_margin_top(dp(10))
        cs.connect('toggled', lambda c, e=w: e.set_visibility(c.get_active())); cell.pack_start(cs, False, False, 0)
    grid.attach(fl, 0, row, 1, 1); grid.attach(cell, 1, row, 1, 1); row += 1
    if hint:
        grid.attach(left_label(hint, 'hint', 72), 1, row, 1, 1); row += 1
    return row

def form_action(grid, row, p, fields, pin):
    """A button that runs one of ACTIONS with the values of some fields. It runs in a thread, the form stays usable;
    the answer replaces the text under the button while it works. pin is a list, read when the button is pressed (the
    P line may come after the action). Returns the next free row."""
    act, lab, keys, working = p[1:5]
    ab = Gtk.Button(label=lab); ab.get_style_context().add_class('secondary'); ab.set_halign(Gtk.Align.START)
    ab.set_margin_top(dp(10)); al = left_label('', 'hint', 72)
    def run_action(b, act=act, keys=keys.split(','), working=working, al=al):
        vals = {k: field_value(t, w) for k, t, w in fields}
        stdin = ''.join('%s=%s\n' % (k, vals.get(k, '').replace('\n', ' ')) for k in keys)
        if pin[0]: stdin += 'SETTINGS_PIN=%s\n' % pin[0]
        b.set_sensitive(False); al.set_text(working)
        def work():
            try:
                r = subprocess.run(ACTIONS[act], input=stdin, capture_output=True, text=True, timeout=60)
                out = (r.stdout.strip() or r.stderr.strip()).split('\n')[-1]
            except Exception as e:
                out = str(e)
            def done():
                al.set_text(out); b.set_sensitive(True); return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()
    ab.connect('clicked', run_action)
    grid.attach(ab, 1, row, 1, 1); row += 1
    grid.attach(al, 1, row, 1, 1); row += 1
    return row

def form_pages(A, stack):
    """Reads the description of the form on stdin and fills the stack with one page per section. Returns the fields
    (key, type, widget) of the editable ones."""
    fields, grid, row, n, pin = [], None, 0, 0, ['']
    for line in sys.stdin.read().split('\n'):
        p = line.split('\t')
        if p[0] == 'P' and len(p) > 1:
            pin[0] = p[1]
        elif p[0] == 'S' and len(p) > 1:
            grid = Gtk.Grid(column_spacing=dp(22), row_spacing=dp(4)); grid.set_margin_start(dp(22)); grid.set_margin_end(dp(14))
            grid.set_margin_top(dp(4)); grid.set_margin_bottom(dp(10)); row = 0; n += 1
            sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.add(grid)
            stack.add_titled(sc, 'page%d' % n, p[1])
        elif p[0] == 'F' and grid is not None:
            key, typ, lab, val, ch, hint = (p[1:] + [''] * 6)[:6]
            w = form_widget(typ, val, ch)
            row = form_row(A, grid, row, typ, lab, w, hint)
            if typ != 'ro': fields.append((key, typ, w))
        elif p[0] == 'A' and grid is not None and len(p) > 4 and p[1] in ACTIONS:
            row = form_action(grid, row, p, fields, pin)
    return fields

def form_buttons(A, save):
    """The bar under the pages: Terminal, the extra buttons (--button LABEL:CODE, the code they end with: the Wi-Fi
    page uses 13), Close and Save."""
    bar = Gtk.Box(spacing=dp(10)); bar.set_margin_top(dp(4))
    if A.t_terminal: bar.pack_start(button(A.t_terminal, 'secondary', lambda *_: leave(12)), False, False, 0)
    for b in A.button:
        lbl, _, c = b.rpartition(':')
        if lbl and c.isdigit(): bar.pack_start(button(lbl, 'secondary', lambda *_, c=int(c): leave(c)), False, False, 0)
    bs = button(txt(A, 't_save'), 'primary', save); bc = button(txt(A, 't_close'), 'secondary', lambda *_: leave(11))
    bar.pack_end(bs, False, False, 0); bar.pack_end(bc, False, False, 0)
    return bar

def run(A):
    p = page.build(A); win, mid, card, splash = p.win, p.mid, p.card, p.splash
    if splash: mid.remove(splash)      # the card takes the screen: no background picture above it
    card.set_size_request(dp(min(1060, SW - 40)), dp(min(720, SH - 40))); card.set_spacing(dp(14))
    card.pack_start(left_label(A.heading, 'heading'), False, False, 0)
    if A.small: card.pack_start(left_label(A.small.replace('\\n', '\n'), 'small', 140), False, False, 0)
    stack = Gtk.Stack(); stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
    side = Gtk.StackSidebar(); side.set_stack(stack); side.set_size_request(dp(210), dp(-1))
    fields = form_pages(A, stack)
    body = Gtk.Box(spacing=dp(0)); body.pack_start(side, False, False, 0); body.pack_start(stack, True, True, 0)
    card.pack_start(body, True, True, 0)
    def save(*_):
        out = []
        for key, typ, w in fields:
            v = field_value(typ, w)
            out.append('%s=%s' % (key, v.replace('\n', ' ')))
        leave(0, '\n'.join(out))
    card.pack_start(form_buttons(A, save), False, False, 0)
    escape_closes(win, 11)
    leaving.set_code(11)
    win.show_all()
    if A.open_power and A.open_power.isdigit():           # tests: show that section (for a screenshot)
        stack.set_visible_child_name('page' + A.open_power)
    leaving.run()
