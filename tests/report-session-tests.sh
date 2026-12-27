# Tests of the report: the session, the hours of the updates, the inventory. Sourced by run-tests.sh (ok, $OTR).
# --- the report while a session is open: the kiosk starts it with only /args-from on its command line,
# its user in kiosk.user
S=/tmp/sessions
rm -rf "$S"
mkdir -p "$S"
printf '#!/bin/bash\nsleep 300\n' >$S/xfreerdp3
chmod +x "$S/xfreerdp3"
sess_on() {
  echo alice >$OTR_KRUN/kiosk.user
  "$S/xfreerdp3" /args-from:fd:3 &
  XP=$!
  until_true 'pgrep -f "$S/xfreerdp3 /args-from" >/dev/null'
}
sess_off() {
  pkill -P "$XP"
  kill "$XP" 2>/dev/null
  wait "$XP" 2>/dev/null
  rm -f "$OTR_KRUN/kiosk.user"
}
sess_on
reportrun
ok "report: a session open is in the status with its user, and the transport in use" \
  'grep -qx "SESSION=active (alice)" /run/openthinrdp-status.txt &&
  grep -q "^TRANSPORT=.*(in use: tcp" /run/openthinrdp-status.txt'
# the names only from /etc/hosts: a DNS may give a name to any private address (the one of the GitHub runners does)
mkdir -p "$S/hosts-only"
printf '#!/bin/bash\n[ "$1" = hosts ] && awk -v a="$2" '"'"'$1 == a {print; f = 1} END {exit !f}'"'"' /etc/hosts\n' \
  >$S/hosts-only/getent
chmod +x "$S/hosts-only/getent"
echo "10.9.8.7:3389" >$OTR_KRUN/kiosk.vm
cp /etc/hosts /tmp/hosts.otr
echo "10.9.8.7 srvrds2.example.lan srvrds2" >>/etc/hosts
PATH=$S/hosts-only:$PATH reportrun
ok "report: the server of the session by its name in the DNS" \
  'grep -qx "SESSION_SERVER=srvrds2.example.lan" /run/openthinrdp-status.txt'
cp /tmp/hosts.otr /etc/hosts
echo "10.9.8.6:3389" >$OTR_KRUN/kiosk.vm
PATH=$S/hosts-only:$PATH reportrun
ok "report: the server of the session by its address when the DNS has no name for it" \
  'grep -qx "SESSION_SERVER=10.9.8.6" /run/openthinrdp-status.txt'
printf '%s\n' '$(touch /tmp/otr-pwnv):3389' >$OTR_KRUN/kiosk.vm
reportrun
ok "report: a server file that is not an address gives no line and runs nothing" \
  'none "^SESSION_SERVER=" /run/openthinrdp-status.txt && [ ! -e /tmp/otr-pwnv ]'
rm -f "$OTR_KRUN/kiosk.vm" /tmp/hosts.otr
sess_off
reportrun
ok "report: no session, SESSION=none" 'none "^SESSION_SERVER=" /run/openthinrdp-status.txt &&
  grep -qx "SESSION=none" /run/openthinrdp-status.txt &&
  grep -q "^TRANSPORT=.*(in use: no session" /run/openthinrdp-status.txt'
rm -rf "$S"
# --- the hours of the updates (UPDATE_HOURS), the report for the inventory and the peripherals, the sign-in times
ok "UPDATE_HOURS: from-to hours or empty" 'printf "UPDATE_HOURS=2-5\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 |
  grep -qx "UPDATE_HOURS=2-5" && printf "UPDATE_HOURS=02:00\n" > "$T" &&
  refuses $OTR/save-config.sh "$T" --print'
# what the firmware of this PC says of itself: values of the test, in a /sys of its own
DMI=$(mktemp -d)
mkdir -p "$DMI/class/dmi/id"
for f in sys_vendor=Acme "product_name=Thin 9" product_serial=SN123 bios_version=1.2.3 bios_date=04/05/2026; do
  echo "${f#*=}" >$DMI/class/dmi/id/${f%%=*}
done
const "$OTR/otr/hardware.py" SYS "Path(\"$DMI\")"
reportrun
const_back "$OTR/otr/hardware.py"
rm -rf "$DMI"
ok "report: model, serial number and BIOS for the inventory, the peripherals by kind, the jobs" \
  'grep -qx "HW_MODEL=Acme Thin 9" /run/openthinrdp-status.txt &&
  grep -qx "HW_SERIAL=SN123" /run/openthinrdp-status.txt &&
  grep -qx "BIOS=1.2.3 04/05/2026" /run/openthinrdp-status.txt &&
    grep -q "^PERIPHERALS=" /run/openthinrdp-status.txt && grep -q "^JOBS=" /run/openthinrdp-status.txt'
ok "the parts installed at their first use are not in the package list of the image" \
  'L=$(pkg_list amd64 /src/image/packages.list) && [ -n "$L" ] &&
  none -x -E "pcscd|bluez|openvpn|wireguard-tools|chromium" <<<"$L"'
