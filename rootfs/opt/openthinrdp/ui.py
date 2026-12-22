#!/usr/bin/python3
# OpenThinRDP screens for the user, all on the background of the site (gradient BG_TOP/BG_BOTTOM, the background
# picture above a white card). Started by kiosk.sh (and schedule.sh, browser.sh), which handle what follows.
#
#   ui.py login ...      sign-in screen: card with user, password, Sign in; clock and date top left, information and
#                        settings top right (with the network, --t-net), power (restart, shut down) bottom right, web
#                        button and device bottom left.
#                        Exit: 10 = sign in ("user|password|" on stdout), 3 = settings, 4 = diagnostics, 8 = the network
#                        (Wi-Fi page), 9 = the screens page (--t-screens), 5 = shut down, 6 = restart, 7 = web button,
#                        11 = the other way of signing in (--t-other). "--class=OtrLogin" stays on the
#                        command line: kiosk.sh
#                        closes it with pkill -f -- '--class=OtrLogin'.
#   ui.py message ...    a message: icon, heading, text, buttons (--button LABEL:CODE, in this order; --primary CODE
#                        is drawn as the main one, --default CODE has the focus, so Enter presses it).
#                        --image PATH: a picture beside the text (the QR code of the help to connect), --note its
#                        caption; the text is then a list of steps, left aligned.
#                        --timeout N: closes after N seconds with code 70 (a bar shows the time left).
#                        --progress: reads the yad progress protocol on stdin (a number = percent, "# text" = text)
#                        and ends with code 0 at the end of the input.
#                        --update: progress of the software update that is installing; ends when it is over.
#   ui.py toast ...      small notice in the top right corner with the progress of the software update; ends with it.
#                        --while-file PATH: a plain notice (no bar, warning icon) that stays while PATH exists
#                        (remote-screen.sh: "Remote assistance active"), with a blue frame around every screen that
#                        stays as long; --t-hide LABEL: a button that hides the notice, the frame stays.
#   ui.py ask ...        a question in a small window at the top, above whatever is on the screen (the remote desktop
#                        too): --heading, --text, --button LABEL:CODE, --primary CODE, --timeout N (70 when it runs out).
#                        With the mouse or the touch screen only: the session keeps the keyboard.
#   ui.py form ...       the settings of the device: sections on the left, every field with its hint (spec on stdin,
#                        see below). Exit: 0 = save (KEY=value lines on stdout), 11 = close, 12 = terminal.
#   ui.py pin ...        the settings PIN: 0 = OK (the PIN on stdout), 11 = cancel.
#   ui.py text ...       a text read from stdin as it arrives (diagnostics, the changes of an update), with Close (--t-close,
#                        code 0), more buttons (--button LABEL:CODE, --primary CODE has the focus) and --timeout N (70).
#   ui.py wifi ...       the Wi-Fi: networks around, one chosen, its password, connect and the result here (wifi.sh).
#                        Texts on stdin ("key<TAB>text"). Exit: 0 = a network joined, 11 = closed.
#   ui.py corner ...     the corner of the USB devices above the session (kiosk-usb.sh): --small notices for a few
#                        seconds, --text a tab that opens on "eject". Exit: 0 = pressed, 1 = the notice closed by itself.
#   ui.py screens ...    the main screen and the order of the screens (--screens, --primary, --default). Exit: 0 =
#                        saved ("main|order" on stdout), 11 = cancel.
#   ui.py bt ...         the Bluetooth page: devices around, pair, remove (bt.sh). Texts on stdin. Exit: 11 = closed.
#   ui.py region ...     the language and the keyboard at the first start: two lists and a field to try the keyboard.
#                        The languages and keyboards on stdin (see there), --lang and --kbd the ones to begin with.
#                        Exit: 0 = Next ("language keyboard" on stdout).
#   Any other mode, or a text argument that a screen needs and is missing: exit 2 (an argument error). An error of the
#   program before its screen runs: 125. --timeout N (decimals allowed) is read the same way in every screen.
import argparse, locale, math, os, re, select, subprocess, sys, threading, time, types
# An error of this program before its screen runs ends it with 125: kiosk.sh tells a screen that failed from a
# choice by that code (1, the code of an uncaught error, is also the code of many buttons). An error in a callback of a
# screen already running is printed and the screen goes on.
def failed(t, v, tb):
    sys.__excepthook__(t, v, tb)
    g = sys.modules.get('gi.repository.Gtk')
    try:
        if g is not None and g.main_level() > 0:
            return
    except Exception:
        pass
    sys.stderr.flush(); os._exit(125)
sys.excepthook = failed
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib

args = sys.argv[1:]
explicit = bool(args) and not args[0].startswith('-')      # the mode is the first argument, else it is the sign-in
MODE = args[0] if explicit else 'login'
ap = argparse.ArgumentParser()
for a in ('class', 'title', 'heading', 'text', 'small', 'info', 'note', 'user', 'logo', 'splash', 'top', 'bottom',
          'web', 'icon', 'timeout', 'primary', 'default', 'lang',
          't-user', 't-password', 't-signin', 't-shutdown', 't-restart', 't-settings', 't-diag', 't-power',
          't-save', 't-close', 't-terminal', 't-net', 't-hide', 't-show', 'hosts', 'host', 'image',
          't-screens', 'screens', 't-main', 't-order', 't-auto', 'above',
          'signin', 't-badge', 't-badgepin', 'badge-file', 'badge-wait', 't-other', 't-baduser', 't-hosterror',
          'open-power', 'kbd'):     # open-power: tests only, the power menu open (for a screenshot)
    ap.add_argument('--' + a, default='')
ap.add_argument('--button', action='append', default=[])
ap.add_argument('--user-fixed', action='store_true')
ap.add_argument('--progress', action='store_true')
ap.add_argument('--update', action='store_true')
ap.add_argument('--while-file', default='')
A = ap.parse_args(args[1:] if explicit else args)
if MODE not in ('login', 'message', 'toast', 'corner', 'ask', 'form', 'pin', 'text', 'wifi', 'bt', 'screens', 'region'):
    ap.error('unknown mode ' + MODE)      # exit 2: an argument error, not a choice of the user

# A text of the screen that the caller passes (--t-save and so on): no English fallback, a missing one is an error
# (exit 2, as every other wrong argument), so the language of the kiosk always decides what the person reads
def txt(name):
    v = getattr(A, name)
    if not v:
        ap.error('missing --' + name.replace('_', '-'))
    return v

# --timeout N seconds, decimals allowed; what is not a number (or is negative or infinite) counts as 5, in every screen
def timeout_seconds(v):
    if not v:
        return 0.0
    try:
        t = float(v)
    except ValueError:
        return 5.0
    return t if math.isfinite(t) and t >= 0 else 5.0
TIMEOUT = timeout_seconds(A.timeout)
if A.timeout:
    A.timeout = str(TIMEOUT)
try:
    locale.setlocale(locale.LC_ALL, "")      # for GTK; the day and month names do not use it (today())
except locale.Error:
    pass

PROGRESS_FILE = '/run/openthinrdp-update-progress'   # "percent version", written by auto-update.sh and install.sh
ACCENT = '#2563eb'

# Scale of these screens (DISPLAY_SCALE), in percent from kiosk.sh (OTR_UI_SCALE). Every size here is written for
# 100%: the pixels of the CSS, spacing, margins, fixed sizes, icons and pictures go through dp(), and SW/SH are the
# screen in those units. GTK alone scales only by whole numbers (GDK_SCALE), and its pixel font sizes ignore the DPI.
try:
    K = max(1.0, min(3.0, float(os.environ.get('OTR_UI_SCALE') or 100) / 100))
except ValueError:
    K = 1.0

def dp(n):
    return n if n < 0 else int(round(n * K))

def rgb(h, default):
    c = Gdk.RGBA()
    return c if c.parse(h or default) else (c.parse(default) and c)

CSS = b"""
.card { background: #ffffff; border-radius: 16px; padding: 30px 34px 26px 34px; }
.heading { color: #1f2937; font-size: 17px; font-weight: bold; }
.text { color: #374151; font-size: 14px; }
.small, .note { color: #64748b; font-size: 12px; }
.card entry { min-height: 40px; font-size: 15px; border-radius: 8px; border: 1px solid #cbd5e1; background: #f8fafc;
              color: #111827; padding: 0 10px; box-shadow: none; }
.card entry:focus { border-color: #2563eb; background: #ffffff; }
.signin, .primary { background: #2563eb; color: #ffffff; font-size: 15px; font-weight: bold; min-height: 42px;
          border-radius: 8px; border: none; box-shadow: none; background-image: none; text-shadow: none; padding: 0 18px; }
.signin:hover, .primary:hover { background: #1d4ed8; }
.secondary { background: #eef2f7; color: #1f2937; font-size: 15px; min-height: 42px; border-radius: 8px; border: none;
             box-shadow: none; background-image: none; text-shadow: none; padding: 0 18px; }
.secondary:hover { background: #e2e8f0; }
.primary:focus, .secondary:focus { outline-color: #93c5fd; }
/* a button that cannot be pressed now looks so */
.signin:disabled, .primary:disabled { background: #a5bff5; color: #eef2ff; }
.secondary:disabled { background: #f3f5f8; color: #9ca3af; }
progressbar trough { min-height: 8px; border-radius: 4px; background: #e5e7eb; border: none; }
progressbar progress { min-height: 8px; border-radius: 4px; background: #2563eb; border: none; }
.corner { background: rgba(255,255,255,0.10); border-radius: 22px; border: none; box-shadow: none; background-image: none;
          min-width: 44px; min-height: 44px; padding: 0; }
.corner:hover { background: rgba(255,255,255,0.22); }
.webbtn { background: rgba(255,255,255,0.10); color: #ffffff; border-radius: 22px; border: none; box-shadow: none;
          background-image: none; min-height: 44px; padding: 0 18px; font-size: 14px; text-shadow: none; }
.webbtn:hover { background: rgba(255,255,255,0.22); }
.other { background: transparent; color: #2563eb; border: none; box-shadow: none; background-image: none; text-shadow: none;
         font-size: 13px; min-height: 30px; }
.other:hover { text-decoration: underline; background: transparent; }
.clock { color: #ffffff; font-size: 34px; font-weight: 300; }
.date, .device { color: rgba(255,255,255,0.75); font-size: 13px; }
popover { background: #ffffff; border-radius: 10px; }
popover button { background: transparent; border: none; box-shadow: none; background-image: none; color: #111827;
                 font-size: 14px; min-height: 38px; padding: 0 18px; }
popover button:hover { background: #eef2f7; }
.toast { background: #ffffff; border-radius: 12px; padding: 14px 18px; }
.card combobox button { min-height: 40px; font-size: 15px; border-radius: 8px; border: 1px solid #cbd5e1; background: #f8fafc;
                        background-image: none; box-shadow: none; color: #111827; padding: 0 10px; text-shadow: none; }
.card combobox button:focus { border-color: #2563eb; }
.field { color: #1f2937; font-size: 14px; font-weight: bold; }
.hint { color: #64748b; font-size: 12px; }
.card entry.readonly { background: #f1f5f9; color: #475569; }
stacksidebar { border-right: 1px solid #e5e7eb; }
stacksidebar list { background: transparent; }
stacksidebar separator { min-height: 0; background: transparent; }
stacksidebar row { padding: 11px 16px; border-radius: 8px; margin: 0 10px 2px 0; color: #1f2937; font-size: 14px; }
stacksidebar row:selected { background: #dbeafe; color: #1d4ed8; }
stacksidebar row:hover:not(:selected) { background: #f1f5f9; }
.mono { font-family: Monospace; font-size: 13px; color: #111827; }
.netpill { background: rgba(255,255,255,0.10); color: #ffffff; border-radius: 22px; border: none; box-shadow: none;
           background-image: none; min-height: 44px; padding: 0 16px; font-size: 14px; text-shadow: none; }
.netpill:hover { background: rgba(255,255,255,0.22); }
.netpill.down { background: rgba(220,38,38,0.85); }
/* the corner of the USB devices: the notice as a blue card on two lines (what happened, and under it the device), the
   removal as a thin blue tab on the edge of the screen that opens on "eject + remove" under the pointer; in the font of
   the kiosk. Each window is cut to its shape (no compositor: no see-through corners otherwise) */
window.cornerwin { background-color: #2563eb; }
.cornerhead { color: #ffffff; font-size: 13px; font-weight: bold; }
.cornerdetail { color: #dbeafe; font-size: 12px; }
.ejecttab { background: #2563eb; border: none; border-radius: 0; box-shadow: none; background-image: none;
            min-height: 0; padding: 0 12px 0 10px; color: #ffffff; font-size: 12px; text-shadow: none; }
.ejecttab:hover { background: #1d4ed8; }
/* square: without a compositor a window has no see-through corners */
.screennum { color: #ffffff; background: #2563eb; font-size: 120px; font-weight: bold; }
.wifirow { padding: 10px 12px; border-radius: 8px; }
.wifiname { color: #111827; font-size: 15px; }
.wifimeta { color: #64748b; font-size: 12px; }
row:selected .wifimeta, row:selected .wifiname { color: #ffffff; }
.result-ok { color: #15803d; font-size: 14px; font-weight: bold; }
.result-err { color: #b91c1c; font-size: 14px; font-weight: bold; }
.result-busy { color: #1d4ed8; font-size: 14px; }
"""

# icons drawn here: the image has no icon theme. White on the background, coloured in a card.
COLORS = {'info': (0.15, 0.39, 0.92), 'ok': (0.09, 0.64, 0.29), 'warn': (0.85, 0.47, 0.02),
          'error': (0.86, 0.15, 0.15), 'power': (0.15, 0.39, 0.92), 'busy': (0.15, 0.39, 0.92),
          'update': (0.15, 0.39, 0.92)}

def icon(kind, size=22, color=None, alpha=0.92):
    if color is None: color = FG     # on the background: white, dark on light background colours
    size = dp(size)
    d = Gtk.DrawingArea(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER); d.set_size_request(size, size)
    state = {'a': 0.0}
    def draw(w, cr):
        s = size; c = s / 2; r, g, b = color
        cr.set_source_rgba(r, g, b, alpha); cr.set_line_width(max(2.0, s / 11)); cr.set_line_cap(1)
        if kind == 'power':
            cr.arc(c, c + s * 0.04, s * 0.36, -math.pi / 2 + 0.75, 3 * math.pi / 2 - 0.75); cr.stroke()
            cr.move_to(c, s * 0.09); cr.line_to(c, c + s * 0.04); cr.stroke()
        elif kind in ('info', 'error', 'warn'):
            cr.arc(c, c, s * 0.42, 0, 2 * math.pi); cr.stroke()
            if kind == 'info':
                cr.arc(c, s * 0.30, s * 0.06, 0, 2 * math.pi); cr.fill()
                cr.move_to(c, s * 0.44); cr.line_to(c, s * 0.74); cr.stroke()
            else:
                cr.move_to(c, s * 0.26); cr.line_to(c, s * 0.58); cr.stroke()
                cr.arc(c, s * 0.72, s * 0.06, 0, 2 * math.pi); cr.fill()
        elif kind == 'ok':
            cr.arc(c, c, s * 0.42, 0, 2 * math.pi); cr.stroke()
            cr.move_to(s * 0.30, s * 0.52); cr.line_to(s * 0.45, s * 0.66); cr.line_to(s * 0.71, s * 0.37); cr.stroke()
        elif kind in ('busy', 'update'):
            cr.set_source_rgba(r, g, b, 0.18); cr.arc(c, c, s * 0.40, 0, 2 * math.pi); cr.stroke()
            cr.set_source_rgba(r, g, b, alpha); cr.arc(c, c, s * 0.40, state['a'], state['a'] + 1.6); cr.stroke()
        elif kind == 'globe':
            R = s * 0.42
            cr.arc(c, c, R, 0, 2 * math.pi); cr.stroke()
            cr.save(); cr.translate(c, c); cr.scale(0.45, 1); cr.arc(0, 0, R, 0, 2 * math.pi); cr.restore(); cr.stroke()
            cr.move_to(c - R, c); cr.line_to(c + R, c); cr.stroke()
            for y in (-0.5, 0.5):
                w = R * math.sqrt(1 - y * y); cr.move_to(c - w, c + y * R); cr.line_to(c + w, c + y * R); cr.stroke()
        elif kind == 'screens':
            # two monitors side by side, the left one in front
            cr.set_line_width(max(1.6, s / 14))
            cr.rectangle(s * 0.36, s * 0.16, s * 0.56, s * 0.40); cr.stroke()
            cr.rectangle(s * 0.08, s * 0.34, s * 0.56, s * 0.40); cr.stroke()
            cr.move_to(s * 0.36, s * 0.74); cr.line_to(s * 0.36, s * 0.86); cr.stroke()
            cr.move_to(s * 0.22, s * 0.86); cr.line_to(s * 0.50, s * 0.86); cr.stroke()
        elif kind == 'eject':
            cr.move_to(c, s * 0.18); cr.line_to(s * 0.82, s * 0.58); cr.line_to(s * 0.18, s * 0.58); cr.close_path(); cr.fill()
            cr.rectangle(s * 0.18, s * 0.68, s * 0.64, s * 0.12); cr.fill()
        elif kind == 'usb':
            # the USB trident: the stem with its arrow, a round branch on the left, a square one on the right
            cr.set_line_width(max(1.4, s / 11)); cr.set_line_join(1)
            cr.move_to(c, s * 0.90); cr.line_to(c, s * 0.14); cr.stroke()
            cr.move_to(c - s * 0.12, s * 0.26); cr.line_to(c, s * 0.10); cr.line_to(c + s * 0.12, s * 0.26); cr.stroke()
            cr.move_to(c, s * 0.62); cr.line_to(s * 0.26, s * 0.48); cr.line_to(s * 0.26, s * 0.36); cr.stroke()
            cr.arc(s * 0.26, s * 0.32, s * 0.07, 0, 2 * math.pi); cr.fill()
            cr.move_to(c, s * 0.52); cr.line_to(s * 0.74, s * 0.40); cr.line_to(s * 0.74, s * 0.30); cr.stroke()
            cr.rectangle(s * 0.67, s * 0.20, s * 0.14, s * 0.12); cr.fill()
            cr.arc(c, s * 0.88, s * 0.09, 0, 2 * math.pi); cr.fill()
        elif kind == 'gear':
            for i in range(8):
                cr.save(); cr.translate(c, c); cr.rotate(i * math.pi / 4); cr.rectangle(-2, -s * 0.47, 4, s * 0.2)
                cr.fill(); cr.restore()
            cr.arc(c, c, s * 0.30, 0, 2 * math.pi); cr.stroke()
            cr.arc(c, c, s * 0.11, 0, 2 * math.pi); cr.stroke()
    d.connect('draw', draw)
    if kind in ('busy', 'update'):
        def spin():
            state['a'] = (state['a'] + 0.25) % (2 * math.pi); d.queue_draw(); return True
        GLib.timeout_add(50, spin)
    return d

# The network the device is on, read as the kiosk user (no root): the cable first (a carrier), else the Wi-Fi it
# is joined to. ('wired'|'wifi'|'none', name of the Wi-Fi, bars 0-4, address or '')
def net_state():
    def addr(i):
        try:
            out = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'dev', i, 'scope', 'global'], capture_output=True, text=True, timeout=3).stdout
            return out.split()[3].split('/')[0] if out.split() else ''
        except Exception:
            return ''
    try:
        nics = sorted(os.listdir('/sys/class/net'))
    except OSError:
        nics = []
    for i in nics:
        if i.startswith(('en', 'eth')):
            try:
                if open('/sys/class/net/%s/carrier' % i).read().strip() == '1':
                    return ('wired', '', 4, addr(i))
            except OSError:
                pass
    for i in nics:
        if i.startswith('wl'):
            try:
                out = subprocess.run(['/usr/sbin/iw', 'dev', i, 'link'], capture_output=True, text=True, timeout=3).stdout
            except Exception:
                out = ''
            if 'Connected' in out:
                ssid, dbm = '', -90
                for l in out.splitlines():
                    l = l.strip()
                    if l.startswith('SSID:'): ssid = l[5:].strip()
                    elif l.startswith('signal:'):
                        try: dbm = int(float(l.split()[1]))
                        except (IndexError, ValueError): pass
                return ('wifi', ssid, bars(dbm), addr(i))
    return ('none', '', 0, '')

# net_state() in a thread, its answer given to cb on the main loop: ip and iw can take seconds, and the clock, the
# buttons and the bars of the screen must not stop for them. Returns True, so a timer can call it.
def net_state_async(cb):
    def run():
        st = net_state()
        GLib.idle_add(lambda: cb(st) and False)
    threading.Thread(target=run, daemon=True).start()
    return True

def bars(dbm):
    return 4 if dbm >= -55 else 3 if dbm >= -65 else 2 if dbm >= -75 else 1

# the icon of a network, its kind and bars changed later (st['kind'], st['bars']): wifi (arcs, the empty ones faint),
# wired (a plug), none (a Wi-Fi crossed out)
def net_icon(kind='none', level=0, size=20, color=None):
    if color is None: color = FG
    size = dp(size)
    d = Gtk.DrawingArea(valign=Gtk.Align.CENTER); d.set_size_request(size, size)
    st = {'kind': kind, 'bars': level, 'color': color}
    def draw(w, cr):
        s = size; r, g, b = st['color']; cr.set_line_width(max(2.0, s / 10)); cr.set_line_cap(1)
        if st['kind'] == 'wired':
            cr.set_source_rgba(r, g, b, 0.95)
            cr.rectangle(s * 0.28, s * 0.22, s * 0.44, s * 0.34); cr.stroke()
            cr.move_to(s * 0.40, s * 0.22); cr.line_to(s * 0.40, s * 0.08); cr.stroke()
            cr.move_to(s * 0.60, s * 0.22); cr.line_to(s * 0.60, s * 0.08); cr.stroke()
            cr.move_to(s * 0.50, s * 0.56); cr.line_to(s * 0.50, s * 0.92); cr.stroke()
            return
        cx, cy = s / 2, s * 0.86
        for k in range(1, 4):
            on = st['kind'] == 'wifi' and st['bars'] >= k + 1
            cr.set_source_rgba(r, g, b, 0.95 if on else 0.30)
            cr.arc(cx, cy, s * 0.22 * k, -math.pi * 0.78, -math.pi * 0.22); cr.stroke()
        cr.set_source_rgba(r, g, b, 0.95 if st['kind'] == 'wifi' else 0.30); cr.arc(cx, cy, s * 0.07, 0, 2 * math.pi); cr.fill()
        if st['kind'] == 'none':
            # the slash red in a card, white on the red pill of the sign-in screen
            cr.set_source_rgba(*((1, 1, 1, 1.0) if st['color'] == (1, 1, 1) else (0.94, 0.27, 0.27, 1.0))); cr.move_to(s * 0.15, s * 0.15); cr.line_to(s * 0.85, s * 0.85); cr.stroke()
    d.connect('draw', draw); d.st = st
    return d

def picture(path, maxw, maxh):
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
    except Exception:
        return None
    # never larger than the picture itself at 100%; scaled up by K with the screens (a logo on a 4K screen at 200%)
    maxw, maxh = maxw * K, maxh * K
    k = min(K, maxw / pb.get_width(), maxh / pb.get_height())
    if k != 1.0:
        pb = pb.scale_simple(max(1, int(pb.get_width() * k)), max(1, int(pb.get_height() * k)),
                             GdkPixbuf.InterpType.BILINEAR if k < 1.0 else GdkPixbuf.InterpType.HYPER)
    return Gtk.Image.new_from_pixbuf(pb)

def label(text, cls, wrap=True, xalign=0.5, chars=52):
    l = Gtk.Label(label=text, xalign=xalign); l.get_style_context().add_class(cls)
    if wrap:
        l.set_line_wrap(True); l.set_max_width_chars(chars); l.set_justify(Gtk.Justification.CENTER)
    return l

# progress of the software update: (percent, version), or None when no update is installing
def update_progress():
    try:
        with open(PROGRESS_FILE) as f:
            p = f.read().split()
        return (max(0, min(100, int(p[0]))), p[1] if len(p) > 1 else '')
    except (OSError, ValueError, IndexError):
        return None

def update_running():
    if update_progress() is not None:
        return True
    # the same test as updating in lib/common.sh: root's auto-update.sh installing (systemctl is-active on the unit, once
    # collected, made systemd log a line at every question)
    # anchored: the script itself or an interpreter running it, not any root process that only mentions it
    return subprocess.run(['pgrep', '-u', '0', '-f', '--', '^([^ ]*/(ba)?sh )?/opt/openthinrdp/auto-update.sh install'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

# one look at the software update for a screen that shows it: the bar and the text (%v the version, %p the percent) follow
# it, and the screen ends with 0 when it is over. False: it ended, the timer stops
def update_poll(bar, lab, text):
    p = update_progress()
    if p is None and not update_running():
        leave(0); return False
    if p:
        bar.set_fraction(p[0] / 100.0); lab.set_text(text.replace('%v', p[1]).replace('%p', str(p[0])))
    return True

code = 1
def leave(c, out=None):
    global code
    code = c
    if out is not None:
        print(out, flush=True)
    Gtk.main_quit()

# the bar of a --timeout screen: it shrinks over the seconds, and the screen ends with the code when they are over
def countdown(bar, seconds, c):
    T = max(1, int(seconds)); t0 = time.time()
    def tick():
        left = T - (time.time() - t0)
        if left <= 0:
            leave(c); return False
        bar.set_fraction(left / T); return True
    tick(); GLib.timeout_add(100, tick)

# Escape closes the window with this code (the pages and the lists: Close, Cancel); a function gives the code at that moment
def escape_closes(win, c, when=None):
    win.connect('key-press-event', lambda _w, e: e.keyval == Gdk.KEY_Escape and (when is None or when()) and
                leave(c() if callable(c) else c))

# light background colours: dark text and icons on the background, as the project's logo goes on its dark card
# there. The same rule as bg_light in lib/common.sh: the perceived brightness of the two colours, on average, over half
def light_bg():
    s = n = 0
    for h in (A.top or '#1b2733', A.bottom or '#000000'):
        if re.fullmatch(r'#[0-9a-fA-F]{6}', h):
            s += 299 * int(h[1:3], 16) + 587 * int(h[3:5], 16) + 114 * int(h[5:7], 16); n += 1
    return n > 0 and s // n > 127500
LIGHT = light_bg()
FG = (0.06, 0.09, 0.16) if LIGHT else (1, 1, 1)
if LIGHT:
    CSS += b"""
.corner, .webbtn, .netpill { background: rgba(15,23,42,0.08); color: #0f172a; }
.corner:hover, .webbtn:hover, .netpill:hover { background: rgba(15,23,42,0.16); }
.netpill.down { background: rgba(220,38,38,0.85); color: #ffffff; }
.clock { color: #0f172a; }
.date, .device { color: rgba(15,23,42,0.70); }
"""
if K != 1.0:
    CSS = re.sub(rb'(\d+(?:\.\d+)?)px', lambda m: b'%dpx' % max(1, round(float(m.group(1)) * K)), CSS)
    # the arrows of the drop-down lists and menus come from the theme, at its own size
    CSS += b'combobox arrow, menuitem arrow { -gtk-icon-transform: scale(%.2f); }' % K
    # and the items of a drop-down list use the font of the theme: the size of the fields instead
    CSS += b'menu menuitem { font-size: %dpx; min-height: %dpx; }' % (round(15 * K), round(30 * K))
prov = Gtk.CssProvider(); prov.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
scr = Gdk.Screen.get_default()
mon = scr.get_display().get_primary_monitor() or scr.get_display().get_monitor(0)
geo = mon.get_geometry(); SW, SH = int(geo.width / K), int(geo.height / K)   # in the units of the sizes here (K)

# --- small notice in the corner (no background) ------------------------------------------------------------
# the progress of an update; --while-file: the remote screen, while FILE is there; --timeout: a notice for that many
# seconds (a webcam plugged in during the session)
def run_toast():
    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=dp(14)); box.get_style_context().add_class('toast')
    kind = 'info' if A.timeout else 'warn' if A.while_file else 'update'
    box.pack_start(icon(kind, 28, COLORS[kind], 1.0), False, False, 0)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(6))
    # one line for the remote screen notice: a wrapped label in a popup is given room for lines it does not use
    tl = label(A.text, 'text', wrap=not A.while_file, xalign=0, chars=34); col.pack_start(tl, False, False, 0)
    bar = Gtk.ProgressBar(); bar.set_size_request(dp(260), dp(-1))
    if not A.while_file and not A.timeout: col.pack_start(bar, False, False, 0)
    t0 = time.time()
    box.pack_start(col, True, True, 0); win.add(box)
    frame = []
    if A.while_file:
        # the remote screen: a blue frame around every screen while an administrator can see it (the colour of the
        # project, not a warning), thin, above the session, the clicks going through it to what is under. The
        # notice can be hidden (#4: on IGEL it can be moved, here it covered what the user needed); the frame stays
        col.set_valign(Gtk.Align.CENTER)
        if A.t_hide:
            hb =Gtk.Button(label=A.t_hide); hb.get_style_context().add_class('secondary'); hb.set_can_focus(False)
            hb.set_valign(Gtk.Align.CENTER); hb.connect('clicked', lambda _b: win.hide()); box.pack_start(hb, False, False, 0)
        import cairo
        T = dp(6); fc = rgb(ACCENT, ACCENT)
        disp = scr.get_display()
        for i in range(disp.get_n_monitors()):
            g = disp.get_monitor(i).get_geometry()
            for x, y, w, h in ((g.x, g.y, g.width, T), (g.x, g.y + g.height - T, g.width, T),
                               (g.x, g.y, T, g.height), (g.x + g.width - T, g.y, T, g.height)):
                f = Gtk.Window(type=Gtk.WindowType.POPUP)
                f.override_background_color(Gtk.StateFlags.NORMAL, fc)
                f.set_default_size(w, h); f.set_size_request(w, h); f.move(x, y); f.show()
                f.input_shape_combine_region(cairo.Region())
                frame.append(f)
    def poll():
        if A.timeout:
            if time.time() - t0 >= TIMEOUT: leave(0); return False
            if win.get_window(): win.get_window().raise_()
            return True
        if A.while_file:
            if not os.path.exists(A.while_file): leave(0); return False
            # above a window shown after it (the session starting full screen, a dialog)
            for f in frame + [win]:
                if f.get_visible() and f.get_window(): f.get_window().raise_()
            return True
        return update_poll(bar, tl, A.text)
    poll(); GLib.timeout_add(700, poll)
    win.show_all()
    w, h = win.get_size(); win.move(geo.x + geo.width - w - dp(24), geo.y + dp(24))
    Gtk.main(); sys.exit(code)

if MODE == 'toast': run_toast()

# --- the corner of the USB devices above the session (kiosk-usb.sh): bottom right of the main screen, just above the
# clock of the taskbar of Windows (--above: its height in pixels), where it is in the way the least. --small: a notice
# for a few seconds (a device plugged in or out, a stick removed or still in use), one line "heading<TAB>detail" for
# each event; --text: while a stick is mounted, a thin tab on the edge of the screen that opens on "eject + the text"
# under the pointer. Pressed: exit 0; the notice alone closes by itself after 6 s (exit 1)
def run_corner():
    import cairo
    try: above = int(A.above or 0)
    except ValueError: above = 0
    def shaped(child, radius, left_only=False):
        """A popup window around child, cut to a rectangle with round corners (the left ones only: on the edge of the
        screen). The X server takes the cut only before the window is shown: laid out hidden, cut, then shown."""
        w = Gtk.Window(type=Gtk.WindowType.POPUP); w.get_style_context().add_class('cornerwin')
        w.add(child); child.show_all(); w.realize()
        _, nat = w.get_preferred_size(); ww, hh = max(1, nat.width), max(1, nat.height)
        r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = 0, 0, ww, hh; w.resize(ww, hh); w.size_allocate(r)
        m = cairo.ImageSurface(cairo.FORMAT_A1, ww, hh); cr = cairo.Context(m); k = min(radius, hh / 2, ww)
        cr.new_sub_path()
        if left_only:
            cr.move_to(ww, 0); cr.line_to(ww, hh)
        else:
            cr.arc(ww - k, k, k, -math.pi / 2, 0); cr.arc(ww - k, hh - k, k, 0, math.pi / 2)
        cr.arc(k, hh - k, k, math.pi / 2, math.pi); cr.arc(k, k, k, math.pi, 3 * math.pi / 2); cr.close_path(); cr.fill()
        m.flush(); w.shape_combine_region(Gdk.cairo_region_create_from_surface(m))
        return w, ww, hh
    right, bottom = geo.x + geo.width, geo.y + geo.height - above - dp(6)
    wins = []
    note = tab = opened = None
    if A.text:
        # the tab: 8 px of blue on the edge; with the pointer on it the button on top of it, gone when the pointer leaves
        stub = Gtk.Box(); stub.set_size_request(dp(8), dp(30))
        tab, tw, th = shaped(stub, dp(6), left_only=True); tab.move(right - tw, bottom - th)
        b = Gtk.Button(); b.get_style_context().add_class('ejecttab'); b.set_can_focus(False); b.set_size_request(-1, dp(30))
        bx = Gtk.Box(spacing=dp(6)); bx.pack_start(icon('eject', 13, (1, 1, 1), 1.0), False, False, 0)
        bx.pack_start(Gtk.Label(label=A.text), False, False, 0); b.add(bx); b.connect('clicked', lambda *_: leave(0))
        opened, ow, oh = shaped(b, dp(6), left_only=True); opened.move(right - ow, bottom - oh)
        # where the pointer is, not the enter and leave events (they do not come when a window appears under it)
        pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
        def hover():
            _, px, py = pointer.get_position()
            inside = py >= bottom - oh and py < bottom and px >= right - (ow if opened.get_visible() else tw) and px < right
            if inside and not opened.get_visible(): opened.show(); opened.get_window().raise_()
            elif not inside and opened.get_visible(): opened.hide()
            return True
        GLib.timeout_add(150, hover)
        tab.show(); wins.append(tab)
    if A.small:
        # one line "what happened<TAB>the device" for each event (kiosk-usb.sh): the first in bold, the second under it
        nb = Gtk.Box(spacing=dp(10))
        ib = icon(A.icon if A.icon == 'info' else 'usb', 18, (1, 1, 1), 1.0); ib.set_margin_start(dp(12)); ib.set_valign(Gtk.Align.CENTER)
        nb.pack_start(ib, False, False, 0)
        tx = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(1))
        tx.set_margin_top(dp(7)); tx.set_margin_bottom(dp(7)); tx.set_margin_end(dp(14))
        for line in A.small.split('\n'):
            head, _, detail = line.partition('\t')
            for t, cls in ((head, 'cornerhead'), (detail, 'cornerdetail')):
                if not t: continue
                l = Gtk.Label(label=t, xalign=0); l.get_style_context().add_class(cls); tx.pack_start(l, False, False, 0)
        nb.pack_start(tx, False, False, 0)
        note, nw, nh = shaped(nb, dp(10)); note.move(right - nw - (dp(16) if tab else dp(6)), bottom - nh)
        note.show(); wins.append(note)
    t0 = time.time()
    def poll():
        if note is not None and note.get_visible() and time.time() - t0 > 6:
            if not A.text:
                leave(1); return False
            note.hide()
        for w in wins + [opened]:
            if w is not None and w.get_visible() and w.get_window(): w.get_window().raise_()
        return True
    GLib.timeout_add(500, poll)
    Gtk.main(); sys.exit(code)

if MODE == 'corner': run_corner()

# --- a question at the top of the screen (remote-screen.sh: REMOTE_CONSENT=ask) --------------------------------
def run_ask():
    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(10)); box.get_style_context().add_class('toast')
    head = Gtk.Box(spacing=dp(12)); head.pack_start(icon('warn', 28, COLORS['warn'], 1.0), False, False, 0)
    # a wrapped label in a popup gets the height of its narrowest width, lines it does not use: the width it needs as
    # its minimum too
    def fixed(l, text, chars): l.set_width_chars(min(chars, max(len(s) for s in text.split('\n')))); return l
    head.pack_start(fixed(label(A.heading, 'heading', xalign=0, chars=44), A.heading, 44), True, True, 0); box.pack_start(head, False, False, 0)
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
        countdown(bar, TIMEOUT, 70)
    win.show_all()
    w, h = win.get_size(); win.move(geo.x + (geo.width - w) // 2, geo.y + dp(24))
    Gtk.main(); sys.exit(code)

if MODE == 'ask': run_ask()

# --- full screen: background, the picture of the site, a card ------------------------------------------------
win = Gtk.Window(title=A.title or 'OpenThinRDP')
win.set_decorated(False); win.move(geo.x, geo.y); win.set_default_size(geo.width, geo.height); win.fullscreen()
top, bottom = rgb(A.top, '#1b2733'), rgb(A.bottom, '#000000')
ov = Gtk.Overlay(); win.add(ov)
bg = Gtk.DrawingArea()
def draw_bg(w, cr):
    import cairo
    h = w.get_allocated_height(); g = cairo.LinearGradient(0, 0, 0, h)
    g.add_color_stop_rgb(0, top.red, top.green, top.blue); g.add_color_stop_rgb(1, bottom.red, bottom.green, bottom.blue)
    cr.set_source(g); cr.paint()
bg.connect('draw', draw_bg); ov.add(bg)

mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(26), halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
sp = picture(A.splash, SW * 0.42, SH * 0.26) if A.splash else None
if sp: mid.pack_start(sp, False, False, 0)
card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(12)); card.get_style_context().add_class('card')
mid.pack_start(card, False, False, 0)
ov.add_overlay(mid)
win.connect('delete-event', lambda *_: True)        # only the buttons close it

def run_message():
    # a picture beside the text (the help to connect): wider, the steps left aligned and the picture on the right; on a
    # narrow screen the picture goes below them
    qr = picture(A.image, 164, 164) if A.image else None
    wide = qr is not None and SW >= 760
    card.set_size_request(dp(min(700 if qr else 460, SW - 40)), dp(-1))
    if A.icon:
        ic = icon(A.icon, 46, COLORS.get(A.icon, COLORS['info']), 1.0); ic.set_margin_bottom(dp(2)); card.pack_start(ic, False, False, 0)
    if A.heading: card.pack_start(label(A.heading, 'heading', chars=60 if qr else 52), False, False, 2)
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
    bar = None
    if A.progress or A.update or A.timeout:
        bar = Gtk.ProgressBar(); bar.set_margin_top(dp(6)); card.pack_start(bar, False, False, 0)
    if A.small: card.pack_start(label(A.small.replace('\\n', '\n'), 'small'), False, False, 2)
    buttons = {}
    if A.button:
        row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.CENTER); row.set_margin_top(dp(8))
        for b in A.button:
            text, _, c = b.rpartition(':')
            bt = Gtk.Button(label=text); bt.get_style_context().add_class('primary' if c == A.primary else 'secondary')
            # a progress screen: its buttons only by mouse or touch (before show_all, or GTK focuses the first one).
            # An Enter pressed twice after the password would otherwise press Cancel on the screen that follows it.
            if A.progress: bt.set_can_focus(False)
            bt.connect('clicked', lambda _b, c=int(c): leave(c)); row.pack_start(bt, False, False, 0); buttons[c] = bt
        card.pack_start(row, False, False, 0)
    if A.timeout:
        countdown(bar, TIMEOUT, 70)
    if A.progress:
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
    if A.update:
        base = A.text.replace('\\n', '\n')
        poll = lambda: update_poll(bar, tx, base)
        poll(); GLib.timeout_add(700, poll)
    win.show_all()
    if A.progress: pass                     # no button takes the keyboard there (above)
    elif A.default in buttons: buttons[A.default].grab_focus()
    elif buttons: list(buttons.values())[0].grab_focus()
    Gtk.main(); sys.exit(code)

if MODE == 'message': run_message()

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

def left_label(text, cls, chars=70):
    l = Gtk.Label(label=text, xalign=0); l.get_style_context().add_class(cls)
    l.set_line_wrap(True); l.set_max_width_chars(chars); l.set_justify(Gtk.Justification.LEFT)
    return l

def button(text, cls, cb):
    b = Gtk.Button(label=text); b.get_style_context().add_class(cls); b.connect('clicked', cb); return b

# Exit codes of the admin screens: 0 = save / OK, 11 = close / cancel, 12 = terminal. Anything else (a Python error)
# makes kiosk.sh fall back to its yad dialogs: the settings are also how a device in trouble is put right.
if MODE in ('form', 'text') and sp:
    mid.remove(sp)       # the card takes the screen: no background picture above it

# --- settings of the device ------------------------------------------------------------------------------------
# On stdin, one line per section and per field, tab separated:
#   S  title
#   F  KEY  type  label  value  choices  hint        type: text, password, choice (choices "value=label|..."), tz, ro
#   A  ACTION  label  KEYS  working                   a button that runs ACTION (only those of ACTIONS) with the values
#                                                     of KEYS (comma separated) on its standard input, its answer under it
#   P  PIN                                            the PIN of the settings as typed (empty without one): the actions
#                                                     get it as SETTINGS_PIN and check it again; never saved
# Save prints KEY=value for every field but ro, in their order. --small = a status line under the heading.
# the actions a button of the settings may run: fixed here, never taken from the input
ACTIONS = {'share-test': ['sudo', '-n', '/opt/openthinrdp/share-test.sh']}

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

def form_row(grid, row, typ, lab, w, hint):
    """A field in the grid of its section: the label, the widget (a password with Show next to it, so what was typed
    can be read before Save: the field starts empty, the password saved is never put back in it) and the hint under
    it. Returns the next free row."""
    fl = Gtk.Label(label=lab, xalign=0); fl.get_style_context().add_class('field'); fl.set_size_request(dp(230), dp(-1))
    fl.set_line_wrap(True); fl.set_max_width_chars(28); fl.set_margin_top(dp(10))
    w.set_margin_top(dp(10))
    cell = w
    if typ == 'password':
        cell = Gtk.Box(spacing=dp(10)); cell.set_hexpand(True); cell.pack_start(w, True, True, 0)
        cs = Gtk.CheckButton(label=txt('t_show')); cs.set_valign(Gtk.Align.CENTER); cs.set_margin_top(dp(10))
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

def form_pages(stack):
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
            row = form_row(grid, row, typ, lab, w, hint)
            if typ != 'ro': fields.append((key, typ, w))
        elif p[0] == 'A' and grid is not None and len(p) > 4 and p[1] in ACTIONS:
            row = form_action(grid, row, p, fields, pin)
    return fields

def form_buttons(save):
    """The bar under the pages: Terminal, the extra buttons (--button LABEL:CODE, the code they end with: the Wi-Fi
    page uses 13), Close and Save."""
    bar = Gtk.Box(spacing=dp(10)); bar.set_margin_top(dp(4))
    if A.t_terminal: bar.pack_start(button(A.t_terminal, 'secondary', lambda *_: leave(12)), False, False, 0)
    for b in A.button:
        lbl, _, c = b.rpartition(':')
        if lbl and c.isdigit(): bar.pack_start(button(lbl, 'secondary', lambda *_, c=int(c): leave(c)), False, False, 0)
    bs = button(txt('t_save'), 'primary', save); bc = button(txt('t_close'), 'secondary', lambda *_: leave(11))
    bar.pack_end(bs, False, False, 0); bar.pack_end(bc, False, False, 0)
    return bar

def run_form():
    global code
    card.set_size_request(dp(min(1060, SW - 40)), dp(min(720, SH - 40))); card.set_spacing(dp(14))
    card.pack_start(left_label(A.heading, 'heading'), False, False, 0)
    if A.small: card.pack_start(left_label(A.small.replace('\\n', '\n'), 'small', 140), False, False, 0)
    stack = Gtk.Stack(); stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
    side = Gtk.StackSidebar(); side.set_stack(stack); side.set_size_request(dp(210), dp(-1))
    fields = form_pages(stack)
    body = Gtk.Box(spacing=dp(0)); body.pack_start(side, False, False, 0); body.pack_start(stack, True, True, 0)
    card.pack_start(body, True, True, 0)
    def save(*_):
        out = []
        for key, typ, w in fields:
            v = field_value(typ, w)
            out.append('%s=%s' % (key, v.replace('\n', ' ')))
        leave(0, '\n'.join(out))
    card.pack_start(form_buttons(save), False, False, 0)
    escape_closes(win, 11)
    code = 11
    win.show_all()
    if A.open_power and A.open_power.isdigit():           # tests: show that section (for a screenshot)
        stack.set_visible_child_name('page' + A.open_power)
    Gtk.main(); sys.exit(code)

if MODE == 'form': run_form()

# --- the settings PIN ------------------------------------------------------------------------------------------
# OK prints the PIN typed (exit 0); Cancel 11
def run_pin():
    global code
    card.set_size_request(dp(min(400, SW - 40)), dp(-1))
    card.pack_start(icon('gear', 40, COLORS['info'], 1.0), False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 2)
    if A.text: card.pack_start(label(A.text, 'text'), False, False, 0)
    ep = Gtk.Entry(visibility=False); ep.set_input_purpose(Gtk.InputPurpose.PIN); card.pack_start(ep, False, False, 4)
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.CENTER); row.set_margin_top(dp(6))
    ok = lambda *_: leave(0, ep.get_text()) if ep.get_text() else ep.grab_focus()
    row.pack_start(button(txt('t_close'), 'secondary', lambda *_: leave(11)), False, False, 0)
    row.pack_start(button(txt('t_save'), 'primary', ok), False, False, 0)
    card.pack_start(row, False, False, 0)
    ep.connect('activate', ok)
    escape_closes(win, 11)
    code = 11
    win.show_all(); ep.grab_focus()
    Gtk.main(); sys.exit(code)

if MODE == 'pin': run_pin()

# --- the screens ------------------------------------------------------------------------------------------
# --screens = "N X Y W H;..." the monitors with a picture by their number (their place among the connected outputs as X
# lists them), --primary and --default = the main one (auto or a number) and the order (empty = auto, else "2,1").
# Each monitor shows its number big for as long as the screen is open. Save prints "MAIN|ORDER" (exit 0); 11 = close.
def run_screens():
    global code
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
    card.set_size_request(dp(min(460, SW - 40)), dp(-1))
    card.pack_start(icon('screens', 40, COLORS['info'], 1.0), False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 2)
    if A.text: card.pack_start(label(A.text, 'text'), False, False, 0)
    grid = Gtk.Grid(column_spacing=dp(12), row_spacing=dp(10), halign=Gtk.Align.CENTER)
    main = Gtk.ComboBoxText(); main.append('auto', txt('t_auto'))
    for n in nums: main.append(str(n), str(n))
    if not main.set_active_id(A.primary or 'auto'): main.set_active_id('auto')
    order = Gtk.ComboBoxText(); order.append('', txt('t_auto'))
    for o in itertools.permutations(nums):
        order.append(','.join(map(str, o)), '  →  '.join(map(str, o)))
    if not order.set_active_id(A.default or ''): order.set_active_id('')
    for i, (t, w) in enumerate(((txt('t_main'), main), (txt('t_order'), order))):
        grid.attach(left_label(t, 'text'), 0, i, 1, 1); grid.attach(w, 1, i, 1, 1)
    card.pack_start(grid, False, False, 4)
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.CENTER); row.set_margin_top(dp(6))
    row.pack_start(button(txt('t_close'), 'secondary', lambda *_: leave(11)), False, False, 0)
    row.pack_start(button(txt('t_save'), 'primary', lambda *_: leave(0, (main.get_active_id() or 'auto') + '|' + (order.get_active_id() or ''))), False, False, 0)
    card.pack_start(row, False, False, 0)
    escape_closes(win, 11)
    code = 11
    win.show_all()
    Gtk.main(); sys.exit(code)

if MODE == 'screens': run_screens()

# --- the language and the keyboard (the first start) -----------------------------------------------------------
# On stdin, tab separated:
#   L  code  name  keyboard  heading  text  language  keyboard  try  next   one line per language: the name it gives
#                                                                           itself, its usual keyboard, and the texts
#                                                                           of this screen in it
#   K  code  name                                                           one line per keyboard
# A language chosen shows the screen in it at once and, until a keyboard is chosen by hand, its usual keyboard. A
# keyboard chosen is set at once (setxkbmap), for the field where it is tried.
def run_region():
    global code
    langs, kbds = {}, []
    for line in sys.stdin.read().split('\n'):
        p = line.split('\t')
        if p[0] == 'L' and len(p) >= 10: langs[p[1]] = p[2:10]
        elif p[0] == 'K' and len(p) >= 3: kbds.append((p[1], p[2]))
    if not langs: sys.exit(1)
    card.set_size_request(dp(min(520, SW - 40)), dp(-1))
    card.pack_start(icon('globe', 46, COLORS['info'], 1.0), False, False, 0)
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
    code = 1
    win.show_all(); cl.grab_focus()
    Gtk.main(); sys.exit(code)

if MODE == 'region': run_region()

# --- Wi-Fi: the networks around, one chosen, its password, connect and see the result here ------------------------
# The texts on stdin, "key<TAB>text" per line (kiosk.sh, in the language of the device). wifi.sh (root, through
# sudo) scans and connects: the network is tried first and saved only when it joins; a wrong password leaves the
# Wi-Fi it had. Exit: 0 = a network joined here, 11 = closed without.
def stdin_texts():
    """The texts of an admin page on stdin, "key<TAB>text" per line (\\n in a text is a line break)."""
    T = {}
    for line in sys.stdin.read().split('\n'):
        k, _, v = line.partition('\t')
        if k: T[k] = v.replace('\\n', '\n')
    return T

def wifi_show_state(w, t, st=None):
    """Where the device is now, on the line at the top (st: the answer of net_state(), read now when not given)."""
    k, ssid, lv, ip = st or net_state()
    w.sico.st['kind'], w.sico.st['bars'] = k, lv; w.sico.queue_draw()
    w.slab.set_text(t('status_wifi', ssid, ip or '-') if k == 'wifi' else t('status_wired', ip or '-') if k == 'wired' else t('status_none'))
    return True

def wifi_build(t, act):
    """The Wi-Fi page in the card: where the device is now, the networks around, the one chosen with its password, the
    result line and the buttons. act holds what the buttons run (scan, connect, forget), filled by the caller after
    this returns. Returns the widgets."""
    w = types.SimpleNamespace()
    card.set_size_request(dp(min(760, SW - 40)), dp(min(660, SH - 40))); card.set_spacing(dp(12))
    if sp: mid.remove(sp)
    card.pack_start(left_label(t('heading'), 'heading'), False, False, 0)
    srow = Gtk.Box(spacing=dp(10)); w.sico = net_icon('none', 0, 20, (0.15, 0.39, 0.92)); w.slab = left_label('', 'text', 80)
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
    w.bcn = button(t('connect'), 'primary', lambda *_: act['connect']()); w.bcl = button(t('close'), 'secondary', lambda *_: leave(code))
    # Forget: only a network the device keeps by itself (added here); the ones of the settings change there
    w.bfg = button(t('forget'), 'secondary', lambda *_: act['forget']()); w.bfg.set_no_show_all(True)
    bar.pack_start(w.bfg, False, False, 0)
    bar.pack_end(w.bcn, False, False, 0); bar.pack_end(w.bcl, False, False, 0); card.pack_start(bar, False, False, 0)
    return w

# the result line of a page (Wi-Fi, Bluetooth): the text, in the style of cls
def result_line(lab, text, cls):
    lab.set_text(text)
    for c in ('result-ok', 'result-err', 'result-busy', 'text'): lab.get_style_context().remove_class(c)
    lab.get_style_context().add_class(cls)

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
    box.pack_start(net_icon('wifi', 0 if n.get('away') else bars(n['dbm']), 20, (0.15, 0.39, 0.92)), False, False, 0)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    nm = Gtk.Label(label=n['ssid'], xalign=0); nm.get_style_context().add_class('wifiname'); col.pack_start(nm, False, False, 0)
    k = kn.get(n['ssid'])
    meta = (t('away') if n.get('away') else t('sec_' + n['sec'])) + ('  ·  ' + t('known_' + k) if k else '') + ('  ·  ' + t('current') if n['ssid'] == cur else '')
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

def wifi_scan(WIFI, state):
    """wifi.sh scan and known (blocking: runs in a thread). Keeps the networks and the known ones in state. Returns
    (the networks found, True when the device has no Wi-Fi adapter, 'fail' when it did not answer the search); after a failure, what was read so far."""
    nets = []
    try:
        p = subprocess.run(WIFI + ['scan'], capture_output=True, text=True, timeout=40)
        if p.returncode == 2: return [], True
        if p.returncode == 3: return [], 'fail'   # the adapter did not answer: not the same as "no networks"
        for l in p.stdout.splitlines():
            f = l.split('\t', 2)
            if len(f) == 3: nets.append({'dbm': int(f[0]), 'sec': f[1], 'ssid': f[2]})
        state['nets'] = nets
        # the networks the device knows: main (settings), extra (settings), personal (added here)
        kn = {}
        q = subprocess.run(WIFI + ['known'], capture_output=True, text=True, timeout=20)
        for l in q.stdout.splitlines():
            k, _, s = l.partition('\t')
            if s and s not in kn: kn[s] = k
        state['known'] = kn
    except Exception as e:
        # sudo refused, wifi.sh missing, a timeout: said on the page, not a list that looks complete
        print('ui.py wifi: the search failed: %s' % e, file=sys.stderr, flush=True)
        if not nets: return [], 'fail'
        state['scan_error'] = True   # the networks were found, the known ones were not read
    return nets, False

def wifi_forget(WIFI, ssid, pin):
    """wifi.sh forget (blocking: runs in a thread). Returns its "result ..." line."""
    out = 'result busy'
    try:
        p = subprocess.run(WIFI + ['forget'], input=ssid + '\n' + pin + '\n', capture_output=True, text=True, timeout=60)
        out = ([l for l in p.stdout.splitlines() if l.startswith('result ')] or [out])[-1]
    except Exception as e:
        print('ui.py wifi: forget failed: %s' % e, file=sys.stderr, flush=True)
        out = 'result error'
    return out

WIFI_DEADLINE = 120      # seconds a connect may take, wifi.sh's own waits included

# a WPA2 passphrase: 8 to 63 printable ASCII characters (bytes, not characters: no accented letters)
def wifi_password_ok(pw):
    return pw.isascii() and pw.isprintable() and 8 <= len(pw) <= 63

# the text key for what wifi.sh answered to forget: pin, notpersonal (kept by the settings, not by this page), busy; any
# other answer (an error in the call) has its own text
def wifi_forget_key(out):
    r = (out.split()[1:2] or ['error'])[0]
    return r if r in ('pin', 'notpersonal', 'busy') else 'error'

def wifi_connect(WIFI, ssid, pw, pin, on_step):
    """wifi.sh connect (blocking: runs in a thread). on_step gets the name of each step it reports. Returns its
    "result ..." line. At WIFI_DEADLINE seconds it is stopped and the answer is the timeout: a wifi.sh that stops
    printing without ending would keep the page busy for ever (Close and Escape are off meanwhile)."""
    out = 'result timeout'
    p = None
    try:
        p = subprocess.Popen(WIFI + ['connect'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            p.stdin.write((ssid + '\n' + pw + '\n' + pin + '\n').encode()); p.stdin.close()
        except BrokenPipeError:
            pass        # it ended before reading: what it printed is read below
        # read with a deadline (not "for line in p.stdout": that waits for the end of the output, which a child that
        # outlives wifi.sh can hold open)
        end = time.monotonic() + WIFI_DEADLINE; buf = b''; fd = p.stdout.fileno()
        while True:
            left = end - time.monotonic()
            if left <= 0:
                p.terminate()      # sudo passes it on to wifi.sh
                break
            if not select.select([fd], [], [], left)[0]:
                continue
            d = os.read(fd, 4096)
            if not d:
                break
            buf += d
            while b'\n' in buf:
                l, _, buf = buf.partition(b'\n'); l = l.decode('utf-8', 'replace').strip()
                if l.startswith('step '): on_step(l[5:])
                elif l.startswith('result '): out = l
        p.wait(timeout=10)
    except Exception as e:
        print('ui.py wifi: connect failed: %s' % e, file=sys.stderr, flush=True)
        out = 'result error'
    finally:
        if p is not None:
            if p.poll() is None:
                p.kill(); p.wait()
            p.stdout.close()
    return out

def wifi_forgotten(w, state, t, n, out, scan):
    """The answer of forget, on the page: the list searched again after one forgotten. False: an idle callback."""
    global code
    if out.split()[1:2] == ['forgotten']:
        state['msg'] = (t('forgotten', n['ssid']), 'result-ok'); code = 0; w.bfg.hide(); state['net'] = None; w.sel.set_text(t('choose')); w.ep.set_text(''); scan()
    else:
        wifi_say(w, t(wifi_forget_key(out)), 'result-err'); wifi_busy(w, state, False)
    return False

def wifi_done(w, state, t, T, out):
    """The answer of connect, on the page and in the exit code (0 once something was saved or joined)."""
    global code
    f = out.split()[1:] or ['timeout']; r = f[0]
    if r == 'ok':
        wifi_say(w, t('ok', state['net']['ssid'], f[1] if len(f) > 1 else '-') + ('\n' + t('central') if 'central' in f else ''), 'result-ok'); code = 0
    elif r == 'added':
        # the list drawn again with the network now saved (and Forget for it), without a new search
        s = state['net']['ssid']; state['known'][s] = 'personal'
        state['msg'] = (t('added', s, f[1] if len(f) > 1 else '-'), 'result-ok'); code = 0; wifi_fill(w, state, t, state.get('nets', []))
    elif r == 'noip':
        wifi_say(w, t('noip', state['net']['ssid']) + ('\n' + t('central') if 'central' in f else ''), 'result-err'); code = 0
    elif r == 'saveerror':
        wifi_say(w, t('saveerror', ' '.join(f[1:])), 'result-err')
    else:
        wifi_say(w, t(r, state['net']['ssid']) if '%s' in T.get(r, '') else t(r), 'result-err')
    wifi_busy(w, state, False); wifi_show_state(w, t)
    if r in ('wrongkey', 'invalid'): w.ep.select_region(0, -1); w.ep.grab_focus()

def run_wifi():
    global code
    T = stdin_texts()
    t = lambda k, *a: (T.get(k, k) % a) if a else T.get(k, k)
    WIFI = ['sudo', '-n', '/opt/openthinrdp/wifi.sh']
    # the PIN of the settings as typed in the kiosk (empty without one): wifi.sh checks it again before it saves
    PIN = T.pop('pinvalue', '')
    act = {}
    w = wifi_build(t, act)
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
    escape_closes(win, lambda: code, lambda: not state['busy'])
    code = 11
    win.show_all(); w.prow.set_sensitive(False); w.bcn.set_sensitive(False)
    scan()
    Gtk.main(); sys.exit(code)

if MODE == 'wifi': run_wifi()

# --- the Bluetooth page (bt.sh as root): the devices around, one paired or removed, the result on the page -------
# Strings on stdin as for the Wi-Fi page: heading, hint, scanning, nonefound, paired, pair, remove, refresh, close, ok, fail
def run_bt():
    global code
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
    code = 11
    win.show_all(); scan()
    Gtk.main(); sys.exit(code)

if MODE == 'bt': run_bt()

# --- a text read from stdin as it comes (diagnostics) ----------------------------------------------------------
def run_text():
    global code
    card.set_size_request(dp(min(900, SW - 40)), dp(min(600, SH - 40))); card.set_spacing(dp(12))
    card.pack_start(left_label(A.heading, 'heading'), False, False, 0)
    if A.text: card.pack_start(left_label(A.text, 'small', 120), False, False, 0)
    tv = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    tv.get_style_context().add_class('mono'); tv.set_left_margin(4)
    sc = Gtk.ScrolledWindow(); sc.add(tv); card.pack_start(sc, True, True, 0)
    buf = tv.get_buffer()
    def on_text(src, cond):
        data = os.read(sys.stdin.fileno(), 65536)
        if not data: return False
        buf.insert(buf.get_end_iter(), data.decode('utf-8', 'replace')); return True
    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, on_text)
    # --timeout N: ends with 70 after N seconds, a bar shows the time left
    if A.timeout:
        bar = Gtk.ProgressBar(); card.pack_start(bar, False, False, 0)
        countdown(bar, TIMEOUT, 70)
    row = Gtk.Box(spacing=dp(10)); bc = button(txt('t_close'), 'secondary' if A.primary else 'primary', lambda *_: leave(0)); row.pack_end(bc, False, False, 0)
    # more buttons (--button LABEL:CODE), left of Close: the code they end with; --primary CODE is the main one, with
    # the focus (Enter presses it)
    focus = bc
    for b in A.button:
        lbl, _, c = b.rpartition(':')
        if lbl and c.isdigit():
            bb = button(lbl, 'primary' if c == A.primary else 'secondary', lambda *_, c=int(c): leave(c)); row.pack_start(bb, False, False, 0)
            if c == A.primary: focus = bb
    card.pack_start(row, False, False, 0)
    escape_closes(win, 0)
    code = 0
    win.show_all(); focus.grab_focus()
    Gtk.main(); sys.exit(code)

if MODE == 'text': run_text()

# the eye in the field, as on the sign-in of Windows: the password shows while it is on, hidden again by itself
# when the screen leaves
# drawn here as the other icons: the icons of the theme are SVG, and the image has no SVG loader for GTK (the eye of
# the icon theme would come out as a broken picture on the device, though the theme is there)
def eye(shown):
    import cairo
    s = dp(18); c = s / 2
    sf = cairo.ImageSurface(cairo.FORMAT_ARGB32, s, s); cr = cairo.Context(sf)
    cr.set_source_rgba(0.29, 0.33, 0.39, 1.0); cr.set_line_width(max(1.5, s / 12)); cr.set_line_cap(1)
    cr.move_to(s * 0.06, c); cr.curve_to(s * 0.30, s * 0.16, s * 0.70, s * 0.16, s * 0.94, c)
    cr.curve_to(s * 0.70, s * 0.84, s * 0.30, s * 0.84, s * 0.06, c); cr.stroke()
    cr.arc(c, c, s * 0.15, 0, 2 * math.pi); cr.fill()
    if shown:
        cr.move_to(s * 0.14, s * 0.86); cr.line_to(s * 0.86, s * 0.14); cr.stroke()
    return Gdk.pixbuf_get_from_surface(sf, 0, 0, s, s)
def reveal(e, *_):
    e.set_visibility(not e.get_visibility())
    e.set_icon_from_pixbuf(Gtk.EntryIconPosition.SECONDARY, eye(e.get_visibility()))

# day and month in the language of the kiosk (LANGUAGE), not of the system: a system installed in English with
# LANGUAGE=it would show "Monday 12 October"
DAYS = {'en': ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'),
        'de': ('Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'),
        'es': ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'),
        'fr': ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'),
        'it': ('lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica'),
        'nl': ('maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag', 'zondag'),
        'zh': ('星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日')}
MONTHS = {'en': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
                 'October', 'November', 'December'),
          'de': ('Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September',
                 'Oktober', 'November', 'Dezember'),
          'es': ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre',
                 'octubre', 'noviembre', 'diciembre'),
          'fr': ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre',
                 'octobre', 'novembre', 'décembre'),
          'it': ('gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre',
                 'ottobre', 'novembre', 'dicembre'),
          'nl': ('januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september',
                 'oktober', 'november', 'december'),
          'zh': ('1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月')}
def today():
    t = time.localtime()
    lang = A.lang if A.lang in DAYS else 'en'      # English for English and for every language without names here
    d = DAYS[lang][t.tm_wday]; m = MONTHS[lang][t.tm_mon - 1]
    # Chinese writes the date as 星期一 16 11月: no capital to add, the month follows the day
    # German: Freitag, 4. Dezember
    if lang == 'de': return f"{d}, {t.tm_mday}. {m}"
    # Spanish: Sábado, 6 de diciembre
    if lang == 'es': return f"{d.capitalize()}, {t.tm_mday} de {m}"
    return f"{d} {t.tm_mday} {m}" if lang == 'zh' else f"{d.capitalize()} {t.tm_mday} {m}"

def corner_button(kind, tip, cb):
    b = Gtk.Button(); b.add(icon(kind)); b.set_tooltip_text(tip); b.get_style_context().add_class('corner')
    b.set_can_focus(False)
    if cb: b.connect("clicked", cb)
    return b


# --- sign-in screen --------------------------------------------------------------------------------------------
BADGE_FRESH = 10     # a badge read more than these seconds ago is nobody at the screen: thrown away

def badge_take(path):
    """The number of a badge shown now (lib/badge.py writes the file), taken once; '' when there is none."""
    try:
        with open(path) as f:
            age = time.time() - os.fstat(f.fileno()).st_mtime
            c = f.read().strip()
        os.unlink(path)
    except OSError:
        return ''
    # what lib/badge.py writes (the rule of the secret, signin-key.sh)
    return c if -BADGE_FRESH < age < BADGE_FRESH and re.fullmatch(r'[0-9a-z]{4,64}', c) else ''

def badge_watch(send, note, entry, button):
    """badge: the badge signs in. badge-pin: the badge asks the PIN next; another badge takes its place, and without
    Enter within --badge-wait seconds (30) it is forgotten. Returns the number waiting for its PIN ('' = none)."""
    state = {'code': '', 'timer': 0}
    wait = int(A.badge_wait) if A.badge_wait.isdigit() else 30
    asked = note.get_text()
    def forget():
        state['code'], state['timer'] = '', 0
        entry.set_text(''); entry.hide(); button.hide(); note.set_text(asked)
        return False
    def poll():
        c = badge_take(A.badge_file)
        if not c:
            return True
        if A.signin == 'badge':
            send(c); return True      # still here: the sign-in was refused on the screen (send)
        if state['timer']:
            GLib.source_remove(state['timer'])
        state['code'] = c
        state['timer'] = GLib.timeout_add_seconds(wait, forget)
        entry.set_text(''); note.set_text(txt('t_badgepin')); entry.show(); button.show(); entry.grab_focus()
        return True
    if A.badge_file:
        GLib.timeout_add(250, poll)
    return lambda: state['code']

def login_card():
    """The card: heading, computer, user, password; the note of the badge and the other way of signing in."""
    card.set_size_request(dp(min(400, SW - 40)), dp(-1))
    # the logo in the card only when the background picture is not shown above it: the same mark twice looks odd
    lg = picture(A.logo, 240, 90) if A.logo and not sp else None
    if lg: lg.set_margin_bottom(dp(4)); card.pack_start(lg, False, False, 0)
    card.pack_start(label(A.heading, 'heading'), False, False, 4)
    # several computers (a workgroup with CONNECTIONS): which one, above the user; the choice goes to /run/openthinrdp/kiosk/kiosk.host
    hosts = [h for h in A.hosts.split('|') if h]
    if len(hosts) > 1:
        eh = Gtk.ComboBoxText()
        for h in hosts: eh.append(h, h)
        if not eh.set_active_id(A.host): eh.set_active(0)
        card.pack_start(eh, False, False, 0)
    eu = Gtk.Entry(placeholder_text=txt('t_user')); eu.set_text(A.user)
    # the desktop of the station (--user-fixed, SIGNIN_DESKTOP=station): its user shown, never changed here
    if A.user_fixed:
        eu.set_editable(False); eu.set_can_focus(False); eu.get_style_context().add_class('readonly')
    ep = Gtk.Entry(placeholder_text=txt('t_password'), visibility=False)
    ep.set_input_purpose(Gtk.InputPurpose.PIN if A.signin in ('pin', 'badge-pin') else Gtk.InputPurpose.PASSWORD)
    ep.set_icon_from_pixbuf(Gtk.EntryIconPosition.SECONDARY, eye(False))
    ep.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, txt('t_show'))
    ep.connect('icon-press', reveal)
    # a badge (--signin badge or badge-pin, kiosk-signin.sh): no field for it, the reader is the device's own (lib/badge.py
    # writes the number into --badge-file). badge: the badge signs in; badge-pin: the badge, then the PIN in the field.
    # The user only on the desktop of the station (shown, fixed): on a personal desktop the badge says who
    badge = A.signin in ('badge', 'badge-pin')
    if badge: txt('t_badgepin')      # used later from a callback: a missing one is an argument error now
    if A.user_fixed or not badge: card.pack_start(eu, False, False, 0)
    badge_label = label(txt('t_badge'), 'note', chars=46) if badge else None
    if badge_label: card.pack_start(badge_label, False, False, 2)
    card.pack_start(ep, False, False, 0)
    bs = Gtk.Button(label=txt('t_signin')); bs.get_style_context().add_class('signin'); bs.set_margin_top(dp(6))
    card.pack_start(bs, False, False, 0)
    if badge:
        ep.set_no_show_all(True); bs.set_no_show_all(True)
    # --t-other (SIGNIN_PASSWORD): the other way of signing in, the Windows password instead of the PIN or the badge, or back
    bo = None
    if A.t_other:
        bo = Gtk.Button(label=A.t_other); bo.get_style_context().add_class('other'); bo.set_can_focus(False)
        bo.connect('clicked', lambda *_: leave(11, ''))
        card.pack_start(bo, False, False, 0)
    if A.note: card.pack_start(label(A.note, 'note', chars=46), False, False, 2)
    # what stops a sign-in (a user name kiosk.sh could not read, the computer's choice not saved): said on the card
    t_baduser, t_hosterror = txt('t_baduser'), txt('t_hosterror')
    problem = label('', 'result-err', chars=46); problem.set_no_show_all(True); card.pack_start(problem, False, False, 2)
    def say_problem(text):
        problem.set_text(text); problem.show()

    def send(secret):
        user = eu.get_text().strip()
        # kiosk.sh takes the user as what comes before the first | : a | in the name would move its rest into the password
        if '|' in user or any(ord(ch) < 32 or ord(ch) == 127 for ch in user):
            say_problem(t_baduser); eu.grab_focus(); return
        if len(hosts) > 1:
            # written through a temporary name and renamed: kiosk.sh never reads half a name
            hf = '/run/openthinrdp/kiosk/kiosk.host'
            try:
                with open(hf + '.new', 'w') as f: f.write(eh.get_active_id() or hosts[0])
                os.replace(hf + '.new', hf)
            except OSError as e:
                print('ui.py: cannot save the choice of the computer: %s' % e, file=sys.stderr, flush=True)
                say_problem(t_hosterror); return
        leave(10, user + "|" + secret + "|")   # trailing | as the yad form: kiosk.sh strips it

    def sign_in(*_):
        code = badge_code()
        if badge and not code:
            return
        if ep.get_text():
            # badge-pin: one secret, the badge and the PIN with a + between (signin-key.sh reads one line)
            send(code + '+' + ep.get_text() if badge else ep.get_text())
        else:
            ep.grab_focus()
    badge_code = badge_watch(send, badge_label, ep, bs) if badge else lambda: ''
    bs.connect('clicked', sign_in); ep.connect('activate', sign_in); eu.connect('activate', lambda *_: ep.grab_focus())
    return eu, ep

def login_corners():
    """The corners of the sign-in screen: clock, network and settings, the name of the device, power."""
    # top left: clock and date; top right: information and settings
    tl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START, valign=Gtk.Align.START, margin=dp(26))
    clk = Gtk.Label(xalign=0); clk.get_style_context().add_class('clock')
    dt = Gtk.Label(xalign=0); dt.get_style_context().add_class('date')
    tl.pack_start(clk, False, False, 0); tl.pack_start(dt, False, False, 0); ov.add_overlay(tl)
    def tick():
        clk.set_text(time.strftime('%H:%M')); dt.set_text(today()); return True
    tick(); GLib.timeout_add_seconds(10, tick)
    tr = Gtk.Box(spacing=dp(10), halign=Gtk.Align.END, valign=Gtk.Align.START, margin=dp(22))
    # the name of the device and its address (--info "name  ·  address", bottom left): the address kept current with the
    # network below. At the start the form is often drawn before DHCP has answered, so without this it would show no
    # address until the next sign-in screen
    di = Gtk.Label(label=A.info, xalign=0) if A.info else None
    di_host = (A.info or '').split('  ·  ')[0]
    # the network, left of them, kept current: cable, Wi-Fi with its name and bars, or none (red). Pressed: the Wi-Fi
    # page (exit 8; kiosk.sh asks the PIN of the settings first). --t-net = "cable|Wi-Fi|no network|no address"
    if A.t_net:
        tn = (A.t_net.split('|') + ['', '', '', ''])[:4]
        nb = Gtk.Button(); nb.get_style_context().add_class('netpill'); nb.set_can_focus(False)
        nbx = Gtk.Box(spacing=dp(8)); nic = net_icon('none', 0, 20); nlb = Gtk.Label(); nbx.pack_start(nic, False, False, 0); nbx.pack_start(nlb, False, False, 0)
        nb.add(nbx); nb.connect('clicked', lambda *_: leave(8))
        def net_tick(st=None):
            k, ssid, lv, ip = st or net_state()
            nic.st['kind'], nic.st['bars'] = k, lv; nic.queue_draw()
            txt = tn[0] if k == 'wired' else ('%s · %s' % (tn[1], ssid) if ssid else tn[1]) if k == 'wifi' else tn[2]
            if k != 'none' and not ip: txt += ' · ' + tn[3]
            nlb.set_text(txt); nb.set_tooltip_text(ip or txt)
            if di: di.set_text(di_host + ('  ·  ' + ip if ip else ''))
            down = k == 'none' or not ip
            ctx = nb.get_style_context(); (ctx.add_class if down else ctx.remove_class)('down')
            # on the red pill the icon is always white (also on light background colours, where it is dark otherwise)
            nic.st['color'] = (1, 1, 1) if down else FG
            return True
        net_tick(); GLib.timeout_add_seconds(5, lambda: net_state_async(net_tick))
        tr.pack_start(nb, False, False, 0)
    # the screens: which one is the main one and their order, without the PIN (exit 9; kiosk.sh offers it with two
    # or more monitors, unless SCREENS_BUTTON is off)
    if A.t_screens: tr.pack_start(corner_button('screens', A.t_screens, lambda *_: leave(9)), False, False, 0)
    tr.pack_start(corner_button('info', txt('t_diag'), lambda *_: leave(4)), False, False, 0)
    tr.pack_start(corner_button('gear', txt('t_settings'), lambda *_: leave(3)), False, False, 0)
    ov.add_overlay(tr)

    # bottom left: web button and the name of the device; bottom right: power with its menu
    bl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(8), halign=Gtk.Align.START, valign=Gtk.Align.END, margin=dp(24))
    if A.web:
        wb = Gtk.Button(label=A.web); wb.get_style_context().add_class('webbtn'); wb.set_can_focus(False)
        wb.connect('clicked', lambda *_: leave(7)); wb.set_halign(Gtk.Align.START); bl.pack_start(wb, False, False, 0)
    if di:
        di.get_style_context().add_class('device'); bl.pack_start(di, False, False, 0)
    ov.add_overlay(bl)
    pw = corner_button('power', txt('t_power'), None)
    pop = Gtk.Popover(); pop.set_relative_to(pw); pop.set_position(Gtk.PositionType.TOP)
    pb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=dp(6))
    for text, c in ((txt('t_restart'), 6), (txt('t_shutdown'), 5)):
        b = Gtk.Button(label=text, xalign=0); b.connect('clicked', lambda _b, c=c: leave(c)); pb.pack_start(b, False, False, 0)
    pb.show_all(); pop.add(pb)
    pw.connect('clicked', lambda *_: pop.popup())
    br = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END, margin=dp(22)); br.pack_start(pw, False, False, 0); ov.add_overlay(br)

    return pop

def run_login():
    eu, ep = login_card()
    pop = login_corners()
    win.show_all()
    # the PIN or the password when the user is there (or fixed); a badge needs no focus: its reader is the device's own
    if A.signin not in ('badge', 'badge-pin'): (ep if A.user or A.user_fixed else eu).grab_focus()
    eu.select_region(0, 0)
    if A.open_power: GLib.timeout_add(300, lambda: pop.popup() and False)
    Gtk.main()
    sys.exit(code)

if MODE == 'login': run_login()
