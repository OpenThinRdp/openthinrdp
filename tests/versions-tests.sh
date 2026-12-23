# Tests of hours, first start, Wi-Fi, the errors sent, the live system, languages and the sign-in screens.
# Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
# --- the report while a session is open: the kiosk starts it with only /args-from on its command line,
# its user in kiosk.user
. $OTR/lib/netif.sh; . $OTR/lib/secrets.sh
S=/tmp/sessions; rm -rf $S; mkdir -p $S
printf '#!/bin/bash\nsleep 300\n' > $S/xfreerdp3; chmod +x $S/xfreerdp3
sess_on(){ echo alice > $OTR_KRUN/kiosk.user; $S/xfreerdp3 /args-from:fd:3 & XP=$!; sleep 0.3; }
sess_off(){ pkill -P $XP; kill $XP 2>/dev/null; wait $XP 2>/dev/null; rm -f $OTR_KRUN/kiosk.user; }
sess_on
echo alice > $OTR_KRUN/kiosk.user; reportrun
ok "report: a session open is in the status with its user, and the transport in use" 'grep -qx "SESSION=active (alice)" /run/openthinrdp-status.txt && grep -q "^TRANSPORT=.*(in use: tcp" /run/openthinrdp-status.txt'
# the names only from /etc/hosts: the DNS of the machine running the tests may know a name for any address (the one
# of the GitHub runners answered for 10.9.8.6 once)
mkdir -p $S/hosts-only; printf '#!/bin/bash\n[ "$1" = hosts ] && awk -v a="$2" '"'"'$1 == a {print; f = 1} END {exit !f}'"'"' /etc/hosts\n' > $S/hosts-only/getent; chmod +x $S/hosts-only/getent
echo "10.9.8.7:3389" > $OTR_KRUN/kiosk.vm; cp /etc/hosts /tmp/hosts.otr; echo "10.9.8.7 srvrds2.example.lan srvrds2" >> /etc/hosts; PATH=$S/hosts-only:$PATH reportrun
ok "report: the server of the session by its name in the DNS" 'grep -qx "SESSION_SERVER=srvrds2.example.lan" /run/openthinrdp-status.txt'
cp /tmp/hosts.otr /etc/hosts; echo "10.9.8.6:3389" > $OTR_KRUN/kiosk.vm; PATH=$S/hosts-only:$PATH reportrun
ok "report: the server of the session by its address when the DNS has no name for it" 'grep -qx "SESSION_SERVER=10.9.8.6" /run/openthinrdp-status.txt'
printf '%s\n' '$(touch /tmp/otr-pwnv):3389' > $OTR_KRUN/kiosk.vm; reportrun
ok "report: a server file that is not an address gives no line and runs nothing" '! grep -q "^SESSION_SERVER=" /run/openthinrdp-status.txt && [ ! -e /tmp/otr-pwnv ]'
rm -f $OTR_KRUN/kiosk.vm /tmp/hosts.otr
sess_off; reportrun
ok "report: no session, SESSION=none" '! grep -q "^SESSION_SERVER=" /run/openthinrdp-status.txt && grep -qx "SESSION=none" /run/openthinrdp-status.txt && grep -q "^TRANSPORT=.*(in use: no session" /run/openthinrdp-status.txt'
rm -rf $S
# --- the hours of the updates (UPDATE_HOURS), the report for the inventory and the peripherals, the sign-in times
ok "UPDATE_HOURS: from-to hours or empty" 'printf "UPDATE_HOURS=2-5\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_HOURS=2-5" && printf "UPDATE_HOURS=02:00\n" > "$T" && ! $OTR/save-config.sh "$T" --print >/dev/null 2>&1'
reportrun
ok "report: model, serial number and BIOS for the inventory, the peripherals by kind, the jobs" 'grep -q "^HW_MODEL=" /run/openthinrdp-status.txt &&
  grep -q "^HW_SERIAL=" /run/openthinrdp-status.txt && grep -q "^BIOS=" /run/openthinrdp-status.txt && grep -q "^PERIPHERALS=" /run/openthinrdp-status.txt &&
  grep -q "^JOBS=" /run/openthinrdp-status.txt'
# --- parts installed only where they are used
ok "browser: only with a web button or a kiosk page in the settings" '! web_used && printf "WEB_BUTTON=browser\nWEB_URL=https://example.com\n" > "$T" && $OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  web_used; r=$?; printf "WEB_BUTTON=none\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; [ $r = 0 ] && ! web_used'
ok "need.sh: only the parts it knows, none of them in the package list of the image" '$OTR/need.sh foo 2>/dev/null; [ $? = 2 ] && ! grep -qx -E "pcscd|bluez|openvpn|wireguard-tools|chromium" /src/image/packages.list'
# --- the sign-in screen first on a device without a management folder
# the sign-in screen closed to be drawn again (an offer, new settings or pictures, a monitor woken up): only after 10 s
# without input, never under somebody typing; during a connection or a session nothing is closed
FC=$(mktemp -d)
rm -rf $FC
# --- a saved value no longer valid must not block every save, and the Wi-Fi page must not drop the Wi-Fi
printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=anna\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=bruno\n' > "$T"
ok "settings: a saved value not valid any more and not changed now is back to the default, the rest saved, said with NOTE" 'out=$($OTR/save-config.sh "$T" --heal 2>&1) &&
  grep -qx "DEFAULT_USER=bruno" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ] && echo "$out" | grep -q "^NOTE: .*SHUTDOWN_SECS" &&
  grep -q "back to the project default: SHUTDOWN_SECS" $OTR_EVENTS'
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'DEFAULT_USER=bruno\n' > "$T"
ok "settings: without --heal (central settings, first boot) a saved value not valid still refuses the save" '! $OTR/save-config.sh "$T" >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF'
ok "settings: also when the saved value is not in the input at all (the Wi-Fi page)" '$OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=xyz\nDEFAULT_USER=bruno\n' > "$T"
ok "settings: a value not valid typed now is still refused, nothing saved" '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF && ! grep -q bruno $OTR_CONF'
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'DEFAULT_USER=bruno\n' > "$T"
ok "settings: --print heals the same way and changes nothing" 'P=$($OTR/save-config.sh "$T" --print --heal 2>&1) && echo "$P" | grep -qx "SHUTDOWN_SECS=10" && ! echo "$P" | grep -q "^NOTE" && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF'
# a key the management folder sets is not healed: the dialog sends it back as it is with --heal, the rest is saved and
# that value stays as it is (never the default in its place); the same key not central is healed
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=30\n' > $OTR_LIB/central-common.conf; printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=bruno\n' > "$T"
ok "settings: a saved value not valid that the management folder sets is left as it is (--heal): the rest saved, never the default in its place; the same key not central is healed" '$OTR/save-config.sh "$T" --heal >/dev/null 2>&1 &&
  grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF && grep -q bruno $OTR_CONF && rm -f $OTR_LIB/central-common.conf && $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF'
# a value changed now that is not valid stays an error, central or not
printf 'SHUTDOWN_SECS=30\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=30\n' > $OTR_LIB/central-common.conf; printf 'SHUTDOWN_SECS=abc\n' > "$T"
ok "settings: a value not valid typed now is refused with --heal too" '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=30" $OTR_CONF'
rm -f $OTR_LIB/central-common.conf
rm -f /etc/wpa_supplicant/openthinrdp-wifi.conf; printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\n' > $OTR_CONF
printf 'WIFI=on\nWIFI_SSID=Office\nDEFAULT_USER=carla\n' > "$T"
ok "settings: Wi-Fi on and its key no longer readable: the other settings saved, the Wi-Fi left as it is, said with NOTE" 'out=$($OTR/save-config.sh "$T" --heal 2>&1) &&
  grep -qx "DEFAULT_USER=carla" $OTR_CONF && grep -qx "WIFI=on" $OTR_CONF && grep -qx "WIFI_SSID=Office" $OTR_CONF && echo "$out" | grep -q "^NOTE: .*Office" &&
  grep -q "Wi-Fi key of Office is not readable" $OTR_EVENTS'
printf 'WIFI=on\nWIFI_SSID=Other\n' > "$T"
ok "settings: another Wi-Fi network without its password is still refused" '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "WIFI_SSID=Office" $OTR_CONF'
: > $OTR_CONF
# (read, not run: the order around stopping the Wi-Fi of a real card)
# --- the first start of a new device: the network first, the settings of the site, the hardware test in the background
# --- the live system from a USB stick
for l in en de fr it nl; do ok "language $l: the bad-session, saved-Wi-Fi-key and live-stick texts are set" '( otr_lang_load $OTR/lang/'$l'.txt; [ -n "$L_BAD_HEALED" ] && [ -n "$L_BAD_WIFIKEYLOST" ] && [ -n "$L_LIVE_UNSAVED" ] && [ -n "$L_LIVE_SAVING" ] && [ -n "$L_LIVE_SAVING_T" ] )'; done
# --- the logo; the project's boot picture on its dark card on light background colours
ok "logo: the project ships the transparent boot picture, the same on its card, and a dialog logo within 240 x 90" 'python3 -c "
import struct, sys
def size(f):
    b = open(f, \"rb\").read(32); assert b[:8] == b\"\\x89PNG\\r\\n\\x1a\\n\"; return struct.unpack(\">II\", b[16:24]), b[25]
for f in (\"splash\", \"splash-card\"):
    (w, h), t = size(\"/src/image/branding/%s.png\" % f); assert t == 6 and w <= 640 and h <= 400, (f, w, h, t)
(w, h), t = size(\"/src/image/branding/logo.png\"); assert w <= 240 and h <= 90, (w, h)
"'
ok "logo: dark colours (the default, #1b2533 to black) = transparent picture, light ones = the card, a site picture always as it is" '( . $OTR/lib/common.sh; D=$(mktemp -d); OTR=$D; mkdir -p $D/branding; touch $D/branding/splash.png $D/branding/splash-card.png
  [ "$(otr_image_splash "#1b2533" "#000000")" = $D/branding/splash.png ] && [ "$(otr_image_splash "#eef2f6" "#c8d2dc")" = $D/branding/splash-card.png ] &&
  [ "$(otr_image_splash "" "")" = $D/branding/splash.png ] && bg_light "#ffffff" "#808080" && ! bg_light "#336699" "#000000" &&
  rm $D/branding/splash-card.png && [ "$(otr_image_splash "#ffffff" "#ffffff")" = $D/branding/splash.png ]; r=$?; rm -rf $D; exit $r )'
# --- the device file must not freeze site.conf and the defaults; unknown choices; interfaces
: > $OTR_CONF; printf 'SHUTDOWN_SECS=10\nDEFAULT_USER=dora\nANON_STATS=full\nTRANSPORT=auto\n' > "$T"
ok "settings: a value equal to what the device inherits is not written into the device file (site.conf and the defaults keep counting); ANON_STATS always" '$OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  grep -qx "DEFAULT_USER=dora" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && ! grep -q "^TRANSPORT=" $OTR_CONF && grep -qx "ANON_STATS=full" $OTR_CONF'
printf 'SHUTDOWN_SECS=30\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=10\n' > "$T"
ok "settings: a key of the device file set back to the inherited value is dropped from it (it follows site.conf and the defaults again)" '$OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
: > $OTR_CONF
# --- closing the session from the device, both off by default
ck(){ printf 'SESSION_CLOSE_KEY=%s\n' "$1" > "$T"; $OTR/save-config.sh "$T" --print 2>/dev/null | sed -n 's/^SESSION_CLOSE_KEY=//p'; }
ok "session bar and close key: off and empty by default" '[ "$(cfg SESSION_BAR)" = off ] && [ -z "$(cfg SESSION_CLOSE_KEY)" ]'
ok "close key: written in FreeRDP's form (lower case, shift ctrl alt super, then the key); Control and Win understood" '[ "$(ck "Ctrl+Alt+Q")" = ctrl+alt+q ] &&
  [ "$(ck "alt + control + F12")" = ctrl+alt+f12 ] && [ "$(ck "Win+E")" = super+e ] && [ "$(ck "Ctrl+Shift+End")" = shift+ctrl+end ] && [ -z "$(ck "")" ]'
ok "close key: Shift alone, no key, two keys or garbage refused" '! check x "SESSION_CLOSE_KEY=shift+q" && ! check x "SESSION_CLOSE_KEY=ctrl+alt+" && ! check x "SESSION_CLOSE_KEY=ctrl+x+q" &&
  ! check x "SESSION_CLOSE_KEY=q" && ! check x "SESSION_CLOSE_KEY=ctrl+alt+é"'
printf 'SESSION_CLOSE_KEY=ctrl+alt+q\n' > $OTR_CONF; rm -f $OTR_KRUN/kiosk.userclose
ok "rdp-action.sh: lists the combination, a press of it leaves the flag and keeps the keys from Windows, another combination nothing" '[ "$(bash $OTR/rdp-action.sh key)" = ctrl+alt+q ] &&
  [ -z "$(bash $OTR/rdp-action.sh key ctrl+alt+x)" ] && [ ! -e $OTR_KRUN/kiosk.userclose ] && [ "$(bash $OTR/rdp-action.sh key ctrl+alt+q)" = key-local ] && [ -e $OTR_KRUN/kiosk.userclose ] &&
  [ -z "$(bash $OTR/rdp-action.sh xevent)" ]'
rm -f $OTR_KRUN/kiosk.userclose; : > $OTR_CONF
ok "rdp-action.sh: without a combination it watches nothing" '[ -z "$(bash $OTR/rdp-action.sh key)" ]'
for l in en de fr it nl; do ok "language $l: the texts of the session bar and of the close key" '( otr_lang_load $OTR/lang/'$l'.txt; [ -n "$L_F_SESSIONBAR" ] && [ -n "$L_H_SESSIONBAR" ] && [ -n "$L_F_CLOSEKEY" ] && [ -n "$L_H_CLOSEKEY" ] && [ -n "$L_BAD_CLOSEKEY" ] )'; done
# --- more Wi-Fi networks (the main one, three more of the settings, up to 10 of the device itself)
WC=/etc/wpa_supplicant/openthinrdp-wifi.conf; rm -f $WC /etc/openthinrdp/wifi-known; : > $OTR_CONF
K1=$(printf "a%.0s" $(seq 64)); K2=$(printf "b%.0s" $(seq 64))
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\nWIFI_SSID_2=Office B\n' > $OTR_CONF
python3 -c "import sys; sys.path.insert(0, \"$OTR\"); from otr.net import wifi; wifi.update({\"1\": \"$K1\", \"2\": \"$K2\"})"
printf 'WIFI_SSID_3=Branch\nWIFI_PSK_3=branchpass1\n' > "$T"
ok "settings: another network with its password: kept as a hash for the comparison, never in clear" 'P=$($OTR/save-config.sh "$T" --print 2>&1) && echo "$P" | grep -qx "WIFI_SSID_3=Branch" &&
  echo "$P" | grep -Eq "^WIFI_PSK_3=[0-9a-f]{64}$" && ! echo "$P" | grep -q branchpass1 && echo "$P" | grep -Eq "^WIFI_PSK_2=[0-9a-f]{64}$"'
ok "settings: another network new without its password, or a password too short, refused" '! check x "WIFI_SSID_4=Nokey" && ! check x "$(printf "WIFI_SSID_4=X\nWIFI_PSK_4=short")" && ! check x "WIFI_SSID_4=a\"b"'
cp $OTR_CONF /tmp/wf.conf; [ -f $OTR_LIB/central-common.conf ] && mv $OTR_LIB/central-common.conf /tmp/wf.cc
printf 'WIFI_SSID_3=Branch\r\nWIFI_PSK_3=branchpass1\r\n' > $OTR_LIB/central-common.conf; : > $OTR_EVENTS
$OTR/central-apply.sh; $OTR/central-apply.sh
ok "central settings: the key of another network is a secret like WIFI_PSK: applied once, compared by hash, never shown" '[ "$(grep -c "central configuration applied" $OTR_EVENTS)" = 1 ] &&
  grep -q "WIFI_PSK_3(hidden)" $OTR_EVENTS && ! grep -q branchpass1 $OTR_EVENTS $OTR_LIB/central-status && grep -q "^in line" $OTR_LIB/central-status'
rm -f $OTR_LIB/central-common.conf; [ -f /tmp/wf.cc ] && mv /tmp/wf.cc $OTR_LIB/central-common.conf; cp /tmp/wf.conf $OTR_CONF
for l in en de fr it nl; do ok "language $l: the texts of the saved Wi-Fi networks" '( otr_lang_load $OTR/lang/'$l'.txt; for v in L_WP_ADDED L_WP_FORGET L_WP_FORGOTTEN L_WP_AWAY L_WP_KNOWN_MAIN L_WP_KNOWN_EXTRA L_WP_KNOWN_PERSONAL; do [ -n "${!v}" ] || exit 1; done )'; done
ok "report and anonymous data: the networks by name in the status, by number only in the anonymous data" 'reportrun && grep -q "^WIFI_NETWORKS=" /run/openthinrdp-status.txt && $OTR/stats.sh --print | grep -q "^otr_week wifi_networks=[0-9]"'
rm -f $WC /etc/openthinrdp/wifi-known; : > $OTR_CONF
# --- a secret the TPM does not give back at one start is kept and tried again
# a fake TPM that seals, then never gives back (the decrypt calls counted); sleep made instant
SB=$(mktemp -d); printf '#!/bin/bash\nexit 0\n' > $SB/sleep
# the real systemd-analyze and systemd-creds of /usr/local/bin, if any, are put back after these tests
for b in systemd-analyze systemd-creds; do [ -e /usr/local/bin/$b ] && cp -p /usr/local/bin/$b /tmp/$b.keep; done
printf '#!/bin/bash\nin="${@: -2:1}"; out="${@: -1}"\ncase "$1" in\n  encrypt) { echo SEALED; base64 -w0 "$in"; } > "$out" ;;\n  decrypt) tail -n +2 "$in" | base64 -d > "$out" ;;\n  *) exit 1 ;;\nesac\n' > /tmp/creds.real
printf '#!/bin/bash\n[ "$1" = decrypt ] && { echo x >> /tmp/unseal.tries; exit 1; }\nexec /tmp/creds.real "$@"\n' > $SB/systemd-creds
printf '#!/bin/bash\n[ "$1" = has-tpm2 ] || exit 1\nexit 0\n' > /usr/local/bin/systemd-analyze
printf '#!/bin/bash\nexec /tmp/creds.real "$@"\n' > /usr/local/bin/systemd-creds
chmod 755 $SB/sleep $SB/systemd-creds /tmp/creds.real /usr/local/bin/systemd-analyze /usr/local/bin/systemd-creds
rm -rf $OTR_SEALED /run/openthinrdp /tmp/unseal.tries; otr_krun; : > $OTR_EVENTS
printf 'username=svc\npassword=Tries1\n' > $OTR_ETC/smb.cred; chmod 600 $OTR_ETC/smb.cred; $OTR/secrets.sh
sk(){ rm -rf /run/openthinrdp; otr_krun; PATH=$SB:$PATH $OTR/secrets.sh; }
sk
ok "secrets: three tries at a start, kept for the next start, the event says so" '[ "$(wc -l < /tmp/unseal.tries)" = 3 ] && [ "$(cat $OTR_SEALED/smb.cred.fails)" = 1 ] &&
  [ -s $OTR_SEALED/smb.cred.cred ] && grep -q "secrets not readable from the TPM at this start: smb.cred" $OTR_EVENTS'
sk; sk
ok "secrets: given up only after 3 starts in a row, set aside, the event says so" '[ ! -e $OTR_SEALED/smb.cred.cred ] && [ -e $OTR_SEALED/smb.cred.cred.unreadable ] &&
  [ ! -e $OTR_SEALED/smb.cred.fails ] && grep -q "secrets NOT readable from the TPM: smb.cred" $OTR_EVENTS'
rm -rf $OTR_SEALED /run/openthinrdp /usr/local/bin/systemd-analyze /usr/local/bin/systemd-creds /tmp/creds.real /tmp/unseal.tries /tmp/faketpm $OTR_ETC/smb.cred $SB; otr_krun
for b in systemd-analyze systemd-creds; do [ -e /tmp/$b.keep ] && mv /tmp/$b.keep /usr/local/bin/$b; done
ok "secrets: the Wi-Fi list of the device is one of the secrets kept in the TPM" '( . $OTR/lib/secrets.sh; [ -n "${OTR_SECRET_FILES[wifi-known]:-}" ] )'
# --- what went wrong, sent at once
cp $OTR_EVENTS /tmp/events.keep; : > $OTR_EVENTS; L=/var/lib/openthinrdp
SB=$(mktemp -d); GU=http://127.0.0.1:18098/batch/
python3 -c '
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = s.rfile.read(int(s.headers.get("Content-Length", 0)))
        open(sys.argv[1], "ab").write(b + b"\n")
        s.send_response(200); s.end_headers(); s.wfile.write(b"{\"status\":\"Ok\"}")
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", 18098), H).serve_forever()' "$SB/sent" & GS=$!
for i in $(seq 20); do python3 -c 'import socket; socket.create_connection(("127.0.0.1", 18098), 1)' 2>/dev/null && break; sleep 0.5; done
evs(){ python3 -c "import json,sys; print(' '.join(e['event'] for e in json.loads(open(sys.argv[1]).read().splitlines()[-1])['batch']))" "$SB/sent"; }
sent(){ local n; n=$(grep -c . "$SB/sent" 2>/dev/null); echo "${n:-0}"; }
drop(){ echo "$(date '+%F %T') session of u DROPPED after 5 s (error 147, code 147): x" >> $OTR_EVENTS; }
rm -f $L/stats-sent $L/stats-version $L/stats-errors-sent $L/stats-errors-checked; printf 'ANON_STATS=full\n' > $OTR_CONF
OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the first week sent, its version kept" '[ "$(sent)" = 1 ] && [ "$(cat $L/stats-version)" = "$(cat $OTR/VERSION)" ]'
touch -d "-5 sec" $L/stats-sent; sleep 1; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: an error sent at once, alone (no week)" '[ "$(sent)" = 2 ] && [ "$(evs)" = otr_errors ]'
sleep 1; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: another error within 10 minutes waits" '[ "$(sent)" = 2 ]'
touch -d "-11 min" $L/stats-errors-sent; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: after 10 minutes the waiting error is sent" '[ "$(sent)" = 3 ] && [ "$(evs)" = otr_errors ]'
OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: nothing new, nothing sent" '[ "$(sent)" = 3 ]'
echo 0.0.1 > $L/stats-version; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: after an update the week is sent at once" '[ "$(sent)" = 4 ] && [ "$(evs)" = otr_week ] && [ "$(cat $L/stats-version)" = "$(cat $OTR/VERSION)" ]'
rm -f $L/stats-version; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: a device with no version sent yet (stamp of the week, no version) sends its week at once" '[ "$(sent)" = 5 ]'
printf 'ANON_STATS=errors\n' > $OTR_CONF; sleep 1; touch -d "-11 min" $L/stats-errors-sent; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data, errors only: the error at once too" '[ "$(sent)" = 6 ] && [ "$(evs)" = otr_errors ]'
rm -f $L/stats-first-connection; sleep 1; touch -d "-11 min" $L/stats-errors-sent; echo "$(date '+%F %T') session of u opened (broker x)" >> $OTR_EVENTS; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the first desktop sent at once, then marked" '[ "$(sent)" = 7 ] && evs | grep -qw otr_first && [ -f $L/stats-first-connection ]'
sleep 1; touch -d "-11 min" $L/stats-errors-sent; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the first desktop never again" '[ "$(sent)" = 8 ] && ! evs | grep -qw otr_first'
kill $GS 2>/dev/null; wait $GS 2>/dev/null; rm -rf "$SB" $L/stats-sent $L/stats-version $L/stats-errors-sent $L/stats-errors-checked $L/stats-first-connection; : > $OTR_CONF; mv /tmp/events.keep $OTR_EVENTS
# system files owned by the kiosk account (ISOs built from a copied cache): the build of the image refuses such
# files, so no device gets them
id kiosk >/dev/null 2>&1 || useradd -M kiosk
mkdir -p /home/kiosk; chown kiosk: /home/kiosk
ok "fix-owners: gone (its work was done by 0.4.3), taken off the devices by the update; the image build still refuses files of a user account" '[ ! -e $OTR/fix-owners.sh ] &&
  grep -q "^rm -f \$OTR/fix-owners.sh " /src/management/publish/install.sh && grep -q "files of the image owned by a user account" /src/image/iso/inside.sh'
