# limit=3600
# tests/run-tests.sh in a throw-away container: the tests that need no hardware.
scenario() {
  local c rc
  c=$(docker run -d --cap-add NET_ADMIN --ulimit nofile=1024:524288 -v "$ROOT":/src:ro debian:trixie \
    bash /src/tests/run-tests.sh) || notrun "the test container did not start"
  CT+=("$c")
  rc=$(docker wait "$c")
  docker logs "$c" >"$S/run-tests.log" 2>&1
  grep -E '^FAIL|^passed [0-9]' "$S/run-tests.log" | tail -30
  [ "$rc" = 0 ] || fail "run-tests.sh: $(tail -1 "$S/run-tests.log")"
}
