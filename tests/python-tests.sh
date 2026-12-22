# The unit tests of the Python package of the device (rootfs/opt/openthinrdp/otr): tests/python/test_*.py, one function at a time.
# Sourced by run-tests.sh (ok).
PYT=$(cd /src/tests/python && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/openthinrdp python3 -m unittest discover -q 2>&1); PYR=$?
[ $PYR = 0 ] || printf '%s\n' "$PYT"
ok "Python package: its unit tests ($(grep -oE '^Ran [0-9]+ tests' <<< "$PYT"))" '[ $PYR = 0 ] && grep -qE "^Ran [1-9]" <<< "$PYT"'
