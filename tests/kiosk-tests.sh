# Tests of the kiosk: keyboard and language, the versions an update comes from, the units, the image per kind of PC,
# the wait after a session. Sourced by run-tests.sh (ok, $OTR).
ok "keyboard and language: none fixed by the site file of the ISO (asked at first start), no layout in the defaults" \
  'grep -qx "KEYBOARD=" $OTR/defaults.conf &&
  none "^KEYBOARD=" /src/image/site.example/site.conf &&
    none "^LANGUAGE=" /src/image/site.example/site.conf && grep -qx "LANGUAGE=en" $OTR/defaults.conf'
# the versions an update comes from: FROM_MIN and later; an older device goes through an intermediate release, whose
# update still has the older migrations. Every migration left says its version, none older than FROM_MIN
IS=/src/management/publish/install.sh
FM=$(mktemp -d)
{
  echo 'log(){ echo "$*"; }'
  echo "OTR=$FM"
  sed -n '/^FROM_MIN=/,/^# 2) /p' "$IS"
  echo check_version
} >$FM/floor.sh
fl() {
  if [ -n "$1" ]; then echo "$1" >$FM/VERSION; else rm -f "$FM/VERSION"; fi
  bash "$FM/floor.sh"
}
ok "update: only from the minimum version on; an older device is told to take the step release first, nothing touched" \
  'silent fl 0.4.3 && silent fl 0.4.4 &&
  silent fl 0.10.0 && fl 0.4.2 |
    grep -q "has OpenThinRDP 0.4.2, this update needs 0.4.3 or later: install 0.4.4 first (UPDATE_TO=0.4.4)" &&
    exits 1 fl 0.3.15 >/dev/null && exits 1 fl "" >/dev/null &&
  [ "$(grep -nx "check_version" $IS | cut -d: -f1)" -lt "$(grep -nx "load_libraries" $IS | cut -d: -f1)" ]'
ok "update: every migration says the version that made it needed, none older than FROM_MIN" \
  '( m=$(sed -n "/^migrations()/,/^}/p" $IS | grep -B1 "^  rm " | grep -v "^--\|^  rm \|^migrations\|^    ");
  [ -n "$m" ] &&
  lacks "$m" -v "^  # [0-9]*\.[0-9]*\.[0-9]*: " && for v in $(echo "$m" | sed "s/^  # \([0-9.]*\):.*/\1/");
    do dpkg --compare-versions "$v" ge "$(sed -n "s/^FROM_MIN=//p" $IS)" ||
  exit 1; done )'
rm -rf "$FM"
ok "update: the close key of the last session of the kiosk of before keeps the library that reads it" \
  '( C=$(mktemp -d)
  trap "rm -rf $C" EXIT; mkdir $C/lib
  printf "cfg() { :; }\n" >$C/lib/common.sh
  echo ". /opt/openthinrdp/lib/common.sh" >$C/rdp-action.sh
  eval "$(fn $IS keep_close_key)"; must() { "$@"; }
  OTR=$C; keep_close_key
  grep -q "^cfg()" $C/lib/kiosk-common.sh && grep -qx ". /opt/openthinrdp/lib/kiosk-common.sh" $C/rdp-action.sh &&
    : >$C/lib/common.sh && keep_close_key && grep -q "^cfg()" $C/lib/kiosk-common.sh )'
ok "update: every script of 0.4.x no longer shipped leaves the device, with the update or with the next session" \
  '( C=$(mktemp -d)
  trap "rm -rf $C" EXIT; mkdir $C/lib
  for f in apply auto-update background boot branding browser browser-install browser-policy central-apply firmware \
    install-finish keep-session-log kiosk need persist report schedule secrets security-updates site-stick stats ui \
    usb-eject usb-hold usb-mount vncbridge wifi-broadcom wol lib/browsers lib/eap lib/kiosk-rdp lib/lang lib/netif \
    lib/report-status lib/secrets lib/signatures lib/usb rdp-action; do
    case $f in background | ui | vncbridge) : >$C/$f.py ;; *) : >$C/$f.sh ;; esac
  done
  : >$C/openbox-rc.xml
  eval "$(fn $IS migrations)"; OTR=$C OTR_LIB=$C/state; migrations
  U=/src/rootfs/etc/systemd/system/openthinrdp-session.service
  joined() { sed -e :a -e "/\\\\\$/{N;s/\\\\\n//;ta}" "$1"; }
  joined $U | sed -n "s/^ExecStartPre=+\/bin\/sh -c .\(cd .*rm -f .*\).$/\1/p" | sed "s|/opt/openthinrdp|$C|" >$C.cmd
  while read -r c; do sh -c "$c"; done <$C.cmd; rm -f $C.cmd
  left=$(cd $C && find . -type f); [ -z "$left" ] || { echo "$left"; false; } )'
ok "keyboard: the settings take it empty (it follows the language) or a layout, never a malformed one" \
  'check x "KEYBOARD=" && check x "KEYBOARD=fr" && refused x "KEYBOARD=fr;x"'
# the units: one list for the image and for an update (lib/units.sh), so what a new version enables or masks reaches
# every device; systemctl faked, what it is asked written down
mkdir -p /tmp/fakesc && printf '#!/bin/sh\necho "$*" >> /tmp/fakesc/log\n' >/tmp/fakesc/systemctl &&
  chmod +x /tmp/fakesc/systemctl
(
  PATH=/tmp/fakesc:$PATH
  const "$OTR/lib/units.sh" OTR_GENERATOR_DIR /tmp/fakesc/gen
  . "$OTR/lib/units.sh"
  units_set
)
r=$?
ok "units: OpenThinRDP's services and kiosk screen on, no tty1 login, no sleep, no e2scrub, updates never masked" \
  '[ $r = 0 ] && L=/tmp/fakesc/log &&
  for u in session.service firmware.timer broadcom.service site-stick.service;
    do grep -q "^enable .*openthinrdp-$u" $L || exit 1; done &&
  grep -qx "disable getty@tty1.service" $L &&
  grep -q "^mask sleep.target .*e2scrub_all.timer" $L && grep -qx "unmask apt-daily.timer apt-daily-upgrade.timer" $L'
ok "units: the shutdown helper of the upgrades left to them, and never stopped (an upgrade may be running)" \
  'grep -qx "disable unattended-upgrades.service" /tmp/fakesc/log &&
  none "^stop\|--now\|^mask.*unattended" /tmp/fakesc/log'
ok "units: the SSH generator of systemd masked (no vsock lines counted as errors of the kernel)" \
  '[ "$(readlink /tmp/fakesc/gen/systemd-ssh-generator)" = /dev/null ]'
ok "units: Ctrl+Alt+Del on a text console (X not there) does not restart the device" \
  'grep -q "^mask .*ctrl-alt-del.target" /tmp/fakesc/log'
const_back "$OTR/lib/units.sh"
rm -rf /tmp/fakesc
# every unit of OpenThinRDP that is meant to be enabled is in the list; the timer of the hours is on only where they
# are (otr/apply.py), the watch of the cable only with a fixed address (otr/net/apply.py), the sign-in to the proxy only
# when PROXY names a user (otr/apply.py)
ok "units: none of OpenThinRDP's units with an [Install] section is left out of the list" '(
  . /src/rootfs/opt/openthinrdp/lib/units.sh
  for f in /src/rootfs/etc/systemd/system/openthinrdp-*; do
    n=${f##*/}
    [ -f $f ] && grep -qx "\[Install\]" $f && [ $n != openthinrdp-schedule.timer ] && [ $n != openthinrdp-proxy.service ] &&
      [ $n != openthinrdp-growroot.service ] && [ $n != openthinrdp-cable.path ] || continue
    grep -qw -- "$n" <<<"${OTR_UNITS_ON[*]}" || { echo "$n not enabled"; exit 1; }
  done )'
# the event log is cut by the report under the same lock: a line written meanwhile waits, it is not lost
ok "events: a line waits while the log is locked, then is written" '( . $OTR/lib/common.sh
  OTR_EVENTS=$(mktemp)
  exec 8>>$OTR_EVENTS
  flock 8
  ev waited &
  sleep 0.5
  a=$(cat $OTR_EVENTS)
  flock -u 8
  wait
  [ -z "$a" ] && grep -q " waited$" $OTR_EVENTS; r=$?; rm -f $OTR_EVENTS; exit $r )'
# kiosk-after-session.sh as it is, with pgrep, pkill and systemctl stand-ins (the sign-in screen and X: names in
# /tmp/af/up; the wait for the session: further down)
AF=/tmp/af
mkdir -p "$AF/bin"
printf '#!/bin/bash\ncase "$*" in *xfreerdp3*) grep -qx rdp /tmp/af/up ;; *OtrLogin*) grep -qx login /tmp/af/up ;; '\
'*Xorg*) grep -qx x /tmp/af/up ;; *) exit 1 ;; esac\n' >$AF/bin/pgrep
printf '#!/bin/bash\nexit 0\n' >$AF/bin/pkill
printf '#!/bin/bash\necho "$*" >> /tmp/af/sc\n' >$AF/bin/systemctl
chmod +x "$AF"/bin/*
after() {
  rm -f "$AF/sc" "$OTR_KRUN/openthinrdp-poweroff-pending"
  printf '%s\n' "$@" >$AF/up
  [ -z "${OFF-}" ] || : >$OTR_KRUN/openthinrdp-poweroff-pending
  PATH=$AF/bin:$PATH timeout 20 "$OTR/kiosk-after-session.sh" >/dev/null 2>&1
}
ok "after an update with a session open: a Shut down from the kiosk of before is respected" 'OFF=1 after x login &&
  [ ! -e $AF/sc ]'
ok "after an update with a session open: X gone with the session is restarted" 'after &&
  grep -qx "start openthinrdp-session.service" $AF/sc'
# the person disconnects and connects again while X is about to be stopped: a session that came back is waited for
printf '#!/bin/bash\ncase "$*" in *xfreerdp3*) n=$(($(cat /tmp/af/n)+1)); echo $n >/tmp/af/n; '\
'[ $n = 3 ] || [ $n = 4 ] ;; '\
'*OtrLogin*) [ $(cat /tmp/af/n) -ge 5 ] ;; *Xorg*) grep -qx x /tmp/af/up ;; *) exit 1 ;; esac\n' >$AF/bin/pgrep
printf '#!/bin/bash\necho "session checks before the kill: $(cat /tmp/af/n)" >>/tmp/af/killed\n' >$AF/bin/pkill
echo 0 >$AF/n
ok "after an update: a session opened again is never closed, the new kiosk waits for its end" 'after x &&
  [ "$(wc -l <$AF/killed)" = 1 ] && [ $(sed "s/.*: //" $AF/killed) -ge 5 ]'
rm -rf "$AF" "$OTR_KRUN/openthinrdp-poweroff-pending"
ok "the secrets unit never pulls tpm2.target (on Debian it waits 90 s for a TPM a device may not have)" \
  'none "^Wants=.*tpm2.target" /src/rootfs/etc/systemd/system/openthinrdp-secrets.service'
ok "session: after logind, boot picture and secrets only, not the network (user-sessions); boot settings run below it" \
  'grep -qx "After=systemd-logind.service plymouth-start.service openthinrdp-secrets.service" '\
'/src/rootfs/etc/systemd/system/openthinrdp-session.service &&
  none "^After=.*systemd-user-sessions" /src/rootfs/etc/systemd/system/openthinrdp-session.service &&
    none pam_nologin /src/rootfs/etc/pam.d/openthinrdp-session &&
  grep -qx "Nice=10" /src/rootfs/etc/systemd/system/openthinrdp-boot.service'
# the parts of the image that are for one kind of PC, run as they are with pretend commands: what each of the two asks
# for
image_parts() {
  (
    arch=$1
    dpkg() { echo "$arch"; }
    apt-get() { echo "apt $*"; }
    python3() { echo "run $*"; }
    modinfo() { echo "pci:v*d*sv*sd*bc02sc80i*"; }
    ls() { echo 6.12.1-test; }
    eval "$(fn /src/image/chroot.sh newer_firmware)"
    eval "$(fn /src/image/chroot.sh broadcom)"
    newer_firmware
    broadcom
  )
}
ok "image: firmware of recent PCs and Broadcom's wl for the image kernel on a PC, none of them on a Raspberry Pi" \
  'image_parts amd64 | grep -q "^apt .*firmware-iwlwifi" && image_parts amd64 |
    grep -qx "run -I $OTR/run broadcom.build 6.12.1-test" && lacks "$(image_parts arm64)" "iwlwifi\|broadcom"'
# the wait after a session never restarts X while FreeRDP runs (a fake one: a file says it is alive); when it ends the
# restart is called
t_after_wait() { (
  d=$(mktemp -d)
  touch "$d/alive"
  printf '#!/bin/sh\necho >>%s/asked\ncase "$*" in *xfreerdp3*) [ -e %s/alive ] ;; *) exit 1 ;; esac\n' \
    "$d" "$d" >$d/pgrep
  printf '#!/bin/sh\nexec /bin/sleep 0.1\n' >$d/sleep
  printf '#!/bin/sh\nexit 0\n' >$d/pkill
  printf '#!/bin/sh\necho "$*" >> %s/restart\n' "$d" >$d/systemctl
  chmod +x "$d"/*
  : >$OTR_EVENTS
  PATH=$d:$PATH "$OTR/kiosk-after-session.sh" &
  p=$!
  until_true '[ "$(wc -l <$d/asked)" -ge 5 ]' # it has looked for the session, again and again
  a=0
  [ ! -e $d/restart ] && kill -0 "$p" 2>/dev/null && a=1
  rm -f "$d/alive"
  wait "$p"
  r=$?
  b=0
  [ -e $d/restart ] && b=1
  rm -rf "$d"
  [ $a = 1 ] && [ $r = 0 ] && [ $b = 1 ]
); }
ok "after an update with a session open: the wait never restarts X while the session runs, restarts it when it ends" \
  't_after_wait'
# a pgrep that cannot answer (its status 3) is not "no session": nothing is restarted until it says so
t_after_blind() { (
  d=$(mktemp -d)
  printf '#!/bin/sh\necho >>%s/asked\ncase "$*" in *xfreerdp3*) [ -e %s/answers ] && exit 1; exit 3 ;; '\
'*) exit 1 ;; esac\n' \
    "$d" "$d" >$d/pgrep
  printf '#!/bin/sh\nexec /bin/sleep 0.1\n' >$d/sleep
  printf '#!/bin/sh\nexit 0\n' >$d/pkill
  printf '#!/bin/sh\necho "$*" >> %s/restart\n' "$d" >$d/systemctl
  chmod +x "$d"/*
  PATH=$d:$PATH timeout 20 "$OTR/kiosk-after-session.sh" &
  p=$!
  until_true '[ "$(wc -l <$d/asked)" -ge 5 ]'
  [ ! -e $d/restart ]
  a=$?
  : >$d/answers
  wait "$p" && [ -e $d/restart ] && [ $a = 0 ]
  r=$?
  rm -rf "$d"
  return "$r"
); }
ok "after an update: a pgrep that cannot answer is not taken for the end of the session" 't_after_blind'
