#!/bin/bash
# Loss on every packet from the session host, step by step, on the running bench session (session.sh).
# Usage: ramp.sh <seconds per step> <percent> [<percent>...]   ->  ramp.log; stops when the session ends.
set -eo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
NAME=${NAME:-bench}
LOG=$DIR/ramp.log
RUN=/run/openthinrdp-bench
[ ! -L "$RUN" ] && [ "$(stat -c %u "$RUN")" = 0 ] || {
  echo "$RUN is missing, a link or not root's: start session.sh first" >&2; exit 1
}
P=$(cat "$RUN/bench-$NAME.pid")
DUR=$1; shift
echo "start $(date +%T), session $NAME pid $P" >"$LOG"
for pct in "$@"; do
  # pipefail: a failed line.sh is the status of this line, not hidden behind sed
  "$DIR/line.sh" loss "$pct" 2>&1 | sed "s/^/$(date +%T) $pct%: /" >>"$LOG"
  for s in $(seq 1 "$DUR"); do
    kill -0 "$P" 2>/dev/null || {
      echo "$(date +%T) SESSION ENDED at $pct%" >>"$LOG"; break 2
    }
    sleep 1
  done
  kill -0 "$P" 2>/dev/null && echo "$(date +%T) $pct%: session still up after $DUR s" >>"$LOG"
done
grep -aE 'rdpudp_fail|broke down|BIO_read|ERRCONNECT' "$RUN/bench-$NAME.log" | tail -3 >>"$LOG" || true
"$DIR/line.sh" off >>"$LOG"
echo "end $(date +%T)" >>"$LOG"
