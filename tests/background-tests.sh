# The background of X behind the kiosk (background.py, 0.4.5, in place of hsetroot). Sourced by run-tests.sh (ok,
# $OTR). Run on a real X server (Xvfb, of this container only); the picture it makes checked pixel by pixel.
apt-get install -y -qq --no-install-recommends xvfb python3-gi python3-gi-cairo gir1.2-gtk-3.0 adwaita-icon-theme >/dev/null 2>&1
BGD=$(mktemp -d)
Xvfb :37 -screen 0 400x300x24 -nolisten tcp >/dev/null 2>&1 & BGX=$!
for _ in $(seq 100); do [ -e /tmp/.X11-unix/X37 ] && break; sleep 0.1; done
python3 -c 'import cairo, sys; s = cairo.ImageSurface(cairo.FORMAT_RGB24, 40, 20); c = cairo.Context(s); c.set_source_rgb(1, 0, 0); c.paint(); s.write_to_png(sys.argv[1])' $BGD/pic.png
# the colours at the top, at the bottom and in the middle of the picture made (Xvfb does not paint its root window, not
# even for xsetroot: what X shows is checked on a real screen, in a virtual machine), "ok" when they are the ones asked
bgread(){ python3 - $BGD/bg.png "$@" <<'PY'
import sys, cairo
s = cairo.ImageSurface.create_from_png(sys.argv[1]); d = s.get_data(); st = s.get_stride()
at = lambda x, y: (d[y * st + x * 4 + 2], d[y * st + x * 4 + 1], d[y * st + x * 4])
near = lambda a, b: all(abs(x - y) <= 4 for x, y in zip(a, b))
want = [tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in sys.argv[2:5]]
ok = (s.get_width(), s.get_height()) == (400, 300) and near(at(5, 0), want[0]) and near(at(5, 299), want[1]) and near(at(200, 150), want[2])
print('ok' if ok else (at(5, 0), at(5, 299), at(200, 150)))
PY
}
DISPLAY=:37 OTR_BG_PNG=$BGD/bg.png python3 $OTR/background.py '#0000ff' '#00ff00' $BGD/pic.png; r=$?
ok "background: X takes it without an error; BG_TOP at the top, BG_BOTTOM at the bottom, the picture in the middle" '[ $r = 0 ] && [ "$(bgread "#0000ff" "#00ff00" "#ff0000")" = ok ]'
rm -f $BGD/bg.png; DISPLAY=:37 OTR_BG_PNG=$BGD/bg.png python3 $OTR/background.py 'not a colour' '' /nonexistent.png; r=$?
ok "background: colours not valid give the site defaults, a picture missing gives the gradient alone" '[ $r = 0 ] && [ "$(bgread "#1b2733" "#000000" "#0e141a")" = ok ]'
DISPLAY=:38 python3 $OTR/background.py '#000000' '#000000' 2>/dev/null; r=$?
ok "background: no X, nothing drawn, exit 1" '[ $r = 1 ]'
ok "background: the kiosk draws it with background.py; hsetroot gone from the image and taken off the devices" 'grep -qF "python3 \"\$OTR/background.py\" \"\$top\" \"\$bot\" \"\$s\"" $OTR/lib/kiosk-x.sh && ! grep -rq hsetroot $OTR/lib $OTR/*.sh /src/image/lb/packages.list && grep -q "^DROPPED=.*hsetroot" /src/management/publish/install.sh && grep -q "^r=\$(apt_drop \$DROPPED)" /src/management/publish/install.sh'
# the eye in the password field of the sign-in screen (#279): the screen starts on X without an error, the eye is an
# icon of the theme the image has (Adwaita) and is wired to show the password and hide it again
DISPLAY=:37 timeout 4 python3 $OTR/ui.py login --t-show=Show --heading=x > /dev/null 2> $BGD/login.err; r=$?
ok "sign-in screen: the eye in the password field (#279), its icons in the theme of the image, the screen starts without an error" '[ $r = 124 ] && [ ! -s $BGD/login.err ] && DISPLAY=:37 python3 -c "import gi; gi.require_version(\"Gtk\", \"3.0\"); from gi.repository import Gtk; t = Gtk.IconTheme.get_default(); exit(0 if t.has_icon(\"view-reveal-symbolic\") and t.has_icon(\"view-conceal-symbolic\") else 1)" && grep -q "ep.connect(.icon-press., reveal)" $OTR/ui.py && grep -q -- "--t-show=\"\$L_WP_SHOW\" --hosts" $OTR/kiosk.sh'
kill $BGX 2>/dev/null; wait $BGX 2>/dev/null; rm -rf $BGD
