# Tests of the anonymous data of what went wrong, sent at once. Sourced by run-tests.sh (ok, $OTR).
# --- what went wrong, sent at once
cp "$OTR_EVENTS" /tmp/events.keep
: >$OTR_EVENTS
L=/var/lib/openthinrdp
SB=$(mktemp -d)
posthog_stand_in 18098
const "$OTR/otr/stats.py" URL "\"$GU\""
# the names of the events of the last request
evs() {
  python3 -c "import json, sys
print(' '.join(e['event'] for e in json.loads(open(sys.argv[1]).read().splitlines()[-1])['batch']))" "$SB/sent"
}
# events count by the second: the stamps of the last look and send are stood back instead of waiting for the next one
later() { touch -c -d "-2 sec" "$L/stats-sent" "$L/stats-errors-checked" "$L/stats-errors-sent"; }
drop() { echo "$(date '+%F %T') session of u DROPPED after 5 s (error 147, code 147): x" >>$OTR_EVENTS; }
rm -f "$L/stats-sent" "$L/stats-version" "$L/stats-errors-sent" "$L/stats-errors-checked"
printf 'ANON_STATS=full\n' >$OTR_CONF
"$OTR/run" stats
ok "anonymous data: the first week sent, its version kept" '[ "$(sent)" = 1 ] &&
  [ "$(cat $L/stats-version)" = "$(cat $OTR/VERSION)" ]'
touch -d "-5 sec" "$L/stats-sent"
later
drop
"$OTR/run" stats
ok "anonymous data: an error sent at once, alone (no week)" '[ "$(sent)" = 2 ] && [ "$(evs)" = otr_errors ]'
later
drop
"$OTR/run" stats
ok "anonymous data: another error within 10 minutes waits" '[ "$(sent)" = 2 ]'
touch -d "-11 min" "$L/stats-errors-sent"
"$OTR/run" stats
ok "anonymous data: after 10 minutes the waiting error is sent" '[ "$(sent)" = 3 ] && [ "$(evs)" = otr_errors ]'
"$OTR/run" stats
ok "anonymous data: nothing new, nothing sent" '[ "$(sent)" = 3 ]'
echo 0.0.1 >$L/stats-version
"$OTR/run" stats
ok "anonymous data: after an update the week is sent at once" '[ "$(sent)" = 4 ] && [ "$(evs)" = otr_week ] &&
  [ "$(cat $L/stats-version)" = "$(cat $OTR/VERSION)" ]'
rm -f "$L/stats-version"
"$OTR/run" stats
ok "anonymous data: a device with no version sent yet (stamp of the week, no version) sends its week at once" \
  '[ "$(sent)" = 5 ]'
printf 'ANON_STATS=errors\n' >$OTR_CONF
later
touch -d "-11 min" "$L/stats-errors-sent"
drop
"$OTR/run" stats
ok "anonymous data, errors only: the error at once too" '[ "$(sent)" = 6 ] && [ "$(evs)" = otr_errors ]'
rm -f "$L/stats-first-connection"
later
touch -d "-11 min" "$L/stats-errors-sent"
echo "$(date '+%F %T') session of u opened (broker x)" >>$OTR_EVENTS
"$OTR/run" stats
ok "anonymous data: the first desktop sent at once, then marked" '[ "$(sent)" = 7 ] && evs | grep -qw otr_first &&
  [ -f $L/stats-first-connection ]'
later
touch -d "-11 min" "$L/stats-errors-sent"
drop
"$OTR/run" stats
ok "anonymous data: the first desktop never again" '[ "$(sent)" = 8 ] && lacks "$(evs)" -w otr_first'
kill "$GS" 2>/dev/null
wait "$GS" 2>/dev/null
rm -rf "$SB" "$L/stats-sent" "$L/stats-version" "$L/stats-errors-sent" "$L/stats-errors-checked" \
  "$L/stats-first-connection"
: >$OTR_CONF
mv /tmp/events.keep "$OTR_EVENTS"
