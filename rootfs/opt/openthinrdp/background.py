#!/usr/bin/python3
# The background of X behind the kiosk (the background of kiosk.sh): on every monitor the gradient of the site from
# BG_TOP to BG_BOTTOM and the background picture in its middle, drawn once into the root window of X, which keeps it
# when this program ends. It replaces hsetroot, which only did this and brought Ghostscript, Poppler and their
# fonts onto the disk (about 60 MB, through imlib2). The drawing is cairo's, the picture read by GdkPixbuf, the window
# of X set through libX11: all already in the image for the screens of ui.py. Runs as the kiosk account:
#   background.py TOP BOTTOM [PICTURE [FIT]]     colours as #rrggbb (the defaults of the site when not valid)
# FIT: the picture made smaller when wider than FIT% of the monitor, as the boot splash does with the image's
# own logo (40), so the background drawn in its place looks the same. OTR_BG_WAIT=seconds: started with X, it loads
# its libraries meanwhile and waits for X that long (the kiosk at its start).
# Exit 0 drawn, 1 no X, 2 an X whose colours are not 24-bit true colour (nothing drawn: the screens draw their own),
# 3 X could not make the image. A picture that cannot be read is told on stderr (one line) and the gradient is drawn alone.
import ctypes, math, os, sys, time
import cairo, gi
gi.require_version('Gdk', '3.0'); gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gdk, GdkPixbuf

# the same helper is ui.py's rgb(): keep the two in step
def colour(h, default):
    c = Gdk.RGBA()
    return c if c.parse(h or default) else (c.parse(default) and c)

top = colour(sys.argv[1] if len(sys.argv) > 1 else '', '#1b2733')
bottom = colour(sys.argv[2] if len(sys.argv) > 2 else '', '#000000')
pic = None
if len(sys.argv) > 3 and sys.argv[3]:
    try: pic = GdkPixbuf.Pixbuf.new_from_file(sys.argv[3])
    except Exception as e:
        pic = None; print('background.py: cannot read the picture %s: %s' % (sys.argv[3], e), file=sys.stderr)

X = ctypes.CDLL('libX11.so.6')
X.XOpenDisplay.restype = ctypes.c_void_p; X.XOpenDisplay.argtypes = [ctypes.c_char_p]
X.XDefaultScreen.argtypes = [ctypes.c_void_p]
for f in ('XDisplayWidth', 'XDisplayHeight', 'XDefaultDepth'): getattr(X, f).argtypes = [ctypes.c_void_p, ctypes.c_int]
X.XRootWindow.restype = ctypes.c_ulong; X.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
X.XDefaultVisual.restype = ctypes.c_void_p; X.XDefaultVisual.argtypes = [ctypes.c_void_p, ctypes.c_int]
X.XCreatePixmap.restype = ctypes.c_ulong
X.XCreatePixmap.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
X.XCreateGC.restype = ctypes.c_void_p; X.XCreateGC.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
X.XCreateImage.restype = ctypes.c_void_p
X.XCreateImage.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int]
X.XPutImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint] * 2
X.XSetWindowBackgroundPixmap.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
X.XClearWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
X.XFreePixmap.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
X.XFreeGC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
X.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
X.XCloseDisplay.argtypes = [ctypes.c_void_p]

dpy = X.XOpenDisplay(None)
try: wait = float(os.environ.get('OTR_BG_WAIT') or 0)
except ValueError: wait = 0
if not math.isfinite(wait): wait = 0       # inf would wait for X for ever, nan means nothing
wait = min(max(wait, 0), 60)
end = time.monotonic() + wait
while not dpy and time.monotonic() < end:
    time.sleep(0.05); dpy = X.XOpenDisplay(None)
if not dpy: sys.exit(1)
try: fit = int(sys.argv[4]) if len(sys.argv) > 4 else 0
except ValueError: fit = 0
scr = X.XDefaultScreen(dpy)
if X.XDefaultDepth(dpy, scr) != 24: sys.exit(2)
W, H = X.XDisplayWidth(dpy, scr), X.XDisplayHeight(dpy, scr)

# the monitors (in pixels of the screen), else the whole screen as one
mons = []
gd = Gdk.Display.open(os.environ.get('DISPLAY', ':0'))
if gd:
    for i in range(gd.get_n_monitors()):
        m = gd.get_monitor(i); g = m.get_geometry(); k = m.get_scale_factor()
        mons.append((g.x * k, g.y * k, g.width * k, g.height * k))
if not mons: mons = [(0, 0, W, H)]

surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
cr = cairo.Context(surf)
cr.set_source_rgb(bottom.red, bottom.green, bottom.blue); cr.paint()
for x, y, w, h in mons:
    g = cairo.LinearGradient(0, y, 0, y + h)
    g.add_color_stop_rgb(0, top.red, top.green, top.blue); g.add_color_stop_rgb(1, bottom.red, bottom.green, bottom.blue)
    cr.rectangle(x, y, w, h); cr.set_source(g); cr.fill()
    if pic:
        p = pic
        if 0 < fit < 100 and p.get_width() > w * fit / 100:
            k = w * fit / 100 / p.get_width()
            p = p.scale_simple(max(1, int(p.get_width() * k)), max(1, int(p.get_height() * k)), GdkPixbuf.InterpType.HYPER)
        Gdk.cairo_set_source_pixbuf(cr, p, x + (w - p.get_width()) // 2, y + (h - p.get_height()) // 2)
        cr.rectangle(x, y, w, h); cr.fill()
surf.flush()
# the picture made, also as a PNG file (OTR_BG_PNG: the tests, which cannot read the root window of a virtual X back)
# only under /tmp or the kiosk's run folder, so that a stray variable cannot make it write anywhere
png = os.environ.get('OTR_BG_PNG')
if png and os.path.realpath(png).startswith(('/tmp/', os.path.realpath(os.environ.get('OTR_KRUN') or '/nonexistent') + '/')):
    surf.write_to_png(png)

# the picture into a pixmap of the root window, which X keeps as its background once the pixmap is freed
data = surf.get_data()
buf = (ctypes.c_char * len(data)).from_buffer(data)
root = X.XRootWindow(dpy, scr)
img = X.XCreateImage(dpy, X.XDefaultVisual(dpy, scr), 24, 2, 0, ctypes.addressof(buf), W, H, 32, surf.get_stride())   # 2: ZPixmap
if not img: sys.exit(3)
pm = X.XCreatePixmap(dpy, root, W, H, 24)
gc = X.XCreateGC(dpy, pm, 0, None)
X.XPutImage(dpy, pm, gc, img, 0, 0, 0, 0, W, H)
X.XSetWindowBackgroundPixmap(dpy, root, pm)
X.XClearWindow(dpy, root)
X.XFreeGC(dpy, gc); X.XFreePixmap(dpy, pm)
X.XSync(dpy, 0); X.XCloseDisplay(dpy)
