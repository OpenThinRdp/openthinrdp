# Shared by every scenario: failures, waits and checks. Sourced, never run.
# A scenario fails with "fail"; "notrun" is a failure too: a check that could not run is never a pass.
say(){ echo "[$(date +%T)] $*"; }
fail(){ say "FAIL: $*"; echo "$*" > "$S/reason"; exit 1; }
notrun(){ say "NOT RUN: $*"; echo "$*" > "$S/reason"; exit 3; }
# waitfor LIMIT_SECONDS COMMAND...: until the command succeeds; returns 1 at the limit
waitfor(){ local end=$((SECONDS + $1)); shift
  until "$@" >/dev/null 2>&1; do [ $SECONDS -lt "$end" ] || return 1; sleep 1; done; }
# need LIMIT "what" COMMAND...: waitfor that fails the scenario
need(){ local limit=$1 what=$2; shift 2; waitfor "$limit" "$@" || fail "not within $limit s: $what"; say "ok: $what"; }
# check "what" COMMAND...: now
check(){ local what=$1; shift; "$@" >/dev/null 2>&1 || fail "$what"; say "ok: $what"; }
free_port(){ python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
