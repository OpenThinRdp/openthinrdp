# The background of X behind the kiosk (background.py). Sourced by run-tests.sh (ok,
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
# the image's own picture as large as the boot splash has it (at most 40% of the width), the kiosk's start
# waiting for X instead of giving up
python3 -c "import gi; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf; p = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 900, 100); p.fill(0xff0000ff); p.savev('$BGD/wide.png', 'png', [], [])" 2>/dev/null
rm -f $BGD/fit.png; DISPLAY=:37 OTR_BG_PNG=$BGD/fit.png python3 $OTR/background.py '#000000' '#000000' $BGD/wide.png 40; r=$?
ok "background: FIT 40 makes the picture no wider than 40% of the monitor, as the boot splash; the kiosk passes it for the image's own picture" '[ $r = 0 ] && python3 -c "
import sys, cairo
s = cairo.ImageSurface.create_from_png(sys.argv[1]); w, h = s.get_width(), s.get_height(); d = s.get_data(); st = s.get_stride()
row = [d[(h // 2) * st + x * 4 + 2] > 200 for x in range(w)]
n = sum(row); sys.exit(0 if abs(n - int(w * 0.4)) <= 2 else 1)" $BGD/fit.png && grep -qF "[ \"\${SPLASH%/*}\" = \"\$OTR/branding\" ]; then fit=40" $OTR/lib/kiosk-x.sh && grep -qF "SPLASH=\$(otr_splash); OTR_BG_WAIT=15 background &" $OTR/kiosk.sh'
t0=$(date +%s%N); DISPLAY=:38 OTR_BG_WAIT=0.3 python3 $OTR/background.py '#000000' '#000000' 2>/dev/null; r=$?; t1=$(( ($(date +%s%N) - t0) / 1000000 ))
ok "background: OTR_BG_WAIT waits for X that long, then gives up (exit 1)" '[ $r = 1 ] && [ $t1 -ge 300 ]'
DISPLAY=:38 python3 $OTR/background.py '#000000' '#000000' 2>/dev/null; r=$?
ok "background: no X, nothing drawn, exit 1" '[ $r = 1 ]'
ok "background: the kiosk draws it with background.py; hsetroot gone from the image and taken off the devices" 'grep -qF "python3 \"\$OTR/background.py\" \"\$top\" \"\$bot\" \"\$s\"" $OTR/lib/kiosk-x.sh &&
  ! grep -rq hsetroot $OTR/lib $OTR/*.sh /src/image/lb/packages.list && grep -q "^DROPPED=.*hsetroot" /src/management/publish/install.sh &&
  grep -q "^r=\$(apt_drop \$DROPPED)" /src/management/publish/install.sh'
# the eye in the password field of the sign-in screen: the screen starts on X without an error, the eye is drawn
# by ui.py itself (no icon of the theme: those are SVG, and the image has no SVG loader for GTK, so the eye of the theme
# came out as a broken picture on the device) and is wired to show the password and hide it again
DISPLAY=:37 timeout 4 python3 $OTR/ui.py login --heading=x --t-user=U --t-password=P --t-signin=S --t-show=Show --t-baduser=B --t-hosterror=H --t-diag=D --t-settings=T --t-power=W --t-restart=R --t-shutdown=O > /dev/null 2> $BGD/login.err; r=$?
ok "sign-in screen: the eye in the password field drawn by ui.py, no icon of the theme, the screen starts without an error" '[ $r = 124 ] && [ ! -s $BGD/login.err ] &&
  ! grep -rqE "from_icon_name|new_from_icon|-symbolic" $OTR/ui.py $OTR/screens && grep -q "set_icon_from_pixbuf(Gtk.EntryIconPosition.SECONDARY, eye(False))" $OTR/screens/login.py &&
  grep -q "ep.connect(.icon-press., reveal)" $OTR/screens/login.py && grep -q -- "--t-show=\"\$L_WP_SHOW\" --hosts" $OTR/kiosk.sh'
# the corner of the USB devices: the notice alone closes by itself after 6 s, with the button it stays
t=$EPOCHSECONDS; DISPLAY=:37 timeout 12 python3 $OTR/ui.py corner --above=48 --small="$(printf "Device plugged in\tJabra SPEAK 510 USB\nDevice unplugged\tSanDisk Ultra")" > /dev/null 2> $BGD/corner.err; r=$?; t=$(( EPOCHSECONDS - t ))
DISPLAY=:37 timeout 3 python3 $OTR/ui.py corner --above=48 --small="x" --text="Remove stick" > /dev/null 2>> $BGD/corner.err; r2=$?
ok "USB corner: a notice for a few seconds, the button of the sticks stays, no error" '[ $r = 1 ] && [ $t -ge 6 ] && [ $t -le 9 ] && [ $r2 = 124 ] && [ ! -s $BGD/corner.err ]'
kill $BGX 2>/dev/null; wait $BGX 2>/dev/null; rm -rf $BGD
