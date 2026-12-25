# The unit tests of the Python package of the device (rootfs/opt/openthinrdp/otr): tests/python/test_*.py, each
# file by itself on an X of its own, twelve at a time. Sourced by run-tests.sh (ok).
x_pkgs xvfb xdotool x11-utils python3-gi python3-gi-cairo gir1.2-gtk-3.0 x11-xserver-utils libxss1 libxtst6 \
  fonts-dejavu-core
mkdir -p $OTR/branding
cp /src/image/branding/*.png $OTR/branding/
PYL=$(mktemp -d)
# py_file NUMBER FILE: the tests of one file on the X display NUMBER, from 100 up: the kiosk of test_main.py takes :0
# and test_wm.py :7, whatever else runs; what they said in $PYL/<name>.log, "<seconds> <exit code> <name>"
py_file() {
  local name x code start=$SECONDS
  name=$(basename "$2" .py)
  Xvfb ":$1" -displayfd 3 -screen 0 1280x800x24 -nolisten tcp 3>"$PYL/$name.x" >/dev/null 2>&1 &
  x=$!
  for _ in $(seq 100); do
    [ ! -s "$PYL/$name.x" ] || break
    sleep 0.1
  done
  DISPLAY=:$1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$OTR python3 -m unittest -q "$name" \
    >"$PYL/$name.log" 2>&1
  code=$?
  kill $x
  echo "$((SECONDS - start)) $code $name"
}
export -f py_file
export PYL OTR
PYT=$(cd /src/tests/python && printf '%s\n' test_*.py | nl -v 100 | xargs -P 12 -L 1 bash -c 'py_file "$@"' - | sort -nr)
echo "Python tests, the slowest files: $(head -5 <<<"$PYT" | awk '{ printf "%s %s s, ", $3, $1 }')"
for f in $(awk '$2 != 0 { print $3 }' <<<"$PYT"); do cat "$PYL/$f.log"; done
PYN=$(cat "$PYL"/*.log | awk '/^Ran [0-9]+ test/ { n += $2 } END { print n + 0 }')
ok "Python package: its $PYN unit tests, in every file of them" \
  '[ $(grep -cE "^[0-9]+ 0 " <<<"$PYT") = $(ls /src/tests/python/test_*.py | wc -l) ] &&
    [ $(grep -lE "^Ran [1-9]" "$PYL"/*.log | wc -l) = $(ls /src/tests/python/test_*.py | wc -l) ]'
rm -rf "$PYL"
LIM=$(PYTHONDONTWRITEBYTECODE=1 python3 /src/tests/python/limits.py /src 2>&1)
LIMR=$?
[ $LIMR = 0 ] || printf '%s\n' "$LIM"
ok "no Python function, file or line and no shell line over the limits of their style (tests/python/limits.py)" \
  '[ $LIMR = 0 ]'
COP=$(PYTHONDONTWRITEBYTECODE=1 python3 /src/tests/python/copies.py /src 2>&1)
COPR=$?
[ $COPR = 0 ] || printf '%s\n' "$COP"
ok "no Python code written twice (tests/python/copies.py)" '[ $COPR = 0 ]'
