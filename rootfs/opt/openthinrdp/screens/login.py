# The sign-in screen: the card (user, password or PIN or badge, Sign in); around it login_corners.py.
import os, sys
from gi.repository import Gtk, GLib
from . import leaving, page
from .badge import badge_watch
from .icons import eye, reveal
from .leaving import leave
from .login_corners import login_corners
from .options import txt
from .pictures import picture
from .sizes import dp, SW
from .widgets import label

# the computer chosen on the card (several of them), read by kiosk.sh
HOST_FILE = '/run/openthinrdp/kiosk/kiosk.host'

def computer_choice(card, A):
    """Several computers (a workgroup with CONNECTIONS): which one, above the user. Returns (computers, list or None)."""
    eh = None
    hosts = [h for h in A.hosts.split('|') if h]
    if len(hosts) > 1:
        eh = Gtk.ComboBoxText()
        for h in hosts: eh.append(h, h)
        if not eh.set_active_id(A.host): eh.set_active(0)
        card.pack_start(eh, False, False, 0)
    return hosts, eh

def user_entry(A):
    eu = Gtk.Entry(placeholder_text=txt(A, 't_user')); eu.set_text(A.user)
    # the desktop of the station (--user-fixed, SIGNIN_DESKTOP=station): its user shown, never changed here
    if A.user_fixed:
        eu.set_editable(False); eu.set_can_focus(False); eu.get_style_context().add_class('readonly')
    return eu

def secret_entry(A):
    """The field of the password or the PIN, with the eye that shows it."""
    ep = Gtk.Entry(placeholder_text=txt(A, 't_password'), visibility=False)
    ep.set_input_purpose(Gtk.InputPurpose.PIN if A.signin in ('pin', 'badge-pin') else Gtk.InputPurpose.PASSWORD)
    ep.set_icon_from_pixbuf(Gtk.EntryIconPosition.SECONDARY, eye(False))
    ep.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, txt(A, 't_show'))
    ep.connect('icon-press', reveal)
    return ep

def add_other_way(card, A):
    # --t-other (SIGNIN_PASSWORD): the other way of signing in, the Windows password instead of the PIN or the badge, or back
    if A.t_other:
        bo = Gtk.Button(label=A.t_other); bo.get_style_context().add_class('other'); bo.set_can_focus(False)
        bo.connect('clicked', lambda *_: leave(11, ''))
        card.pack_start(bo, False, False, 0)

def save_computer(name):
    """Written through a temporary name and renamed: kiosk.sh never reads half a name."""
    with open(HOST_FILE + '.new', 'w') as f: f.write(name)
    os.replace(HOST_FILE + '.new', HOST_FILE)

def sender(eu, hosts, eh, say_problem, t_baduser, t_hosterror):
    """send(secret): the sign-in as the screen's answer (exit 10), or what stops it said on the card."""
    def send(secret):
        user = eu.get_text().strip()
        # kiosk.sh takes the user as what comes before the first | : a | in the name would move its rest into the password
        if '|' in user or any(ord(ch) < 32 or ord(ch) == 127 for ch in user):
            say_problem(t_baduser); eu.grab_focus(); return
        if len(hosts) > 1:
            try:
                save_computer(eh.get_active_id() or hosts[0])
            except OSError as e:
                print('ui.py: cannot save the choice of the computer: %s' % e, file=sys.stderr, flush=True)
                say_problem(t_hosterror); return
        leave(10, user + "|" + secret + "|")   # trailing | as the yad form: kiosk.sh strips it
    return send

def login_card(A, p):
    """The card: heading, computer, user, password; the note of the badge and the other way of signing in."""
    card, splash = p.card, p.splash
    card.set_size_request(dp(min(400, SW - 40)), dp(-1))
    # the logo in the card only when the background picture is not shown above it: the same mark twice looks odd
    lg = picture(A.logo, 240, 90) if A.logo and not splash else None
    if lg: lg.set_margin_bottom(dp(4)); card.pack_start(lg, False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 4)
    hosts, eh = computer_choice(card, A)
    eu, ep = user_entry(A), secret_entry(A)
    # a badge (--signin badge or badge-pin, kiosk-signin.sh): no field for it, the reader is the device's own (lib/badge.py
    # writes the number into --badge-file). badge: the badge signs in; badge-pin: the badge, then the PIN in the field.
    # The user only on the desktop of the station (shown, fixed): on a personal desktop the badge says who
    badge = A.signin in ('badge', 'badge-pin')
    if badge: txt(A, 't_badgepin')      # used later from a callback: a missing one is an argument error now
    if A.user_fixed or not badge: card.pack_start(eu, False, False, 0)
    badge_label = label(txt(A, 't_badge'), 'note', chars=46) if badge else None
    if badge_label: card.pack_start(badge_label, False, False, 2)
    card.pack_start(ep, False, False, 0)
    bs = Gtk.Button(label=txt(A, 't_signin')); bs.get_style_context().add_class('signin'); bs.set_margin_top(dp(6))
    card.pack_start(bs, False, False, 0)
    if badge:
        ep.set_no_show_all(True); bs.set_no_show_all(True)
    add_other_way(card, A)
    if A.note: card.pack_start(label(A.note, 'note', chars=46), False, False, 2)
    # what stops a sign-in (a user name kiosk.sh could not read, the computer's choice not saved): said on the card
    t_baduser, t_hosterror = txt(A, 't_baduser'), txt(A, 't_hosterror')
    problem = label('', 'result-err', chars=46); problem.set_no_show_all(True); card.pack_start(problem, False, False, 2)
    def say_problem(text):
        problem.set_text(text); problem.show()
    send = sender(eu, hosts, eh, say_problem, t_baduser, t_hosterror)

    def sign_in(*_):
        code = badge_code()
        if badge and not code:
            return
        if ep.get_text():
            # badge-pin: one secret, the badge and the PIN with a + between (signin-key.sh reads one line)
            send(code + '+' + ep.get_text() if badge else ep.get_text())
        else:
            ep.grab_focus()
    badge_code = badge_watch(A, send, badge_label, ep, bs) if badge else lambda: ''
    bs.connect('clicked', sign_in); ep.connect('activate', sign_in); eu.connect('activate', lambda *_: ep.grab_focus())
    return eu, ep

def run(A):
    p = page.build(A); win = p.win
    eu, ep = login_card(A, p)
    pop = login_corners(A, p.ov)
    win.show_all()
    # the PIN or the password when the user is there (or fixed); a badge needs no focus: its reader is the device's own
    if A.signin not in ('badge', 'badge-pin'): (ep if A.user or A.user_fixed else eu).grab_focus()
    eu.select_region(0, 0)
    if A.open_power: GLib.timeout_add(300, lambda: pop.popup() and False)
    leaving.run()
