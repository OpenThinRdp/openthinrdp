# Colours and style of the screens: the CSS, at the scale of the screens and for light or dark backgrounds.
import re
from gi.repository import Gtk, Gdk
from .sizes import K

ACCENT = '#2563eb'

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

# light background colours: dark text and icons on the background, as the project's logo goes on its dark card
# there. The same rule as bg_light in lib/common.sh: the perceived brightness of the two colours, on average, over half
def light_bg(A):
    s = n = 0
    for h in (A.top or '#1b2733', A.bottom or '#000000'):
        if re.fullmatch(r'#[0-9a-fA-F]{6}', h):
            s += 299 * int(h[1:3], 16) + 587 * int(h[3:5], 16) + 114 * int(h[5:7], 16); n += 1
    return n > 0 and s // n > 127500

def foreground(A):
    """The colour of text and icons drawn straight on the background."""
    return (0.06, 0.09, 0.16) if light_bg(A) else (1, 1, 1)

def apply(A):
    """The style of every screen of this run."""
    css = CSS
    if light_bg(A):
        css += b"""
.corner, .webbtn, .netpill { background: rgba(15,23,42,0.08); color: #0f172a; }
.corner:hover, .webbtn:hover, .netpill:hover { background: rgba(15,23,42,0.16); }
.netpill.down { background: rgba(220,38,38,0.85); color: #ffffff; }
.clock { color: #0f172a; }
.date, .device { color: rgba(15,23,42,0.70); }
"""
    if K != 1.0:
        css = re.sub(rb'(\d+(?:\.\d+)?)px', lambda m: b'%dpx' % max(1, round(float(m.group(1)) * K)), css)
        # the arrows of the drop-down lists and menus come from the theme, at its own size
        css += b'combobox arrow, menuitem arrow { -gtk-icon-transform: scale(%.2f); }' % K
        # and the items of a drop-down list use the font of the theme: the size of the fields instead
        css += b'menu menuitem { font-size: %dpx; min-height: %dpx; }' % (round(15 * K), round(30 * K))
    prov = Gtk.CssProvider(); prov.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
