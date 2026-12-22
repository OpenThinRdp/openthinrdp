# Labels and buttons in the styles of theme.py.
from gi.repository import Gtk

def label(text, cls, wrap=True, xalign=0.5, chars=52):
    l = Gtk.Label(label=text, xalign=xalign); l.get_style_context().add_class(cls)
    if wrap:
        l.set_line_wrap(True); l.set_max_width_chars(chars); l.set_justify(Gtk.Justification.CENTER)
    return l

def left_label(text, cls, chars=70):
    l = Gtk.Label(label=text, xalign=0); l.get_style_context().add_class(cls)
    l.set_line_wrap(True); l.set_max_width_chars(chars); l.set_justify(Gtk.Justification.LEFT)
    return l

def button(text, cls, cb):
    b = Gtk.Button(label=text); b.get_style_context().add_class(cls); b.connect('clicked', cb); return b

# the result line of a page (Wi-Fi, Bluetooth): the text, in the style of cls
def result_line(lab, text, cls):
    lab.set_text(text)
    for c in ('result-ok', 'result-err', 'result-busy', 'text'): lab.get_style_context().remove_class(c)
    lab.get_style_context().add_class(cls)
