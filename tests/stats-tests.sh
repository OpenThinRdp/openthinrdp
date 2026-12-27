# Tests of anonymous data and diagnostics. Sourced by run-tests.sh (ok, $OTR).
# --- anonymous data: full by default, errors only, off; what each sends; nothing reaches PostHog (a local stand-in)
# has_all TEXT EVENT ITEM...: every item is a line "EVENT ITEM" of TEXT; the missing ones are named
has_all() {
  local s=$1 e=$2 x m=""; shift 2
  for x in "$@"; do printf "%s
" "$s" | grep -Fqx "$e $x" || m="$m [$x]"; done
  [ -z "$m" ] || echo "missing:$m"
  [ -z "$m" ]
}
ok "anonymous data: full by default; on is full, no is off, errori is errors (save-config)" \
  '[ "$(cfg ANON_STATS)" = full ] && printf "ANON_STATS=No\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=off" && printf "ANON_STATS=on\n" > "$T" &&
    $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=full" &&
  printf "ANON_STATS=Errori\n" > "$T" && $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=errors"'
ok "anonymous data: a near miss of off (of, nope) is refused when saved" '( for w in of nope offf;
  do printf "ANON_STATS=$w\n" > "$T"; $OTR/save-config.sh "$T" --print >/dev/null 2>&1 && exit 1; done; true )'
cp "$OTR_EVENTS" /tmp/events.keep
: >$OTR_EVENTS
SP=$("$OTR/run" stats --print)
AK='version|freerdp|model|cpu|ram_gb|arch|mode|language|first|wifi_adapter|wifi_networks|tpm|managed|setup|target|'\
'gateway|vpn|update_from|transport|remember_password|wake_on_lan|bluetooth_paired|network|web|browser|monitors|'\
'resolution_class|resolution_setting|scale_setting|usb|live_saved_settings|live_persistence|alongside_windows|'\
'sessions|days_used|session_hours|sessions_udp|sessions_tcp|latency_ms|signin_s|signin_broker_s|signin_vm_s|'\
'signin_windows_s|start_to_signin_s|problems'
ok "anonymous data, full: one week event, listed items only, no address or name; no problem, no error event" \
  '[ -n "$SP" ] &&
  lacks "$SP" -vE "^otr_week ($AK)=" && printf "%s\n" "$SP" |
    grep -qx "otr_week problems=0" && printf "%s\n" "$SP" | grep -qx "otr_week sessions=0" &&
  lacks "$SP" "^otr_errors" && lacks "$SP" -E "([0-9]{1,3}\.){3}[0-9]{1,3}|([0-9a-f]{2}:){5}[0-9a-f]{2}|$(hostname)"'
ok "anonymous data, errors only: nothing at all in a week with no problem" \
  'OTR_STATS_ANON=errors silent $OTR/run stats --print && OTR_STATS_ANON=off silent $OTR/run stats --print'
# a feature in beta on (the sign-in with a PIN): full whatever is chosen, while it is on
cp "$OTR_CONF" /tmp/conf.beta.keep
printf 'SIGNIN=pin\n' >>$OTR_CONF
SPB=$(OTR_STATS_ANON=off "$OTR/run" stats --print)
cp /tmp/conf.beta.keep "$OTR_CONF"
ok "anonymous data: a feature in beta on (SIGNIN=pin) sends full even with off chosen; with the password, off holds" \
  'printf "%s\n" "$SPB" | grep -q "^otr_week " && OTR_STATS_ANON=off silent $OTR/run stats --print'
# how the device was used and how fast it was: numbers from its event log, medians
n=$(date '+%Y-%m-%d %H:%M:%S')
{
  echo "$n sign-in screen ready 41 s after power on"
  echo "$n sign-in of mario.rossi: 2.0 s (broker 1.0 s, VM 0.5 s, Windows 0.5 s)"
  echo "$n session of mario.rossi opened (broker srv-secret.example)"
  echo "$n session quality of mario.rossi: latency 10.0 ms (max 20.0 ms), 900 kbit/s average (peak 4000 kbit/s), 25 \
min, over UDP"
  echo "$n sign-in of mario.rossi: 4.0 s (broker 2.0 s, VM 1.0 s, Windows 1.0 s)"
  echo "$n session of mario.rossi opened (broker srv-secret.example)"
  echo "$n session quality of mario.rossi: latency 30.0 ms (max 60.0 ms), 500 kbit/s average (peak 2000 kbit/s), 300 \
s, over TCP"
} >$OTR_EVENTS
SPU=$("$OTR/run" stats --print)
ok "anonymous data, full: sessions, days, hours, UDP/TCP, latency, sign-in steps, start time; nothing of messages" \
  'has_all "$SPU" otr_week sessions=2 days_used=1 session_hours=0.5 sessions_udp=1 sessions_tcp=1 latency_ms=20.0 '\
'signin_s=3.0 signin_broker_s=1.5 signin_vm_s=0.8 signin_windows_s=0.8 start_to_signin_s=41 &&lacks "$SPU" -i "mario\|srv-secret"'
# problems: counted by kind, with the exit code; older than the last send left out; users and servers never leave
{
  echo "2000-01-01 00:00:00 software update 0.0.1 FAILED (code 1): old"
  echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (5 bytes waiting), killed (session-hang.log)"
  echo "$n session of mario.rossi DROPPED after 2 min (error 145, code 145): reconnecting - [x]: srv-secret.example"
  echo "$n session of mario.rossi DROPPED after 5 min (network lost, code 147): reconnecting"
  echo "$n session of mario.rossi ended after 45 min (VM shutting down, code 255)"
  echo "$n session of mario.rossi DROPPED after 50 min (VM restarting, code 255): reconnecting - \
[rdp_set_error_info]: ERRINFO_UNKNOWN [0x0001001A]"
  echo "$n attempt 1 for mario.rossi on srv-secret.example failed after 3s (code 131, ERRCONNECT_X): refused"
  echo "$n connection of mario.rossi: no desktop after 150 s, stopped"
  echo "$n access: via=broker phase=broker outcome=failed reason=BROKER_STUCK ntstatus=0x00000000 statuses=0 \
last_status=0x0 attempts=2 waited=5 wol=no again=no times=reachable:1,login:2"
  echo "$n access: via=direct phase=desktop outcome=ok reason=- ntstatus=0x00000000 statuses=0 last_status=0x0 \
attempts=1 waited=0 wol=no again=no times=-"
} >$OTR_EVENTS
SP=$("$OTR/run" stats --print)
SPE=$(OTR_STATS_ANON=errors "$OTR/run" stats --print)
ok "anonymous data: what went wrong by kind and code, with version and model; nothing of the messages" \
  'has_all "$SP" otr_errors e_session_frozen=1 e_session_dropped=3 e_connect_timeout=1 '\
'"detail=session-dropped 145" "detail=session-dropped 147" "detail=session-dropped vm-restart" '\
'"version=$(cat $OTR/VERSION)" &&printf "%s\n" "$SP" |
  grep -qx "otr_week problems=3" && lacks "$SP" "connect.failed" &&
  lacks "$SP" "update_failed" && lacks "$SP" -i "mario\|srv-secret\|ERRCONNECT\|refused"'
ok "anonymous data: an event for each access, with its phase and reason; of those at errors only the failed ones" \
  'has_all "$SP" otr_access/1 reason=BROKER_STUCK s_login=2 wait_s=5 && has_all "$SP" otr_access/2 outcome=ok &&
  has_all "$SPE" otr_access/1 outcome=failed && lacks "$SPE" "outcome=ok"'
ok "anonymous data, errors only: the same error event, and no week event" 'printf "%s\n" "$SPE" |
  grep -qx "otr_errors e_session_dropped=3" && lacks "$SPE" "^otr_week" &&
  [ "$(printf "%s\n" "$SP" | grep "^otr_errors")" = "$(printf "%s\n" "$SPE" | grep "^otr_errors")" ]'
# with what went wrong, how the device is connected and what kind of target it has: words of ours, never a name or an
# address
mkdir -p /tmp/netbin
cp "$OTR_CONF" /tmp/conf.place.keep
printf '%s\n' '#!/bin/sh' '[ "$*" = "-4 route show default" ] && { [ -z "$DEV" ] || echo "default via 192.0.2.1 dev '\
'$DEV"; exit 0; }' 'exec /sbin/ip "$@"' >/tmp/netbin/ip
printf '%s\n' '#!/bin/sh' '[ "$*" = /sys/class/net ] && { echo lo; echo eth9; echo wlp3s0; exit 0; }' \
  'exec /bin/ls "$@"' >/tmp/netbin/ls
chmod +x /tmp/netbin/ip /tmp/netbin/ls
place_of() {
  {
    grep -vE '^(BROKER|LOAD_BALANCE_INFO)=' /tmp/conf.place.keep
    printf '%s' "$2"
  } >$OTR_CONF
  DEV=$1 PATH=/tmp/netbin:$PATH OTR_STATS_ANON=errors "$OTR/run" stats --print |
    grep -E '^otr_errors (network|target)=' | sort | cut -d' ' -f2 | tr '\n' ' '
}
PA=$(place_of eth9 $'BROKER=srv-secret.example\nLOAD_BALANCE_INFO=tsv://x\n')
PB=$(place_of wlp3s0 $'BROKER=192.0.2.9\n')
PC=$(place_of "" "")
cp /tmp/conf.place.keep "$OTR_CONF"
rm -rf /tmp/netbin
ok "anonymous data: with what went wrong, cable or Wi-Fi and a broker or one PC (never which)" \
  '[ "$PA" = "network=cable target=broker " ] && [ "$PB" = "network=wifi target=pc " ] &&
  [ "$PC" = "network=none target=none " ] || { echo "[$PA] [$PB] [$PC]"; false; }'
# the hardware test: the names of the checks that failed and of the firmware missing, never what a check found
mkdir -p "$OTR_LOG"
cp "$OTR_LOG/selftest.md" /tmp/selftest.keep 2>/dev/null
printf '%s\n' '### Network' '- `FAIL` **IP address**: none on the main card (192.0.2.77 expected)' \
  '- `FAIL` **DNS**: names do not resolve' \
  '- `WARN` **Sound**: no sound card' '- `WARN` **Internet**: GitHub not reachable' \
  '- `WARN` **Missing firmware**: firmware: failed to load iwlwifi-8265-36.ucode (-2);firmware load for '\
'i915/kbl_dmc_ver1_04.bin failed with error -2;' >"$OTR_LOG/selftest.md"
SPN=$("$OTR/run" stats --print | grep "^otr_errors")
echo "$n hardware test: 20 OK, 3 warnings, 2 problems" >$OTR_EVENTS
SPH=$("$OTR/run" stats --print | grep "^otr_errors")
ok "anonymous data: hardware test: failed check names, sound/graphics missing, firmware files; no address; none unrun" \
  'has_all "$SPH" otr_errors "detail=hardware-test-fail ip-address" "detail=hardware-test-fail dns" '\
'"detail=hardware-test-warn sound" "detail=missing-firmware iwlwifi-8265-36.ucode" "detail=missing-firmware '\
'i915_kbl_dmc_ver1_04.bin" e_hardware_test_fail=2 &&lacks "$SPH" -i "192.0.2\|internet\|github" &&
  lacks "$SPN" "hardware-test"'
# the hardware report, once per run of the test: each check by its name and result, the network, graphics and
# sound cards by their PCI ids and drivers, the kernel; nothing of the network or the device that identifies it
SPW=$("$OTR/run" stats --print | grep "^otr_hardware")
ok "anonymous data: the hardware report (otr_hardware) of the test, by check names, PCI ids and kernel; no address" \
  'printf "%s\n" "$SPW" | grep -qx "otr_hardware t_ip_address=FAIL" &&
  printf "%s\n" "$SPW" | grep -qx "otr_hardware t_sound=WARN" && printf "%s\n" "$SPW" |
    grep -q "^otr_hardware kernel=" && lacks "$SPW" -E "192\.0\.2|([0-9a-f]{2}:){5}"'
ok "anonymous data: the hardware report is sent with every level but off, and not again once sent" \
  '[ -n "$(OTR_STATS_ANON=errors $OTR/run stats --print | grep "^otr_hardware")" ] &&
  OTR_STATS_ANON=off silent $OTR/run stats --print'
if [ -f /tmp/selftest.keep ]; then mv /tmp/selftest.keep "$OTR_LOG/selftest.md"; else rm -f "$OTR_LOG/selftest.md"; fi
echo "$n watchdog: FreeRDP received nothing over UDP for 75 s while it sent 40 datagrams, killed: TCP until the \
device restarts (session-hang.log)" >$OTR_EVENTS
echo "$n power off with a session still open (FreeRDP 123): its threads in session-hang.log, its log in \
last-session.log" >>$OTR_EVENTS
SP=$("$OTR/run" stats --print | grep "^otr_errors")
ok "anonymous data: a UDP stall and a power off in a session are kinds of their own" 'printf "%s\n" "$SP" |
  grep -qx "otr_errors e_udp_stalled=1" &&
  printf "%s\n" "$SP" | grep -qx "otr_errors e_switched_off_in_session=1" && lacks "$SP" session_frozen'
# the help to connect: why a computer could not be reached, the check after saving, a sign-in refused and
# a connection that worked after the help, by kind; never the computer or the user
{
  echo "$n connection check of 192.0.2.5: rdp-off"
  echo "$n connection help shown (connect): rdp-off"
  echo "$n connection check after saving: name"
  echo "$n sign-in refused for mario.rossi (code 134)"
  echo "$n connected after the connection help (rdp-off)"
} >$OTR_EVENTS
SP=$("$OTR/run" stats --print | grep "^otr_errors")
ok "anonymous data: cannot-connect, setup-check, sign-in-refused, connected-after-help by kind; no computer or user" \
  'has_all "$SP" otr_errors e_cannot_connect=1 "detail=cannot-connect rdp-off" e_setup_check=1 "detail=setup-check '\
'name" e_sign_in_refused=1 "detail=sign-in-refused 134" e_connected_after_help=1 "detail=connected-after-help '\
'rdp-off" &&
  lacks "$SP" -i "192.0.2\|mario"'
echo "$n connection check after saving: rdp-answers" >$OTR_EVENTS
ok "anonymous data: the check after saving that finds the computer answering is the good outcome, not a problem" \
  'o=$($OTR/run stats --print); r=$?; [ $r = 0 ] && [ -n "$o" ] && lacks "$o" "setup-check"'
# the first desktop of the device: once, with the minutes from its first start, the attempts that failed and the help
# seen; a device that had a desktop before its version (an update) sends nothing; --print changes nothing
FS=/var/lib/openthinrdp/stats-first-connection
rm -f "$FS"
t0=$(date -d "$n 7 minutes ago" '+%Y-%m-%d %H:%M:%S')
{
  echo "$t0 sign-in screen ready 30 s after power on"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 21s (code 147, broker): x"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 3s (code 141, broker): x"
  echo "$n connection help shown (connect): rdp-off"
  echo "$n session of mario.rossi opened (broker pc-casa)"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 3s (code 141, broker): later"
} >$OTR_EVENTS
SPF=$("$OTR/run" stats --print | grep "^otr_first")
ok "anonymous data: first desktop, its minutes, failed attempts before it, help seen; nothing of the messages" \
  'has_all "$SPF" otr_first minutes=7 failed_attempts=2 help=rdp-off "version=$(cat $OTR/VERSION)" &&
  lacks "$SPF" -i "mario\|pc-casa" && OTR_STATS_ANON=errors $OTR/run stats --print |
    grep -q "^otr_first minutes=7" && OTR_STATS_ANON=off silent $OTR/run stats --print &&
  [ ! -f $FS ]'
sed -i "s/^$n session of/2000-01-01 00:00:00 session of/" "$OTR_EVENTS"
ok "anonymous data: a device whose first desktop came before its version sends no first desktop" \
  'o=$($OTR/run stats --print); r=$?; [ $r = 0 ] && [ -n "$o" ] && lacks "$o" "^otr_first" && [ ! -f $FS ]'
ok "the QR codes of the help: one per case, each a picture" '( for k in name off rdp-off far rdp-answers password;
  do [ "$(head -c 4 $OTR/help/qr-$k.png | tail -c 3)" = PNG ] || exit 1; done )'
: >$OTR_EVENTS
# a local server in place of PostHog records what really arrives (one JSON request per send)
SB=$(mktemp -d)
rm -f /var/lib/openthinrdp/stats-sent
posthog_stand_in 18099
const "$OTR/otr/stats.py" URL "\"$GU\""
printf 'ANON_STATS=off\n' >$OTR_CONF
"$OTR/run" stats
ok "anonymous data: off = nothing sent" '[ ! -e "$SB/sent" ] && [ ! -e /var/lib/openthinrdp/stats-sent ]'
: >$OTR_CONF
"$OTR/run" stats
ok "anonymous data: a new device that has not chosen sends Full, on by default with nothing asked" '[ "$(sent)" = 1 ] &&
  [ -e /var/lib/openthinrdp/stats-sent ]'
rm -f /var/lib/openthinrdp/stats-sent
: >"$SB/sent"
printf 'ANON_STATS=full\n' >$OTR_CONF
"$OTR/run" stats
n1=$(sent)
"$OTR/run" stats
ok "anonymous data: full = one request to PostHog the first time, then not again within the week" '[ "$n1" = 1 ] &&
  [ "$(sent)" = 1 ] && [ -e /var/lib/openthinrdp/stats-sent ]'
ok "anonymous data: request: public project key, random id, no person profile, place left to PostHog (no address)" \
  'python3 -c "
import json, sys, re
b = json.loads(open(sys.argv[1]).readline())
e = b[\"batch\"][0]; p = e[\"properties\"]
assert b[\"api_key\"].startswith(\"phc_\") and e[\"event\"] == \"otr_week\"
assert re.fullmatch(r\"[0-9a-f-]{36}\", e[\"distinct_id\"])
assert p[\"\$process_person_profile\"] is False and \"\$geoip_disable\" not in p and isinstance(p[\"ram_gb\"], int)
" "$SB/sent"'
# the anonymous id of the device: made at the first send, the same in every send after, gone when the data are turned
# off
dids() { python3 -c 'import json, sys; print(" ".join(json.loads(l)["batch"][0]["distinct_id"] for l in '\
'open(sys.argv[1])))' "$SB/sent";
  }
AF=/var/lib/openthinrdp/anon-id
ok "anonymous data: a send's id is the random UUID kept on the device, made at first send, nothing from hardware" \
  '[ "$(dids)" = "$(cat $AF)" ] &&
  [[ $(cat $AF) =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ ]]'
ID1=$(cat "$AF")
rm -f /var/lib/openthinrdp/stats-sent
: >"$SB/sent"
"$OTR/run" stats
ok "anonymous data: the next send, days later, has the same id (a device can be followed over time)" \
  '[ "$(dids)" = "$ID1" ] && [ "$(cat $AF)" = "$ID1" ]'
rm -f /var/lib/openthinrdp/stats-sent
printf 'ANON_STATS=off\n' >$OTR_CONF
"$OTR/run" stats
ok "anonymous data: turning them off deletes the id" '[ ! -e $AF ] && [ ! -e /run/openthinrdp/stats/anon-id ]'
printf 'ANON_STATS=full\n' >$OTR_CONF
: >"$SB/sent"
"$OTR/run" stats
ok "anonymous data: turned on again, the device has a new id" '[ -n "$(dids)" ] && [ "$(dids)" = "$(cat $AF)" ] &&
  [ "$(cat $AF)" != "$ID1" ]'
# the disk does not take the stamps (full: touch cannot create a missing file): the same data must not go again at every
# report
unwritable() { for f; do
  rm -f "$f"
  ln -s /proc/no-such-dir/stamp "$f"
done; }
writable() {
  for f; do rm -f "$f"; done
  rm -rf /run/openthinrdp/stats
}
SL=/var/lib/openthinrdp
writable "$SL/stats-sent" "$SL/stats-version" "$SL/stats-errors-sent" "$SL/stats-errors-checked"
unwritable "$SL/stats-sent" "$SL/stats-version"
: >"$SB/sent"
"$OTR/run" stats
n1=$(sent)
"$OTR/run" stats
"$OTR/run" stats
ok "anonymous data: stamps the disk does not take are kept in memory: the week goes once, not at every report" \
  '[ "$n1" = 1 ] && [ "$(sent)" = 1 ] && [ -f /run/openthinrdp/stats/stats-sent ] &&
  [ "$(cat /run/openthinrdp/stats/stats-version)" = "$(cat $OTR/VERSION)" ]'
writable "$SL/stats-sent" "$SL/stats-version"
"$OTR/run" stats
ok "anonymous data: the disk taking the stamps again, the copy in memory goes" '[ -f $SL/stats-sent ] &&
  [ ! -e /run/openthinrdp/stats/stats-sent ]'
printf 'ANON_STATS=errors\n' >$OTR_CONF
n=$(date '+%Y-%m-%d %H:%M:%S')
echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (5 bytes waiting), killed (session-hang.log)" \
  >$OTR_EVENTS
writable "$SL/stats-errors-sent" "$SL/stats-errors-checked"
touch -d '1 hour ago' "$SL/stats-sent"
unwritable "$SL/stats-errors-sent"
: >"$SB/sent"
"$OTR/run" stats
n1=$(sent)
echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (9 bytes waiting), killed" >>$OTR_EVENTS
rm -f "$SL/stats-errors-checked"
"$OTR/run" stats
rm -f "$SL/stats-errors-checked"
"$OTR/run" stats
ok "anonymous data: the errors are not sent again every few minutes when their stamp cannot be written" \
  '[ "$n1" = 1 ] && [ "$(sent)" = 1 ] && [ -f /run/openthinrdp/stats/stats-errors-sent ]'
writable "$SL/stats-errors-sent" "$SL/stats-errors-checked"
: >$OTR_EVENTS
# the disk full is said in the errors, once a day, with nothing else; a disk with room says nothing
spf() {
  const "$OTR/otr/disk.py" RESERVE "$1"
  OTR_STATS_ANON=errors "$OTR/run" stats --print
  const_back "$OTR/otr/disk.py"
}
SPD=$(spf 999999999)
SPG=$(spf 0)
touch "$SL/stats-errors-sent"
SPR=$(spf 999999999)
rm -f "$SL/stats-errors-sent"
ok "anonymous data: full disk: one error property (disk_full=yes), once a day, no details; with room, nothing" \
  'printf "%s\n" "$SPD" | grep -qx "otr_errors disk_full=yes" &&
  lacks "$SPD" "^otr_errors \(e_\|detail\)" && [ -z "$SPG" ] && [ -z "$SPR" ]'
: >$OTR_CONF
rm -f /var/lib/openthinrdp/stats-sent
: >"$SB/sent"
printf 'ANON_STATS=errors\n' >$OTR_CONF
"$OTR/run" stats
ok "anonymous data, errors only: a week with no problem sends nothing and counts as checked" '[ "$(sent)" = 0 ] &&
  [ -e /var/lib/openthinrdp/stats-sent ]'
# a new device: its first data with its own setting, before the central settings (ANON_STATS=off there) are applied
rm -f /var/lib/openthinrdp/stats-sent
: >"$SB/sent"
printf 'ANON_STATS=off\n' >$OTR_CONF
OTR_STATS_ANON=full "$OTR/run" stats
ok "anonymous data: a new device sends its first data with its own setting, before the central off arrives" \
  '[ "$(sent)" = 1 ]'
rm -f /var/lib/openthinrdp/stats-sent
: >"$SB/sent"
: >$OTR_CONF
# the hardware report really sent: once per run of the test (its stamp), not again at the next report
# the send looks only when the event log is newer than the last look: made newer before each run
ev5() { touch -d "@$(($(date +%s) + 5))" "$OTR_EVENTS"; }
cp "$OTR_LOG/selftest.md" /tmp/selftest.keep2 2>/dev/null
printf '%s\n' '### Network' '- `FAIL` **IP address**: none' >"$OTR_LOG/selftest.md"
rm -f "$SL/stats-hardware-sent"
printf 'ANON_STATS=full\n' >$OTR_CONF
: >"$SB/sent"
ev5
"$OTR/run" stats
h1=$(grep -o otr_hardware "$SB/sent" | wc -l)
ev5
"$OTR/run" stats
h2=$(grep -o otr_hardware "$SB/sent" | wc -l)
touch "$OTR_LOG/selftest.md"
sleep 1
touch "$OTR_LOG/selftest.md"
ev5
"$OTR/run" stats
h3=$(grep -o otr_hardware "$SB/sent" | wc -l)
if [ -f /tmp/selftest.keep2 ]; then mv /tmp/selftest.keep2 "$OTR_LOG/selftest.md"; else rm -f "$OTR_LOG/selftest.md"; fi
ok "anonymous data: the hardware report goes out once per test run: not at the next report, again after a new run" \
  '[ "$h1" -gt 0 ] && [ "$h2" = "$h1" ] && [ "$h3" -gt "$h2" ]'
touch "$OTR_EVENTS"
kill "$GS" 2>/dev/null
wait "$GS" 2>/dev/null
posthog_stand_in 18099 hang-up
rm -f /var/lib/openthinrdp/stats-sent
: >"$SB/sent"
printf 'ANON_STATS=full\n' >$OTR_CONF
"$OTR/run" stats
ok "anonymous data: no answer to a send that arrived = not marked as sent" \
  '[ "$(sent)" = 1 ] && [ ! -e /var/lib/openthinrdp/stats-sent ]'
# after a send that failed, not tried again for an hour: that hour is over
touch -d "@$(($(date +%s) - 3601))" /var/lib/openthinrdp/stats-failed
"$OTR/run" stats
ok "anonymous data: and it is sent again at the next report after an hour" '[ "$(sent)" = 2 ]'
kill "$GS" 2>/dev/null
wait "$GS" 2>/dev/null
: >$OTR_CONF
ok "nothing of the client calls curl (not in the image)" \
  'none -nE "^[^#]*\bcurl " $OTR/*.sh $OTR/lib/*.sh && none -rnE --include="*.py" "[\"\x27]curl[\"\x27 ]" $OTR/otr'
rm -rf "$SB" /var/lib/openthinrdp/stats-sent
mv /tmp/events.keep "$OTR_EVENTS"

# --- diagnostics (diag-bundle.sh): one file for the administrator, without the secrets; asked by the manager
cp -a "$OTR_CONF" /tmp/conf.keep3
printf 'WIFI_PSK=supersecretpsk\nEAP_PASSWORD=hunter2pw\nSETTINGS_PIN_SHA256=abcabc\nDEFAULT_USER=mario\n' >>$OTR_CONF
echo "$(date '+%F %T') an event" >>$OTR_EVENTS
echo "$(date '+%F %T') kiosk page: opening https://dash.example.test/?token=eventtoken77&x=1" >>$OTR_EVENTS
rm -rf "$OTR_LIB/diag" /tmp/db
DB=$("$OTR/diag-bundle.sh" requested)
mkdir -p /tmp/db
tar -xzf "$DB" -C /tmp/db 2>/dev/null
ok "diagnostics: one file with summary, events, journal and settings; passwords, keys and PIN removed, names kept" \
  '[ -f /tmp/db/summary.txt ] && grep -q "an event" /tmp/db/events.log &&
  [ -f /tmp/db/journal-this-start.txt ] && grep -qx "WIFI_PSK=(removed)" /tmp/db/settings.txt &&
    grep -qx "EAP_PASSWORD=(removed)" /tmp/db/settings.txt &&
  grep -qx "SETTINGS_PIN_SHA256=(removed)" /tmp/db/settings.txt &&
    none -rE "supersecretpsk|hunter2pw|abcabc" /tmp/db && grep -qx "DEFAULT_USER=mario" /tmp/db/settings.txt &&
  [ "$(stat -c %a "$DB")" = 600 ]'
ok "diagnostics: a token in a web address of the events is removed too, the rest of the line stays" \
  'grep -q "kiosk page: opening https://dash.example.test/?token=(removed)&x=1" /tmp/db/events.log &&
  none -r eventtoken77 /tmp/db'
"$OTR/diag-bundle.sh" watchdog >/dev/null
"$OTR/diag-bundle.sh" watchdog >/dev/null
ok "diagnostics: an automatic one (a frozen session) at most once an hour" '[ $(ls $OTR_LIB/diag/*-watchdog.tar.gz |
  wc -l) -eq 1 ] && grep -q "diagnostics collected (watchdog)" $OTR_EVENTS'
# every file of a secret of the device with a mark of its own, plain and sealed: none may be anywhere in the bundle
# (secret.PLAIN is the list of the device, so a new secret is covered by being in it)
MARKED=$(python3 -c 'import sys; sys.path.insert(0, "/opt/openthinrdp")
from otr import secret
from otr.settings import pin
from otr.signin import people
each = list(secret.PLAIN.values()) + [secret.SEALED / f"{n}.cred" for n in secret.PLAIN]
each += [secret.MEMORY / n for n in secret.PLAIN] + [pin.OWN, pin.SITE, people.PEOPLE / "anna/key"]
for n, file in enumerate(each):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.unlink(missing_ok=True)
    file.write_text(f"LEAKMARK{n}\n")
print(len(each))')
chmod 755 "$OTR_LIB/diag" # a bundle folder left open is shut again
DB=$("$OTR/diag-bundle.sh" requested)
rm -rf /tmp/db
mkdir -p /tmp/db
tar -xzf "$DB" -C /tmp/db 2>/dev/null
ok "diagnostics: nothing of any file of a secret is in any file of the bundle" '[ $MARKED -ge 40 ] &&
  [ -s /tmp/db/settings.txt ] && none -r LEAKMARK /tmp/db'
ok "diagnostics: the folder of the bundles is for root only" '[ "$(stat -c %a $OTR_LIB/diag)" = 700 ]'
# (the request and the sending: update-cut-tests.sh runs report_send)
cp -a /tmp/conf.keep3 "$OTR_CONF"
rm -f /tmp/conf.keep3
rm -f "$OTR_PIN" "$OTR_PIN_SITE"
rm -rf "$OTR_LIB/diag" /tmp/db
