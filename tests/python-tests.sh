# The unit tests of the Python package of the device (rootfs/opt/openthinrdp/otr): tests/python/test_*.py, the screens
# on an X of their own. Sourced by run-tests.sh (ok).
x_pkgs xvfb openbox python3-gi python3-gi-cairo gir1.2-gtk-3.0 x11-xserver-utils libxss1 libxtst6 fonts-dejavu-core
mkdir -p $OTR/branding
cp /src/image/branding/*.png $OTR/branding/
Xvfb :3 -screen 0 1280x800x24 -nolisten tcp >/dev/null 2>&1 &
PYX=$!
for _ in $(seq 100); do
  [ ! -e /tmp/.X11-unix/X3 ] || break
  sleep 0.1
done
DISPLAY=:3 openbox --config-file $OTR/openbox-rc.xml >/dev/null 2>&1 &
PYT=$(cd /src/tests/python && DISPLAY=:3 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$OTR python3 -m unittest discover -q 2>&1)
PYR=$?
kill $PYX
[ $PYR = 0 ] || printf '%s\n' "$PYT"
ok "Python package: its unit tests ($(grep -oE '^Ran [0-9]+ tests' <<<"$PYT"))" \
  '[ $PYR = 0 ] && grep -qE "^Ran [1-9]" <<< "$PYT"'
LIM=$(PYTHONDONTWRITEBYTECODE=1 python3 /src/tests/python/limits.py /src 2>&1)
LIMR=$?
[ $LIMR = 0 ] || printf '%s\n' "$LIM"
ok "no Python function, file or line and no shell line over the limits of their style (tests/python/limits.py)" \
  '[ $LIMR = 0 ]'
COP=$(PYTHONDONTWRITEBYTECODE=1 python3 /src/tests/python/copies.py /src 2>&1)
COPR=$?
[ $COPR = 0 ] || printf '%s\n' "$COP"
ok "no Python code written twice (tests/python/copies.py)" '[ $COPR = 0 ]'
