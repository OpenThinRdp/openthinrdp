# What the screens are built of: labels and buttons in the styles of theme.py, pictures, work off the main loop.
import threading
from gi.repository import Gtk, GdkPixbuf, GLib
from .sizes import dp, K

def label(text, cls, wrap=True, xalign=0.5, chars=52):
    l = Gtk.Label(label=text, xalign=xalign); l.get_style_context().add_class(cls)
    if wrap:
        l.set_line_wrap(True); l.set_max_width_chars(chars); l.set_justify(Gtk.Justification.CENTER)
    return l

def left_label(text, cls, chars=70):
    l = label(text, cls, xalign=0, chars=chars); l.set_justify(Gtk.Justification.LEFT)
    return l

def button(text, cls, cb):
    b = Gtk.Button(label=text); b.get_style_context().add_class(cls); b.connect('clicked', cb); return b

def close_save(card, close, save, on_close, on_save):
    """The two buttons under a small card, centred."""
    row = Gtk.Box(spacing=dp(10), halign=Gtk.Align.CENTER); row.set_margin_top(dp(6))
    row.pack_start(button(close, 'secondary', on_close), False, False, 0)
    row.pack_start(button(save, 'primary', on_save), False, False, 0)
    card.pack_start(row, False, False, 0)

def in_background(work, done):
    """work() in a thread, what it returns given to done() on the main loop: the screen does not stop for it."""
    def answer(result):
        done(result)
        return False
    threading.Thread(target=lambda: GLib.idle_add(answer, work()), daemon=True).start()

# the result line of a page (Wi-Fi, Bluetooth): the text, in the style of cls
def result_line(lab, text, cls):
    lab.set_text(text)
    for c in ('result-ok', 'result-err', 'result-busy', 'text'): lab.get_style_context().remove_class(c)
    lab.get_style_context().add_class(cls)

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
