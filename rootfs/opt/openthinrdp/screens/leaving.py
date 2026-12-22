# How a screen ends: the exit code (owned here), the countdown of --timeout, Escape.
import sys, time
from gi.repository import Gtk, Gdk, GLib

_code = 1      # the exit code of the screen on the display

def set_code(c):
    """The code the screen ends with if nothing chooses another."""
    global _code
    _code = c

def code():
    return _code

def leave(c, out=None):
    set_code(c)
    if out is not None:
        print(out, flush=True)
    Gtk.main_quit()

def run():
    """The screen on the display, until leave(): the program ends with its code."""
    Gtk.main()
    sys.exit(_code)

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
