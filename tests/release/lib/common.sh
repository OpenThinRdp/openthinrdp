# Shared by every scenario: failures, waits and checks. Sourced, never run.
# A scenario fails with "fail"; "notrun" is a failure too: a check that could not run is never a pass.
# shellcheck source=../../lib-absent.sh
. "$(dirname "${BASH_SOURCE[0]}")/../../lib-absent.sh"
say() { echo "[$(date +%T)] $*"; }
fail() {
  say "FAIL: $*"
  echo "$*" >"$S/reason"; exit 1
}
notrun() {
  say "NOT RUN: $*"
  echo "$*" >"$S/reason"; exit 3
}
# waitfor LIMIT_SECONDS COMMAND...: until the command succeeds; returns 1 at the limit
waitfor() {
  local end=$((SECONDS + $1)); shift
  until "$@" >/dev/null 2>&1; do
    [ $SECONDS -lt "$end" ] || return 1
    sleep 1
  done
}
# need LIMIT "what" COMMAND...: waitfor that fails the scenario
need() {
  local limit=$1 what=$2; shift 2
  waitfor "$limit" "$@" || fail "not within $limit s: $what"
  say "ok: $what"
}
# check "what" COMMAND...: now
check() {
  local what=$1; shift
  "$@" >/dev/null 2>&1 || fail "$what"
  say "ok: $what"
}
# leftovers FOLDER: the VM of a scenario folder still running is stopped, and every disk it connected (qemu-nbd) is
# disconnected, also when the scenario was killed before it could do it. Only what was started for that folder.
leftovers() {
  local s=${1:?} p f d
  p=$(cat "$s/vm.pid" 2>/dev/null) || p="" # no VM in this scenario
  if [ -n "$p" ] && tr '\0' ' ' 2>/dev/null <"/proc/$p/cmdline" |
    grep -q '^qemu-system.* -name otr-release '; then kill -9 "$p" 2>/dev/null; fi
  ! mountpoint -q "$s/mnt" || sudo -n umount "$s/mnt"
  while read -r f; do
    for p in $(pgrep -f -- "^qemu-nbd .*-c /dev/nbd[0-9]+ $f\$"); do
      d=$(tr '\0' '\n' <"/proc/$p/cmdline" | grep -m1 '^/dev/nbd')
      sudo -n qemu-nbd -d "$d" >/dev/null
    done
  done < <(cat "$s/nbd.files" 2>/dev/null)
  [ ! -d "$s/gpg" ] || gpgconf --homedir "$s/gpg" --kill all
}
free_port() { python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
