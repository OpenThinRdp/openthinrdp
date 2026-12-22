# Tests of anonymous data and diagnostics. Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its
# order.
# --- anonymous data: full by default, errors only, off; what each sends; nothing reaches PostHog (a local stand-in)
# has_all TEXT EVENT ITEM...: every item is a line "EVENT ITEM" of TEXT; the missing ones are named
. $OTR/lib/netif.sh
has_all(){ local s=$1 e=$2 x m=""; shift 2; for x in "$@"; do printf "%s
" "$s" | grep -Fqx "$e $x" || m="$m [$x]"; done; [ -z "$m" ] || echo "missing:$m"; [ -z "$m" ]; }
ok "anonymous data: full by default; on is full, no is off, errori is errors (save-config)" '[ "$(cfg ANON_STATS)" = full ] && printf "ANON_STATS=No\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=off" && printf "ANON_STATS=on\n" > "$T" && $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=full" &&
  printf "ANON_STATS=Errori\n" > "$T" && $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=errors"'
ok "anonymous data: a near miss of off (of, nope) is refused when saved and read as off, never as full" '( for w in of nope offf; do printf "ANON_STATS=$w\n" > "$T"; $OTR/save-config.sh "$T" --print >/dev/null 2>&1 && exit 1
  [ "$(anon_level $w)" = off ] || exit 1; done; [ "$(anon_level yes)" = full ] )'
cp $OTR_EVENTS /tmp/events.keep; : > $OTR_EVENTS
SP=$($OTR/stats.sh --print)
AK='version|freerdp|model|cpu|ram_gb|arch|mode|language|first|wifi_adapter|wifi_networks|tpm|managed|setup|target|gateway|vpn|update_from|transport|remember_password|wake_on_lan|bluetooth_paired|network|web|browser|monitors|resolution_class|resolution_setting|scale_setting|usb|live_saved_settings|live_persistence|alongside_windows|sessions|days_used|session_hours|sessions_udp|sessions_tcp|latency_ms|signin_s|signin_broker_s|signin_vm_s|signin_windows_s|start_to_signin_s|problems'
ok "anonymous data, full: one week event with only the listed items, no address, no name of the device; a week with no problem has no error event" '[ -n "$SP" ] &&
  ! printf "%s\n" "$SP" | grep -vE "^otr_week ($AK)=" | grep -q . && printf "%s\n" "$SP" | grep -qx "otr_week problems=0" && printf "%s\n" "$SP" | grep -qx "otr_week sessions=0" &&
  ! printf "%s\n" "$SP" | grep -q "^otr_errors" && ! printf "%s\n" "$SP" | grep -qE "([0-9]{1,3}\.){3}[0-9]{1,3}|([0-9a-f]{2}:){5}[0-9a-f]{2}|$(hostname)"'
ok "anonymous data, errors only: nothing at all in a week with no problem" '[ -z "$(OTR_STATS_ANON=errors $OTR/stats.sh --print)" ] && [ -z "$(OTR_STATS_ANON=off $OTR/stats.sh --print)" ]'
# a feature in beta on (the sign-in with a PIN): full whatever is chosen, while it is on
cp $OTR_CONF /tmp/conf.beta.keep; printf 'SIGNIN=pin\n' >> $OTR_CONF
SPB=$(OTR_STATS_ANON=off $OTR/stats.sh --print)
cp /tmp/conf.beta.keep $OTR_CONF
ok "anonymous data: a feature in beta on (SIGNIN=pin) sends full even with off chosen; with the password, off holds" 'printf "%s\n" "$SPB" | grep -q "^otr_week " && [ -z "$(OTR_STATS_ANON=off $OTR/stats.sh --print)" ]'
# how the device was used and how fast it was: numbers from its event log, medians
n=$(date '+%Y-%m-%d %H:%M:%S')
{ echo "$n sign-in screen ready 41 s after power on"
  echo "$n sign-in of mario.rossi: 2.0 s (broker 1.0 s, VM 0.5 s, Windows 0.5 s)"
  echo "$n session of mario.rossi opened (broker srv-secret.example)"
  echo "$n session quality of mario.rossi: latency 10.0 ms (max 20.0 ms), 900 kbit/s average (peak 4000 kbit/s), 25 min, over UDP"
  echo "$n sign-in of mario.rossi: 4.0 s (broker 2.0 s, VM 1.0 s, Windows 1.0 s)"
  echo "$n session of mario.rossi opened (broker srv-secret.example)"
  echo "$n session quality of mario.rossi: latency 30.0 ms (max 60.0 ms), 500 kbit/s average (peak 2000 kbit/s), 300 s, over TCP"; } > $OTR_EVENTS
SPU=$($OTR/stats.sh --print)
ok "anonymous data, full: sessions, days, hours, UDP or TCP, latency, sign-in by step and start time; nothing of the messages" 'has_all "$SPU" otr_week sessions=2 days_used=1 session_hours=0.5 sessions_udp=1 sessions_tcp=1 latency_ms=20.0 signin_s=3.0 signin_broker_s=1.5 signin_vm_s=0.8 signin_windows_s=0.8 start_to_signin_s=41 &&! printf "%s\n" "$SPU" |
  grep -qi "mario\|srv-secret"'
# problems: counted by kind, with the exit code; older than the last send left out; users and servers never leave
{ echo "2000-01-01 00:00:00 software update 0.0.1 FAILED (code 1): old"
  echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (5 bytes waiting), killed (session-hang.log)"
  echo "$n session of mario.rossi DROPPED after 2 min (error 145, code 145): reconnecting - [x]: srv-secret.example"
  echo "$n session of mario.rossi DROPPED after 5 min (network lost, code 147): reconnecting"
  echo "$n session of mario.rossi ended after 45 min (VM shutting down, code 255)"
  echo "$n session of mario.rossi DROPPED after 50 min (VM restarting, code 255): reconnecting - [rdp_set_error_info]: ERRINFO_UNKNOWN [0x0001001A]"
  echo "$n attempt 1 for mario.rossi on srv-secret.example failed after 3s (code 131, ERRCONNECT_X): refused"
  echo "$n connection of mario.rossi: no desktop after 150 s, stopped"; } > $OTR_EVENTS
SP=$($OTR/stats.sh --print)
SPE=$(OTR_STATS_ANON=errors $OTR/stats.sh --print)
ok "anonymous data: what went wrong by kind and code, with version and model; nothing of the messages" 'has_all "$SP" otr_errors e_session_frozen=1 e_session_dropped=3 e_connect_failed=1 e_connect_timeout=1 "detail=session-dropped 145" "detail=session-dropped 147" "detail=session-dropped vm-restart" "detail=connect-failed 131" "version=$(cat $OTR/VERSION)" &&printf "%s\n" "$SP" | grep -qx "otr_week problems=4" &&
  ! printf "%s\n" "$SP" | grep -q "update_failed" && ! printf "%s\n" "$SP" | grep -qi "mario\|srv-secret\|ERRCONNECT\|refused"'
ok "anonymous data, errors only: the same error event, and no week event" 'printf "%s\n" "$SPE" | grep -qx "otr_errors e_session_dropped=3" && ! printf "%s\n" "$SPE" | grep -q "^otr_week" && [ "$(printf "%s\n" "$SP" | grep "^otr_errors")" = "$SPE" ]'
# with what went wrong, how the device is connected and what kind of target it has: words of ours, never a name or an address
mkdir -p /tmp/netbin; cp $OTR_CONF /tmp/conf.place.keep
printf '%s\n' '#!/bin/sh' '[ "$*" = "-4 route show default" ] && { [ -z "$DEV" ] || echo "default via 192.0.2.1 dev $DEV"; exit 0; }' 'exec /sbin/ip "$@"' > /tmp/netbin/ip
printf '%s\n' '#!/bin/sh' '[ "$*" = /sys/class/net ] && { echo lo; echo eth9; echo wlp3s0; exit 0; }' 'exec /bin/ls "$@"' > /tmp/netbin/ls
chmod +x /tmp/netbin/ip /tmp/netbin/ls
place_of(){ { grep -vE '^(BROKER|LOAD_BALANCE_INFO)=' /tmp/conf.place.keep; printf '%s' "$2"; } > $OTR_CONF
  DEV=$1 PATH=/tmp/netbin:$PATH OTR_STATS_ANON=errors $OTR/stats.sh --print | grep -E '^otr_errors (network|target)=' | sort | cut -d' ' -f2 | tr '\n' ' '; }
PA=$(place_of eth9 $'BROKER=srv-secret.example\nLOAD_BALANCE_INFO=tsv://x\n'); PB=$(place_of wlp3s0 $'BROKER=192.0.2.9\n'); PC=$(place_of "" "")
cp /tmp/conf.place.keep $OTR_CONF; rm -rf /tmp/netbin
ok "anonymous data: with what went wrong, cable or Wi-Fi and a broker or one PC (never which)" '[ "$PA" = "network=cable target=broker " ] && [ "$PB" = "network=wifi target=pc " ] && [ "$PC" = "network=none target=none " ] || { echo "[$PA] [$PB] [$PC]"; false; }'
# the hardware test: the names of the checks that failed and of the firmware missing, never what a check found
mkdir -p "$OTR_LOG"; cp "$OTR_LOG/selftest.md" /tmp/selftest.keep 2>/dev/null
printf '%s\n' '### Network' '- `FAIL` **IP address**: none on the main card (192.0.2.77 expected)' '- `FAIL` **DNS**: names do not resolve' \
  '- `WARN` **Sound**: no sound card' '- `WARN` **Internet**: GitHub not reachable' \
  '- `WARN` **Missing firmware**: firmware: failed to load iwlwifi-8265-36.ucode (-2);firmware load for i915/kbl_dmc_ver1_04.bin failed with error -2;' > "$OTR_LOG/selftest.md"
SPN=$($OTR/stats.sh --print | grep "^otr_errors")
echo "$n hardware test: 20 OK, 3 warnings, 2 problems" > $OTR_EVENTS
SPH=$($OTR/stats.sh --print | grep "^otr_errors")
ok "anonymous data: the hardware test by the names of its failed checks, sound or graphics missing and the firmware files; no address, nothing when it did not run" 'has_all "$SPH" otr_errors "detail=hardware-test-fail ip-address" "detail=hardware-test-fail dns" "detail=hardware-test-warn sound" "detail=missing-firmware iwlwifi-8265-36.ucode" "detail=missing-firmware i915_kbl_dmc_ver1_04.bin" e_hardware_test_fail=2 &&! printf "%s\n" "$SPH" | grep -qi "192.0.2\|internet\|github" &&
  ! printf "%s\n" "$SPN" | grep -q "hardware-test"'
# the hardware report, once per run of the test: each check by its name and result, the network, graphics and
# sound cards by their PCI ids and drivers, the kernel; nothing of the network or the device that identifies it
SPW=$($OTR/stats.sh --print | grep "^otr_hardware")
ok "anonymous data: the hardware report (otr_hardware) of the test, by check names, PCI ids and the kernel; no address" 'printf "%s\n" "$SPW" | grep -qx "otr_hardware t_ip_address=FAIL" &&
  printf "%s\n" "$SPW" | grep -qx "otr_hardware t_sound=WARN" && printf "%s\n" "$SPW" | grep -q "^otr_hardware kernel=" && ! printf "%s\n" "$SPW" | grep -qE "192\.0\.2|([0-9a-f]{2}:){5}"'
ok "anonymous data: the hardware report is sent with every level but off, and not again once sent" '[ -n "$(OTR_STATS_ANON=errors $OTR/stats.sh --print | grep "^otr_hardware")" ] &&
  [ -z "$(OTR_STATS_ANON=off $OTR/stats.sh --print)" ]'
if [ -f /tmp/selftest.keep ]; then mv /tmp/selftest.keep "$OTR_LOG/selftest.md"; else rm -f "$OTR_LOG/selftest.md"; fi
# the files a driver only tries before the one it has are not missing (a laptop with its sound working,
# every iwlwifi device); the ones it has no fallback for still are
FWD=$(mktemp -d); mkdir -p $FWD/cirrus; touch $FWD/iwlwifi-8265-36.ucode $FWD/cirrus/cs35l41-dsp1-spk-prot-103c8973.bin $FWD/cirrus/cs35l41-dsp1-spk-prot-103c8973.wmfw.zst
eval "$(xsed -n '/^fw_optional(){/,/^  return 1; }/p' $OTR/selftest.sh)"
ok "hardware test: firmware a driver only tries first is not missing when what it falls back to is there" 'export FW_DIR=$FWD
  fw_optional iwl-debug-yoyo.bin && fw_optional iwlwifi-8265-46.ucode && fw_optional cirrus/cs35l41-dsp1-spk-prot-103c8973-l0.bin &&
  fw_optional cirrus/cs35l41-dsp1-spk-prot-103c8973-r0.wmfw && fw_optional cirrus/cs35l41-dsp1-spk-prot-103c8973.bincfg &&
  ! fw_optional iwlwifi-8000C-22.ucode && ! fw_optional cirrus/cs35l41-dsp1-spk-prot-103c8999-l0.bin && ! fw_optional i915/kbl_dmc_ver1_04.bin'
rm -rf $FWD; unset FW_DIR
echo "$n watchdog: FreeRDP received nothing over UDP for 75 s while it sent 40 datagrams, killed: TCP until the device restarts (session-hang.log)" > $OTR_EVENTS
echo "$n power off with a session still open (FreeRDP 123): its threads in session-hang.log, its log in last-session.log" >> $OTR_EVENTS
SP=$($OTR/stats.sh --print | grep "^otr_errors")
ok "anonymous data: a UDP stall and a power off in a session are kinds of their own" 'printf "%s\n" "$SP" | grep -qx "otr_errors e_udp_stalled=1" &&
  printf "%s\n" "$SP" | grep -qx "otr_errors e_switched_off_in_session=1" && ! printf "%s\n" "$SP" | grep -q session_frozen'
# the help to connect: why a computer could not be reached, the check after saving, a sign-in refused and
# a connection that worked after the help, by kind; never the computer or the user
{ echo "$n connection check of 192.0.2.5: rdp-off"
  echo "$n connection help shown (connect): rdp-off"
  echo "$n connection check after saving: name"
  echo "$n sign-in refused for mario.rossi (code 134)"
  echo "$n connected after the connection help (rdp-off)"; } > $OTR_EVENTS
SP=$($OTR/stats.sh --print | grep "^otr_errors")
ok "anonymous data: cannot-connect, setup-check, sign-in-refused and connected-after-help by kind; no computer, no user" 'has_all "$SP" otr_errors e_cannot_connect=1 "detail=cannot-connect rdp-off" e_setup_check=1 "detail=setup-check name" e_sign_in_refused=1 "detail=sign-in-refused 134" e_connected_after_help=1 "detail=connected-after-help rdp-off" &&
  ! printf "%s\n" "$SP" | grep -qi "192.0.2\|mario"'
echo "$n connection check after saving: rdp-answers" > $OTR_EVENTS
ok "anonymous data: the check after saving that finds the computer answering is the good outcome, not a problem" 'o=$($OTR/stats.sh --print); r=$?; [ $r = 0 ] && [ -n "$o" ] && ! echo "$o" | grep -q "setup-check"'
# the first desktop of the device: once, with the minutes from its first start, the attempts that failed and the help
# seen; a device that had a desktop before its version (an update) sends nothing; --print changes nothing
FS=/var/lib/openthinrdp/stats-first-connection; rm -f $FS
t0=$(date -d "$n 7 minutes ago" '+%Y-%m-%d %H:%M:%S')
{ echo "$t0 sign-in screen ready 30 s after power on"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 21s (code 147, broker): x"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 3s (code 141, broker): x"
  echo "$n connection help shown (connect): rdp-off"
  echo "$n session of mario.rossi opened (broker pc-casa)"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 3s (code 141, broker): later"; } > $OTR_EVENTS
SPF=$($OTR/stats.sh --print | grep "^otr_first")
ok "anonymous data: the first desktop, its minutes, failed attempts before it and the help seen; nothing of the messages" 'has_all "$SPF" otr_first minutes=7 failed_attempts=2 help=rdp-off "version=$(cat $OTR/VERSION)" &&
  ! printf "%s\n" "$SPF" | grep -qi "mario\|pc-casa" && OTR_STATS_ANON=errors $OTR/stats.sh --print | grep -q "^otr_first minutes=7" && ! OTR_STATS_ANON=off $OTR/stats.sh --print | grep -q . &&
  [ ! -f $FS ]'
sed -i "s/^$n session of/2000-01-01 00:00:00 session of/" $OTR_EVENTS
ok "anonymous data: a device whose first desktop came before its version sends no first desktop" 'o=$($OTR/stats.sh --print); r=$?; [ $r = 0 ] && [ -n "$o" ] && ! echo "$o" | grep -q "^otr_first" && [ ! -f $FS ]'
# the network helpers the kiosk reads by the shell (lib/netif.sh), with ip standing in
ok "netif: the address, the gateway (also after proto), the address of an adapter with its prefix" '( nf; RT="default via 10.0.0.1 dev eth0 proto dhcp src 10.0.0.5 metric 100"; AD="2: eth0    inet 10.0.0.5/23 brd 10.0.1.255 scope global dynamic eth0"; [ "$(default_gw)" = 10.0.0.1 ] &&
  [ "$(ipv4)" = 10.0.0.5 ] && [ "$(nic_addr eth0)" = 10.0.0.5/23 ] && [ -z "$(nic_addr "")" ] && RT="default proto static via 10.0.0.9 dev eth0 metric 50" && [ "$(default_gw)" = 10.0.0.9 ] && RT="" &&
  [ -z "$(default_gw)" ] )'
ok "netif: pfx2mask for every prefix, garbage refused" '[ "$(pfx2mask 23)" = 255.255.254.0 ] && [ "$(pfx2mask 0)" = 0.0.0.0 ] && [ "$(pfx2mask 32)" = 255.255.255.255 ] &&
  [ "$(pfx2mask 25)" = 255.255.255.128 ] && [ "$(pfx2mask 8)" = 255.0.0.0 ] && ! pfx2mask 33 && ! pfx2mask x && ! pfx2mask ""'
# a host and a port go to bash as arguments: a $( ) in a name from the settings or from DNS never runs
printf 'import socket,time\ns=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1], flush=True); s.listen(5); time.sleep(20)\n' > /tmp/lis.py
python3 /tmp/lis.py > /tmp/lis.port & TLP=$!; for i in $(seq 1 25); do [ -s /tmp/lis.port ] && break; sleep 0.2; done; TPORT=$(cat /tmp/lis.port)
ok "netif: tcp_open runs nothing of the host or the port it is given, and tells open from closed (a listener is open)" 'tcp_open 127.0.0.1 $TPORT 2 && ! tcp_open "\$(touch /tmp/otr-pwnt)" 3389 1 2>/dev/null &&
  ! tcp_open "x;touch /tmp/otr-pwnt" 3389 1 2>/dev/null && ! tcp_open 127.0.0.1 "1;touch /tmp/otr-pwnt" 1 2>/dev/null && [ ! -e /tmp/otr-pwnt ] && ! tcp_open 127.0.0.1 1 1 2>/dev/null &&
  ! grep -nE "bash -c [\"][^\"]*/dev/tcp/\\\$" $KSH $OTR/lib/*.sh'
kill $TLP 2>/dev/null; rm -f /tmp/lis.py /tmp/lis.port
# why a computer cannot be reached (connect_diag, lib/netif.sh), with the name, the port, ARP and ping simulated
diag(){ ( getent(){ [ "$RES" = 1 ] && echo "10.0.0.7 STREAM pc"; }
  timeout(){ shift; case "$1" in bash) case "$TCP" in ok) return 0 ;; refused) echo "bash: connect: Connection refused" >&2; return 1 ;; *) return 124 ;; esac ;; *) "$@" ;; esac; }
  ip(){ case "$1 $2" in "route get") if [ "$VIA" = 1 ]; then echo "$3 via 10.0.0.1 dev eth0"; else echo "$3 dev eth0 src 10.0.0.2"; fi ;; "neigh show") [ -n "$NEIGH" ] && echo "$3 dev eth0 $NEIGH" ;; esac; }
  ping(){ [ "$PING" = 1 ]; }; sleep(){ :; }
  connect_diag "$1" ); }
ok "connect_diag: a name that does not resolve" '[ "$(RES=0 diag pc-casa)" = name ]'
ok "connect_diag: a name that resolves, with its port, and the port answers" '[ "$(RES=1 TCP=ok diag pc-casa:3390)" = rdp-answers ] && [ "$(TCP=ok diag 10.0.0.5)" = rdp-answers ]'
ok "connect_diag: the port refused at once: a device is there, Remote Desktop is not" '[ "$(TCP=refused diag 10.0.0.5)" = rdp-off ]'
ok "connect_diag: same network, no answer on the port, ARP answered: Remote Desktop off" '[ "$(TCP=drop NEIGH="lladdr 52:54:00:12:34:56 REACHABLE" diag 10.0.0.5)" = rdp-off ]'
ok "connect_diag: same network, nobody answers ARP: off or a wrong address" '[ "$(TCP=drop NEIGH=FAILED diag 10.0.0.5)" = off ] && [ "$(TCP=drop NEIGH= diag 10.0.0.5)" = off ] &&
  [ "$(TCP=drop NEIGH="lladdr 52:54:00:12:34:56 STALE" diag 10.0.0.5)" = off ]'
ok "connect_diag: another network: far, or Remote Desktop off when it answers ping" '[ "$(TCP=drop VIA=1 PING=0 diag 10.9.0.5)" = far ] && [ "$(TCP=drop VIA=1 PING=1 diag 10.9.0.5)" = rdp-off ]'
# a session is open when its desktop appeared, not after SESSION_THRESHOLD seconds
ok "kiosk: open = the desktop appeared (no threshold), the mark cleared at every attempt, the help to connect offered" 'grep -qF "if [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! {" $KSH &&
  ! grep -q "\"\$d\" -ge \"\$thr\"" $KSH && grep -qF "rm -f \"\$OTR_KRUN/kiosk.vm\" \"\$OTR_KRUN/kiosk.quality\" \"\$OTR_KRUN/kiosk.desktop\"" $KSH && grep -q "help_screen \"\$DIAG\"" $KSH'
ok "the QR codes of the help: one per case, each a picture" '( for k in name off rdp-off far rdp-answers password; do [ "$(head -c 4 $OTR/help/qr-$k.png | tail -c 3)" = PNG ] || exit 1; done )'
: > $OTR_EVENTS
# a local server in place of PostHog records what really arrives (one JSON request per send)
SB=$(mktemp -d); rm -f /var/lib/openthinrdp/stats-sent; GU=http://127.0.0.1:18099/batch/
python3 -c '
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = s.rfile.read(int(s.headers.get("Content-Length", 0)))
        open(sys.argv[1], "ab").write(b + b"\n")
        s.send_response(200); s.end_headers(); s.wfile.write(b"{\"status\":\"Ok\"}")
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", 18099), H).serve_forever()' "$SB/sent" & GS=$!
for i in $(seq 20); do python3 -c 'import socket; socket.create_connection(("127.0.0.1", 18099), 1)' 2>/dev/null && break; sleep 0.5; done
sent(){ local n; n=$(grep -c . "$SB/sent" 2>/dev/null); echo "${n:-0}"; }
printf 'ANON_STATS=off\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: off = nothing sent" '[ ! -e "$SB/sent" ] && [ ! -e /var/lib/openthinrdp/stats-sent ]'
: > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: a new device that has not chosen sends Full, on by default with nothing asked" '[ "$(sent)" = 1 ] && [ -e /var/lib/openthinrdp/stats-sent ]'
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"
printf 'ANON_STATS=full\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh; n1=$(sent); OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: full = one request to PostHog the first time, then not again within the week" '[ "$n1" = 1 ] && [ "$(sent)" = 1 ] && [ -e /var/lib/openthinrdp/stats-sent ]'
ok "anonymous data: the request has the public project key, a random id of its own, no person profile, the place left to PostHog (country, no address kept)" 'python3 -c "
import json, sys, re
b = json.loads(open(sys.argv[1]).readline())
e = b[\"batch\"][0]; p = e[\"properties\"]
assert b[\"api_key\"].startswith(\"phc_\") and e[\"event\"] == \"otr_week\"
assert re.fullmatch(r\"[0-9a-f-]{36}\", e[\"distinct_id\"])
assert p[\"\$process_person_profile\"] is False and \"\$geoip_disable\" not in p and isinstance(p[\"ram_gb\"], int)
" "$SB/sent"'
# the anonymous id of the device: made at the first send, the same in every send after, gone when the data are turned off
dids(){ python3 -c 'import json, sys; print(" ".join(json.loads(l)["batch"][0]["distinct_id"] for l in open(sys.argv[1])))' "$SB/sent"; }
AF=/var/lib/openthinrdp/anon-id
ok "anonymous data: the id of a send is the one kept on the device, a random UUID, made at the first send and not from anything of the hardware" '[ "$(dids)" = "$(cat $AF)" ] &&
  [[ $(cat $AF) =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ ]]'
ID1=$(cat $AF); rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the next send, days later, has the same id (a device can be followed over time)" '[ "$(dids)" = "$ID1" ] && [ "$(cat $AF)" = "$ID1" ]'
rm -f /var/lib/openthinrdp/stats-sent; printf 'ANON_STATS=off\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: turning them off deletes the id" '[ ! -e $AF ] && [ ! -e /run/openthinrdp/stats/anon-id ]'
printf 'ANON_STATS=full\n' > $OTR_CONF; : > "$SB/sent"; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: turned on again, the device has a new id" '[ -n "$(dids)" ] && [ "$(dids)" = "$(cat $AF)" ] && [ "$(cat $AF)" != "$ID1" ]'
# the disk does not take the stamps (full: touch cannot create a missing file): the same data must not go again at every report
unwritable(){ for f; do rm -f "$f"; ln -s /proc/no-such-dir/stamp "$f"; done; }
writable(){ for f; do rm -f "$f"; done; rm -rf /run/openthinrdp/stats; }
SL=/var/lib/openthinrdp; writable $SL/stats-sent $SL/stats-version $SL/stats-errors-sent $SL/stats-errors-checked
unwritable $SL/stats-sent $SL/stats-version; : > "$SB/sent"; OTR_STATS_URL=$GU $OTR/stats.sh; n1=$(sent); OTR_STATS_URL=$GU $OTR/stats.sh; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: stamps the disk does not take are kept in memory: the week goes once, not at every report" '[ "$n1" = 1 ] && [ "$(sent)" = 1 ] && [ -f /run/openthinrdp/stats/stats-sent ] &&
  [ "$(cat /run/openthinrdp/stats/stats-version)" = "$(cat $OTR/VERSION)" ]'
writable $SL/stats-sent $SL/stats-version; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the disk taking the stamps again, the copy in memory goes" '[ -f $SL/stats-sent ] && [ ! -e /run/openthinrdp/stats/stats-sent ]'
printf 'ANON_STATS=errors\n' > $OTR_CONF; n=$(date '+%Y-%m-%d %H:%M:%S')
echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (5 bytes waiting), killed (session-hang.log)" > $OTR_EVENTS
writable $SL/stats-errors-sent $SL/stats-errors-checked; touch -d '1 hour ago' $SL/stats-sent; unwritable $SL/stats-errors-sent; : > "$SB/sent"
OTR_STATS_URL=$GU $OTR/stats.sh; n1=$(sent); echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (9 bytes waiting), killed" >> $OTR_EVENTS
rm -f $SL/stats-errors-checked; OTR_STATS_URL=$GU $OTR/stats.sh; rm -f $SL/stats-errors-checked; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the errors are not sent again every few minutes when their stamp cannot be written" '[ "$n1" = 1 ] && [ "$(sent)" = 1 ] && [ -f /run/openthinrdp/stats/stats-errors-sent ]'
writable $SL/stats-errors-sent $SL/stats-errors-checked; : > $OTR_EVENTS
# the disk full is said in the errors, once a day, with nothing else; a disk with room says nothing
DS=$(mktemp -d); mkdir $DS/full $DS/room
for k in full:4 room:90000000; do printf '#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted on"\necho "/dev/x 100000000 1000 %s 1%% /"\n' "${k#*:}" > $DS/${k%:*}/df; chmod +x $DS/${k%:*}/df; done
SPD=$(PATH=$DS/full:$PATH OTR_STATS_ANON=errors $OTR/stats.sh --print); SPG=$(PATH=$DS/room:$PATH OTR_STATS_ANON=errors $OTR/stats.sh --print)
touch $SL/stats-errors-sent; SPR=$(PATH=$DS/full:$PATH OTR_STATS_ANON=errors $OTR/stats.sh --print); rm -f $SL/stats-errors-sent
ok "anonymous data: a full disk is one property of the errors (disk_full=yes), once a day, with no counts or details; a disk with room says nothing" 'printf "%s\n" "$SPD" | grep -qx "otr_errors disk_full=yes" &&
  ! printf "%s\n" "$SPD" | grep -q "^otr_errors \(e_\|detail\)" && [ -z "$SPG" ] && [ -z "$SPR" ]'
rm -rf $DS; : > $OTR_CONF
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; printf 'ANON_STATS=errors\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data, errors only: a week with no problem sends nothing and counts as checked" '[ "$(sent)" = 0 ] && [ -e /var/lib/openthinrdp/stats-sent ]'
# a new device: its first data with its own setting, before the central settings (ANON_STATS=off there) are applied
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; printf 'ANON_STATS=off\n' > $OTR_CONF; OTR_STATS_ANON=full OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: a new device sends its first data with its own setting, before the central off arrives" '[ "$(sent)" = 1 ]'
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; OTR_STATS_ANON=off OTR_STATS_URL=$GU $OTR/stats.sh; : > $OTR_CONF
ra=$(grep -n '|| stats_start "$(cfg ANON_STATS)"' $OTR/report.sh | cut -d: -f1); rb=$(grep -n 'central-apply.sh"$' $OTR/report.sh | cut -d: -f1)
ok "report.sh: a new device (no data sent, no central settings taken) sends before the central settings; off on the device = nothing" '[ ! -s "$SB/sent" ] && [ -n "$ra" ] && [ -n "$rb" ] && [ "$ra" -lt "$rb" ]'
ok "report.sh: the anonymous data in a unit of their own (systemd-run): the oneshot service stops what it leaves in the background" 'grep -qF "systemd-run --no-block --quiet --collect" $OTR/report.sh &&
  [ $(grep -c "stats_start" $OTR/report.sh) -eq 3 ]'
# (read, not run: no systemd as the first process in the container)
# the hardware report really sent: once per run of the test (its stamp), not again at the next report
# the send looks only when the event log is newer than the last look: made newer before each run
ev5(){ touch -d "@$(( $(date +%s) + 5 ))" $OTR_EVENTS; }
cp "$OTR_LOG/selftest.md" /tmp/selftest.keep2 2>/dev/null; printf '%s\n' '### Network' '- `FAIL` **IP address**: none' > "$OTR_LOG/selftest.md"
rm -f $SL/stats-hardware-sent; printf 'ANON_STATS=full\n' > $OTR_CONF; : > "$SB/sent"; ev5; OTR_STATS_URL=$GU $OTR/stats.sh; h1=$(grep -o otr_hardware "$SB/sent" | wc -l); ev5; OTR_STATS_URL=$GU $OTR/stats.sh; h2=$(grep -o otr_hardware "$SB/sent" | wc -l)
touch "$OTR_LOG/selftest.md"; sleep 1; touch "$OTR_LOG/selftest.md"; ev5; OTR_STATS_URL=$GU $OTR/stats.sh; h3=$(grep -o otr_hardware "$SB/sent" | wc -l)
if [ -f /tmp/selftest.keep2 ]; then mv /tmp/selftest.keep2 "$OTR_LOG/selftest.md"; else rm -f "$OTR_LOG/selftest.md"; fi
ok "anonymous data: the hardware report goes out once for a run of the test: not again at the next report, again after a new run" '[ "$h1" -gt 0 ] && [ "$h2" = "$h1" ] && [ "$h3" -gt "$h2" ]'
touch $OTR_EVENTS
kill $GS 2>/dev/null; wait $GS 2>/dev/null; rm -f /var/lib/openthinrdp/stats-sent; printf 'ANON_STATS=full\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh; : > $OTR_CONF
ok "anonymous data: no answer = not marked as sent, tried again at the next report" '[ ! -e /var/lib/openthinrdp/stats-sent ]'
ok "no client script calls curl (not in the image)" '! grep -nE "^[^#]*\bcurl " $OTR/*.sh $OTR/lib/*.sh'
# (a rule on the code base: about the source itself)
ok "kiosk: a new device is not asked about the anonymous data, the corner says they are on; the session quality says UDP or TCP" 'grep -qF "if ! anon_decided && [ \"\$GREETER\" = 1 ]; then" $KSH &&
  grep -qF "corner --icon=info" $KSH && ! grep -q "L_STATS_ASK" $KSH && grep -qF ", over \$([ \"\${q[7]:-0}\" = 1 ] && echo UDP || echo TCP)" $KSH && grep -qF "sign-in screen ready" $KSH'
# the question of the first start with the answer given (the only one: the anonymous data are on by default);
# a screen that could not open (UI_NONE) saves nothing and without the
# screens nothing is asked
fs(){ cp $OTR_CONF /tmp/fs.conf; cp $OTR_SITE /tmp/fs.site; : > $OTR_CONF; : > $OTR_SITE; rm -f /tmp/fs.saved /tmp/fs.asked; ( kload; GREETER=$1; shift; FSR=("$@")
  ui(){ echo asked >> /tmp/fs.asked; local r=${FSR[0]}; FSR=("${FSR[@]:1}"); return $r; }; save_keys(){ echo "$*" >> /tmp/fs.saved; }
  settings_dialog(){ :; }; host_read(){ HOSTN=tc-1; }; ev(){ :; }; first_start ) >/dev/null 2>&1; cp /tmp/fs.conf $OTR_CONF; cp /tmp/fs.site $OTR_SITE
  echo "$(cat /tmp/fs.asked 2>/dev/null | wc -l)|$(paste -sd" " /tmp/fs.saved 2>/dev/null)"; }
ok "first start: the kind of setup saved as answered, the anonymous data not asked; nothing when no screen opened or without the screens" '[ "$(fs 1 22)" = "1|SETUP=domain" ] &&
  [ "$(fs 1 21)" = "1|SETUP=workgroup" ] && [ "$(fs 1 125)" = "1|" ] && [ "$(fs 0)" = "0|" ]'
rm -rf "$SB" /var/lib/openthinrdp/stats-sent; cp /tmp/events.keep $OTR_EVENTS
# at shutdown (openthinrdp-keep-log.service): the FreeRDP log kept, a FreeRDP still running said and its threads kept
: > $OTR_EVENTS; rm -f $OTR_KRUN/kiosk.log.prev; cp /bin/sleep /tmp/xfreerdp3; /tmp/xfreerdp3 30 & XF=$!; echo "session log line" > $OTR_KRUN/kiosk.log
$OTR/keep-session-log.sh
ok "at shutdown: the FreeRDP log kept as last-session.log; a session still open is said, its threads kept" 'grep -q "session log line" /var/log/openthinrdp/last-session.log &&
  grep -q "power off with a session still open (FreeRDP $XF)" $OTR_EVENTS && grep -q "^=== .* FreeRDP $XF" /var/log/openthinrdp/session-hang.log'
kill $XF 2>/dev/null; rm -f /tmp/xfreerdp3 $OTR_KRUN/kiosk.log $OTR_KRUN/kiosk.log.prev; : > $OTR_EVENTS; $OTR/keep-session-log.sh
ok "at shutdown with no session since the start: the last kept log stays, nothing said" 'grep -q "session log line" /var/log/openthinrdp/last-session.log && ! grep -q "power off" $OTR_EVENTS &&
  grep -q "openthinrdp-keep-log.service" /src/management/publish/install.sh'
rm -f /var/log/openthinrdp/last-session.log; mv /tmp/events.keep $OTR_EVENTS


# --- diagnostics (diag-bundle.sh): one file for the administrator, without the secrets; asked by the manager
cp -a $OTR_CONF /tmp/conf.keep3; printf 'WIFI_PSK=supersecretpsk\nEAP_PASSWORD=hunter2pw\nSETTINGS_PIN_SHA256=abcabc\nDEFAULT_USER=mario\n' >> $OTR_CONF; echo "$(date '+%F %T') an event" >> $OTR_EVENTS
echo "$(date '+%F %T') kiosk page: opening https://dash.example.test/?token=eventtoken77&x=1" >> $OTR_EVENTS
rm -rf $OTR_LIB/diag /tmp/db; DB=$($OTR/diag-bundle.sh requested); mkdir -p /tmp/db; tar -xzf "$DB" -C /tmp/db 2>/dev/null
ok "diagnostics: one file with summary, events, journal and settings; passwords, keys and PIN removed, names kept" '[ -f /tmp/db/summary.txt ] && grep -q "an event" /tmp/db/events.log &&
  [ -f /tmp/db/journal-this-start.txt ] && grep -qx "WIFI_PSK=(removed)" /tmp/db/settings.txt && grep -qx "EAP_PASSWORD=(removed)" /tmp/db/settings.txt &&
  grep -qx "SETTINGS_PIN_SHA256=(removed)" /tmp/db/settings.txt && ! grep -rqE "supersecretpsk|hunter2pw|abcabc" /tmp/db && grep -qx "DEFAULT_USER=mario" /tmp/db/settings.txt &&
  [ "$(stat -c %a "$DB")" = 600 ]'
ok "diagnostics: a token in a web address of the events is removed too, the rest of the line stays" 'grep -q "kiosk page: opening https://dash.example.test/?token=(removed)&x=1" /tmp/db/events.log && ! grep -rq eventtoken77 /tmp/db'
$OTR/diag-bundle.sh watchdog >/dev/null; $OTR/diag-bundle.sh watchdog >/dev/null
ok "diagnostics: an automatic one (a frozen session) at most once an hour" '[ $(ls $OTR_LIB/diag/*-watchdog.tar.gz | wc -l) -eq 1 ] && grep -q "diagnostics collected (watchdog)" $OTR_EVENTS'
# (the request and the sending: update-cut-tests.sh runs report_send)
# the two automatic ones, run: keep-session-log.sh with a session open (a pgrep stand-in), and the watchdog of hang_report
DG=/tmp/dg; mkdir -p $DG/bin; printf '#!/bin/bash\necho 999999\n' > $DG/bin/pgrep; chmod +x $DG/bin/pgrep
printf '#!/bin/bash\necho "$*" >> /tmp/dg/asked\n' > $OTR/diag-bundle.sh
ok "diagnostics: a power off in a session makes the bundle (keep-session-log.sh), and only the one" 'PATH=$DG/bin:$PATH bash $OTR/keep-session-log.sh >/dev/null 2>&1 && [ "$(cat $DG/asked)" = power-off ]'
ok "diagnostics: a frozen session asks for the bundle through sudo, which lets the kiosk ask for it and for no other" 'rm -f $DG/asked; ( sudo(){ echo "$*" >> $DG/asked; }; sleep(){ :; }; unset OTR_NO_DIAG; hang_report 999999; wait ) >/dev/null 2>&1; /bin/sleep 1
  grep -qx -- "-n $OTR/diag-bundle.sh watchdog" $DG/asked && may $OTR/diag-bundle.sh watchdog && may $OTR/diag-bundle.sh device && ! may $OTR/diag-bundle.sh power-off && ! may $OTR/diag-bundle.sh'
rm -rf $DG
cp -a /tmp/conf.keep3 $OTR_CONF; rm -f /tmp/conf.keep3; rm -f $OTR_PIN $OTR_PIN_SITE; rm -rf $OTR_LIB/diag /tmp/db
