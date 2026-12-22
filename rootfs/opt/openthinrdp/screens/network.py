# The network the device is on, for the sign-in screen and the Wi-Fi page.
import os, subprocess, threading
from gi.repository import GLib

# The network the device is on, read as the kiosk user (no root): the cable first (a carrier), else the Wi-Fi it
# is joined to. ('wired'|'wifi'|'none', name of the Wi-Fi, bars 0-4, address or '')
def net_state():
    def addr(i):
        try:
            out = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'dev', i, 'scope', 'global'],
                                 capture_output=True, text=True, timeout=3).stdout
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
