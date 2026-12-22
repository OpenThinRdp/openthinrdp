# The pictures of the site (logo, splash, QR code) at the scale of the screens.
from gi.repository import Gtk, GdkPixbuf
from .sizes import K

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
