# Tests of settings saved over values not valid any more, the logo, the Wi-Fi networks. Sourced by run-tests.sh (ok, $OTR and what
# the parts before set up).
# --- a saved value no longer valid must not block every save, and the Wi-Fi page must not drop the Wi-Fi
printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=anna\n' >$OTR_CONF
printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=bruno\n' >"$T"
ok "settings: a saved value not valid any more and not changed now is back to the default, the rest saved, said with NOTE" \
  'out=$($OTR/save-config.sh "$T" --heal 2>&1) &&
  grep -qx "DEFAULT_USER=bruno" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ] &&
    echo "$out" | grep -q "^NOTE: .*SHUTDOWN_SECS" &&
  grep -q "back to the project default: SHUTDOWN_SECS" $OTR_EVENTS'
printf 'SHUTDOWN_SECS=abc\n' >$OTR_CONF
printf 'DEFAULT_USER=bruno\n' >"$T"
ok "settings: without --heal (central settings, first boot) a saved value not valid still refuses the save" \
  '! $OTR/save-config.sh "$T" >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF'
ok "settings: also when the saved value is not in the input at all (the Wi-Fi page)" \
  '$OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF &&
  [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
printf 'SHUTDOWN_SECS=abc\n' >$OTR_CONF
printf 'SHUTDOWN_SECS=xyz\nDEFAULT_USER=bruno\n' >"$T"
ok "settings: a value not valid typed now is still refused, nothing saved" \
  '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF &&
  ! grep -q bruno $OTR_CONF'
printf 'SHUTDOWN_SECS=abc\n' >$OTR_CONF
printf 'DEFAULT_USER=bruno\n' >"$T"
ok "settings: --print heals the same way and changes nothing" 'P=$($OTR/save-config.sh "$T" --print --heal 2>&1) &&
  echo "$P" | grep -qx "SHUTDOWN_SECS=10" && ! echo "$P" | grep -q "^NOTE" && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF'
# a key the management folder sets is not healed: the dialog sends it back as it is with --heal, the rest is saved and
# that value stays as it is (never the default in its place); the same key not central is healed
printf 'SHUTDOWN_SECS=abc\n' >$OTR_CONF
printf 'SHUTDOWN_SECS=30\n' >$OTR_LIB/central-common.conf
printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=bruno\n' >"$T"
ok "settings: a saved value not valid that the management folder sets is left as it is (--heal): the rest saved, never the default in its place; the same key not central is healed" \
  '$OTR/save-config.sh "$T" --heal >/dev/null 2>&1 &&
  grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF && grep -q bruno $OTR_CONF && rm -f $OTR_LIB/central-common.conf &&
    $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF'
# a value changed now that is not valid stays an error, central or not
printf 'SHUTDOWN_SECS=30\n' >$OTR_CONF
printf 'SHUTDOWN_SECS=30\n' >$OTR_LIB/central-common.conf
printf 'SHUTDOWN_SECS=abc\n' >"$T"
ok "settings: a value not valid typed now is refused with --heal too" \
  '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=30" $OTR_CONF'
rm -f $OTR_LIB/central-common.conf
rm -f /etc/wpa_supplicant/openthinrdp-wifi.conf
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\n' >$OTR_CONF
printf 'WIFI=on\nWIFI_SSID=Office\nDEFAULT_USER=carla\n' >"$T"
ok "settings: Wi-Fi on and its key no longer readable: the other settings saved, the Wi-Fi left as it is, said with NOTE" \
  'out=$($OTR/save-config.sh "$T" --heal 2>&1) &&
  grep -qx "DEFAULT_USER=carla" $OTR_CONF && grep -qx "WIFI=on" $OTR_CONF && grep -qx "WIFI_SSID=Office" $OTR_CONF &&
    echo "$out" | grep -q "^NOTE: .*Office" &&
  grep -q "Wi-Fi key of Office is not readable" $OTR_EVENTS'
printf 'WIFI=on\nWIFI_SSID=Other\n' >"$T"
ok "settings: another Wi-Fi network without its password is still refused" \
  '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "WIFI_SSID=Office" $OTR_CONF'
: >$OTR_CONF
# --- the logo; the project's boot picture on its dark card on light background colours
ok "logo: the project ships the transparent boot picture, the same on its card, and a dialog logo within 240 x 90" \
  'python3 -c "
import struct, sys
def size(f):
    b = open(f, \"rb\").read(32); assert b[:8] == b\"\\x89PNG\\r\\n\\x1a\\n\"; return struct.unpack(\">II\", b[16:24]), b[25]
for f in (\"splash\", \"splash-card\"):
    (w, h), t = size(\"/src/image/branding/%s.png\" % f); assert t == 6 and w <= 640 and h <= 400, (f, w, h, t)
(w, h), t = size(\"/src/image/branding/logo.png\"); assert w <= 240 and h <= 90, (w, h)
"'
# --- the device file must not freeze site.conf and the defaults; unknown choices; interfaces
: >$OTR_CONF
printf 'SHUTDOWN_SECS=10\nDEFAULT_USER=dora\nANON_STATS=full\nTRANSPORT=auto\n' >"$T"
ok "settings: a value equal to what the device inherits is not written into the device file (site.conf and the defaults keep counting); ANON_STATS always" \
  '$OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  grep -qx "DEFAULT_USER=dora" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF &&
    ! grep -q "^TRANSPORT=" $OTR_CONF && grep -qx "ANON_STATS=full" $OTR_CONF'
printf 'SHUTDOWN_SECS=30\n' >$OTR_CONF
printf 'SHUTDOWN_SECS=10\n' >"$T"
ok "settings: a key of the device file set back to the inherited value is dropped from it (it follows site.conf and the defaults again)" \
  '$OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
: >$OTR_CONF
# --- closing the session from the device, both off by default
ck() {
  printf 'SESSION_CLOSE_KEY=%s\n' "$1" >"$T"
  $OTR/save-config.sh "$T" --print 2>/dev/null | sed -n 's/^SESSION_CLOSE_KEY=//p'
}
ok "session bar and close key: off and empty by default" '[ "$(cfg SESSION_BAR)" = off ] &&
  [ -z "$(cfg SESSION_CLOSE_KEY)" ]'
ok "close key: written in FreeRDP's form (lower case, shift ctrl alt super, then the key); Control and Win understood" \
  '[ "$(ck "Ctrl+Alt+Q")" = ctrl+alt+q ] &&
  [ "$(ck "alt + control + F12")" = ctrl+alt+f12 ] && [ "$(ck "Win+E")" = super+e ] &&
    [ "$(ck "Ctrl+Shift+End")" = shift+ctrl+end ] && [ -z "$(ck "")" ]'
ok "close key: Shift alone, no key, two keys or garbage refused" '! check x "SESSION_CLOSE_KEY=shift+q" &&
  ! check x "SESSION_CLOSE_KEY=ctrl+alt+" && ! check x "SESSION_CLOSE_KEY=ctrl+x+q" &&
  ! check x "SESSION_CLOSE_KEY=q" && ! check x "SESSION_CLOSE_KEY=ctrl+alt+é"'
printf 'SESSION_CLOSE_KEY=ctrl+alt+q\n' >$OTR_CONF
rm -f $OTR_KRUN/kiosk.userclose
ok "rdp-action.sh: lists the combination, a press of it leaves the flag and keeps the keys from Windows, another combination nothing" \
  '[ "$(bash $OTR/rdp-action.sh key)" = ctrl+alt+q ] &&
  [ -z "$(bash $OTR/rdp-action.sh key ctrl+alt+x)" ] && [ ! -e $OTR_KRUN/kiosk.userclose ] &&
    [ "$(bash $OTR/rdp-action.sh key ctrl+alt+q)" = key-local ] && [ -e $OTR_KRUN/kiosk.userclose ] &&
  [ -z "$(bash $OTR/rdp-action.sh xevent)" ]'
rm -f $OTR_KRUN/kiosk.userclose
: >$OTR_CONF
ok "rdp-action.sh: without a combination it watches nothing" '[ -z "$(bash $OTR/rdp-action.sh key)" ]'
# --- more Wi-Fi networks (the main one, three more of the settings, up to 10 of the device itself)
WC=/etc/wpa_supplicant/openthinrdp-wifi.conf
rm -f $WC /etc/openthinrdp/wifi-known
: >$OTR_CONF
K1=$(printf "a%.0s" $(seq 64))
K2=$(printf "b%.0s" $(seq 64))
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\nWIFI_SSID_2=Office B\n' >$OTR_CONF
python3 -c "import sys; sys.path.insert(0, \"$OTR\"); from otr.net import wifi; wifi.update({\"\": \"$K1\", \"_2\": \"$K2\"})"
printf 'WIFI_SSID_3=Branch\nWIFI_PSK_3=branchpass1\n' >"$T"
ok "settings: another network with its password: kept as a hash for the comparison, never in clear" \
  'P=$($OTR/save-config.sh "$T" --print 2>&1) && echo "$P" | grep -qx "WIFI_SSID_3=Branch" &&
  echo "$P" | grep -Eq "^WIFI_PSK_3=[0-9a-f]{64}$" && ! echo "$P" | grep -q branchpass1 && echo "$P" |
    grep -Eq "^WIFI_PSK_2=[0-9a-f]{64}$"'
ok "settings: another network new without its password, or a password too short, refused" \
  '! check x "WIFI_SSID_4=Nokey" && ! check x "$(printf "WIFI_SSID_4=X\nWIFI_PSK_4=short")" &&
  ! check x "WIFI_SSID_4=a\"b"'
cp $OTR_CONF /tmp/wf.conf
[ -f $OTR_LIB/central-common.conf ] && mv $OTR_LIB/central-common.conf /tmp/wf.cc
printf 'WIFI_SSID_3=Branch\r\nWIFI_PSK_3=branchpass1\r\n' >$OTR_LIB/central-common.conf
: >$OTR_EVENTS
$OTR/run settings.folder
$OTR/run settings.folder
ok "central settings: the key of another network is a secret like WIFI_PSK: applied once, compared by hash, never shown" \
  '[ "$(grep -c "central configuration applied" $OTR_EVENTS)" = 1 ] &&
  grep -q "WIFI_PSK_3(hidden)" $OTR_EVENTS && ! grep -q branchpass1 $OTR_EVENTS $OTR_LIB/central-status &&
    grep -q "^in line" $OTR_LIB/central-status'
rm -f $OTR_LIB/central-common.conf
[ -f /tmp/wf.cc ] && mv /tmp/wf.cc $OTR_LIB/central-common.conf
cp /tmp/wf.conf $OTR_CONF
ok "report and anonymous data: the networks by name in the status, by number only in the anonymous data" 'reportrun &&
  grep -q "^WIFI_NETWORKS=" /run/openthinrdp-status.txt && $OTR/run stats --print |
  grep -q "^otr_week wifi_networks=[0-9]"'
rm -f $WC /etc/openthinrdp/wifi-known
: >$OTR_CONF
