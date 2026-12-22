# The corners of the sign-in screen: clock, network and settings, the name of the device, power.
import time
from gi.repository import Gtk, GLib
from .clock import today
from .icons import icon, net_icon
from .leaving import leave
from .network import net_state, net_state_async
from .options import txt
from .sizes import dp
from .theme import foreground

def corner_button(kind, color, tip, cb):
    b = Gtk.Button(); b.add(icon(kind, color)); b.set_tooltip_text(tip); b.get_style_context().add_class('corner')
    b.set_can_focus(False)
    if cb: b.connect("clicked", cb)
    return b

def clock_corner(A, ov):
    """Top left: clock and date."""
    tl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START, valign=Gtk.Align.START, margin=dp(26))
    clk = Gtk.Label(xalign=0); clk.get_style_context().add_class('clock')
    dt = Gtk.Label(xalign=0); dt.get_style_context().add_class('date')
    tl.pack_start(clk, False, False, 0); tl.pack_start(dt, False, False, 0); ov.add_overlay(tl)
    def tick():
        clk.set_text(time.strftime('%H:%M')); dt.set_text(today(A.lang)); return True
    tick(); GLib.timeout_add_seconds(10, tick)

def network_button(A, fg, di):
    """The network, kept current: cable, Wi-Fi with its name and bars, or none (red). Pressed: the Wi-Fi page (exit 8;
    kiosk.sh asks the PIN of the settings first). --t-net = "cable|Wi-Fi|no network|no address". di (the label of the
    name of the device, or None) gets the address too."""
    di_host = (A.info or '').split('  ·  ')[0]
    tn = (A.t_net.split('|') + ['', '', '', ''])[:4]
    nb = Gtk.Button(); nb.get_style_context().add_class('netpill'); nb.set_can_focus(False)
    nbx = Gtk.Box(spacing=dp(8)); nic = net_icon(fg); nlb = Gtk.Label()
    nbx.pack_start(nic, False, False, 0); nbx.pack_start(nlb, False, False, 0)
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
        nic.st['color'] = (1, 1, 1) if down else fg
        return True
    net_tick(); GLib.timeout_add_seconds(5, lambda: net_state_async(net_tick))
    return nb

def top_right(A, ov, fg, di):
    """Network, screens, information and settings."""
    tr = Gtk.Box(spacing=dp(10), halign=Gtk.Align.END, valign=Gtk.Align.START, margin=dp(22))
    if A.t_net:
        tr.pack_start(network_button(A, fg, di), False, False, 0)
    # the screens: which one is the main one and their order, without the PIN (exit 9; kiosk.sh offers it with two
    # or more monitors, unless SCREENS_BUTTON is off)
    if A.t_screens: tr.pack_start(corner_button('screens', fg, A.t_screens, lambda *_: leave(9)), False, False, 0)
    tr.pack_start(corner_button('info', fg, txt(A, 't_diag'), lambda *_: leave(4)), False, False, 0)
    tr.pack_start(corner_button('gear', fg, txt(A, 't_settings'), lambda *_: leave(3)), False, False, 0)
    ov.add_overlay(tr)

def bottom_left(A, ov, di):
    """The web button and the name of the device."""
    bl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=dp(8), halign=Gtk.Align.START, valign=Gtk.Align.END, margin=dp(24))
    if A.web:
        wb = Gtk.Button(label=A.web); wb.get_style_context().add_class('webbtn'); wb.set_can_focus(False)
        wb.connect('clicked', lambda *_: leave(7)); wb.set_halign(Gtk.Align.START); bl.pack_start(wb, False, False, 0)
    if di:
        di.get_style_context().add_class('device'); bl.pack_start(di, False, False, 0)
    ov.add_overlay(bl)

def power_corner(A, ov, fg):
    """Bottom right: power with its menu. Returns the menu."""
    pw = corner_button('power', fg, txt(A, 't_power'), None)
    pop = Gtk.Popover(); pop.set_relative_to(pw); pop.set_position(Gtk.PositionType.TOP)
    pb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=dp(6))
    for text, c in ((txt(A, 't_restart'), 6), (txt(A, 't_shutdown'), 5)):
        b = Gtk.Button(label=text, xalign=0); b.connect('clicked', lambda _b, c=c: leave(c)); pb.pack_start(b, False, False, 0)
    pb.show_all(); pop.add(pb)
    pw.connect('clicked', lambda *_: pop.popup())
    br = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END, margin=dp(22)); br.pack_start(pw, False, False, 0); ov.add_overlay(br)
    return pop

def login_corners(A, ov):
    """The corners of the sign-in screen. Returns the menu of power."""
    fg = foreground(A)
    clock_corner(A, ov)
    # the name of the device and its address (--info "name  ·  address", bottom left): the address kept current with the
    # network (top right). At the start the form is often drawn before DHCP has answered, so without this it would show
    # no address until the next sign-in screen
    di = Gtk.Label(label=A.info, xalign=0) if A.info else None
    top_right(A, ov, fg, di)
    bottom_left(A, ov, di)
    return power_corner(A, ov, fg)
