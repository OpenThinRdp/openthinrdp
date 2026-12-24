# Tests of the kiosk: brokers, keyboard, the screen of the kiosk, secrets in the TPM, USB devices held until the
# desktop. Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
# --- the broker that answered is kept, the desktop told from the welcome screen, the failed attempt in words
# --- the keyboard: it follows the language unless set, can be chosen on the device and applies at once
ok "keyboard and language: none fixed by the site file of the downloadable ISO (the language asked at the first start), no layout by the defaults" 'grep -qx "KEYBOARD=" $OTR/defaults.conf &&
  ! grep -q "^KEYBOARD=" /src/image/site.example/site.conf && ! grep -q "^LANGUAGE=" /src/image/site.example/site.conf && grep -qx "LANGUAGE=en" $OTR/defaults.conf'
# the versions an update comes from: FROM_MIN and later; an older device goes through an intermediate release, whose
# update still has the older migrations. Every migration left says its version, none older than FROM_MIN
IS=/src/management/publish/install.sh
FM=$(mktemp -d)
{
  echo 'log(){ echo "$*"; }'
  echo "OTR=$FM"
  sed -n '/^FROM_MIN=/,/^# 2) /p' $IS
  echo check_version
} >$FM/floor.sh
fl() {
  if [ -n "$1" ]; then echo "$1" >$FM/VERSION; else rm -f $FM/VERSION; fi
  bash $FM/floor.sh
}
ok "update: from the minimum version or later only; an older device is told to install the intermediate release first, nothing touched" '[ -z "$(fl 0.4.3)" ] && [ -z "$(fl 0.4.4)" ] &&
  [ -z "$(fl 0.10.0)" ] && fl 0.4.2 | grep -q "has OpenThinRDP 0.4.2, this update needs 0.4.3 or later: install 0.4.4 first (UPDATE_TO=0.4.4)" && ! fl 0.3.15 >/dev/null && ! fl "" >/dev/null &&
  [ "$(grep -nx "check_version" $IS | cut -d: -f1)" -lt "$(grep -nx "load_libraries" $IS | cut -d: -f1)" ]'
ok "update: every migration says the version that made it needed, none older than FROM_MIN" '( m=$(sed -n "/^migrations()/,/^}/p" $IS | grep -B1 "^  rm " | grep -v "^--\|^  rm \|^migrations\|^    "); [ -n "$m" ] &&
  ! echo "$m" | grep -v "^  # [0-9]*\.[0-9]*\.[0-9]*: " && for v in $(echo "$m" | sed "s/^  # \([0-9.]*\):.*/\1/"); do dpkg --compare-versions "$v" ge "$(sed -n "s/^FROM_MIN=//p" $IS)" ||
  exit 1; done )'
rm -rf $FM
ok "update: every script of 0.4.x no longer shipped leaves the device, with the update or with the next session" '( C=$(mktemp -d)
  trap "rm -rf $C" EXIT; mkdir $C/lib
  for f in apply auto-update background boot branding browser browser-install browser-policy central-apply firmware \
    install-finish keep-session-log kiosk need persist report schedule secrets security-updates site-stick stats ui \
    usb-eject usb-hold usb-mount vncbridge wifi-broadcom wol lib/browsers lib/eap lib/kiosk-rdp lib/lang lib/netif \
    lib/report-status lib/secrets lib/signatures lib/usb; do
    case $f in background | ui | vncbridge) : >$C/$f.py ;; *) : >$C/$f.sh ;; esac
  done
  eval "$(fn $IS migrations)"; OTR=$C OTR_LIB=$C/state; migrations
  U=/src/rootfs/etc/systemd/system/openthinrdp-session.service
  joined() { sed -e :a -e "/\\\\\$/{N;s/\\\\\n//;ta}" "$1"; }
  joined $U | sed -n "s/^ExecStartPre=+\/bin\/sh -c .\(cd .*rm -f .*\).$/\1/p" | sed "s|/opt/openthinrdp|$C|" >$C.cmd
  while read -r c; do sh -c "$c"; done <$C.cmd; rm -f $C.cmd
  left=$(cd $C && find . -type f); [ -z "$left" ] || { echo "$left"; false; } )'
ok "keyboard: the settings take it empty (it follows the language) or a layout, never a malformed one" 'check x "KEYBOARD=" && check x "KEYBOARD=fr" && ! check x "KEYBOARD=fr;x"'
# the screen of the kiosk: a service, not an automatic login on tty1 (Debian's ~/.xinitrc, openbox-session and
# /etc/xdg/openbox/autostart run with dash, common.sh is bash: sourced by dash it stops and X falls back to us). systemd
# -> kiosk.sh -> Xorg: no startx, no xinit, no shell of Debian in between, nothing of the home folder (no
# ~/.bash_profile, no ~/.config/openbox/rc.xml) runs at the start; Openbox beside the kiosk
# (read, not run: no systemd as the first process in the container)
# the key of X is for any name: X does not wait for the rename of a new device
ok "screen of the kiosk: nothing of the old start left in the image (no automatic login, no files in the home folder, no sh)" '[ ! -e /src/rootfs/etc/skel/.xinitrc ] &&
  [ ! -e /src/rootfs/etc/skel/.bash_profile ] && [ ! -e /src/rootfs/etc/skel/.config/openbox/rc.xml ] && [ ! -e /src/rootfs/etc/xdg/openbox/autostart ] &&
  [ ! -e /src/rootfs/etc/systemd/system/getty@tty1.service.d/autologin.conf ]'
# the units: one list for the image and for an update (lib/units.sh), so what a new version enables or masks reaches
# every device; systemctl faked, what it is asked written down
mkdir -p /tmp/fakesc && printf '#!/bin/sh\necho "$*" >> /tmp/fakesc/log\n' >/tmp/fakesc/systemctl &&
  chmod +x /tmp/fakesc/systemctl
(
  PATH=/tmp/fakesc:$PATH
  OTR_GENERATOR_DIR=/tmp/fakesc/gen
  . $OTR/lib/units.sh
  units_set
)
r=$?
ok "units: OpenThinRDP's services and the kiosk's screen on, no login on tty1, no sleep, no e2scrub, Debian's updates never masked" '[ $r = 0 ] && L=/tmp/fakesc/log &&
  for u in session.service firmware.timer broadcom.service site-stick.service; do grep -q "^enable .*openthinrdp-$u" $L || exit 1; done &&
  grep -qx "disable getty@tty1.service" $L &&
  grep -q "^mask sleep.target .*e2scrub_all.timer" $L && grep -qx "unmask apt-daily.timer apt-daily-upgrade.timer" $L'
ok "units: the SSH generator of systemd masked (no vsock lines counted as errors of the kernel)" '[ "$(readlink /tmp/fakesc/gen/systemd-ssh-generator)" = /dev/null ]'
ok "units: the image and an update set the same list" 'grep -qx " *units_set" /src/image/chroot.sh && grep -q "^units_set " /src/management/publish/install.sh'
rm -rf /tmp/fakesc
# otr_session_restart with systemctl, pkill and pgrep stand-ins: the order of what it does
sr() {
  (
    systemctl() { echo "systemctl $*" >>/tmp/sr.log; }
    pkill() { echo "pkill $*" >>/tmp/sr.log; }
    pgrep() { return 1; }
    : >/tmp/sr.log
    otr_session_restart
  )
  cat /tmp/sr.log
}
rm -f /tmp/sr.log
# kiosk-after-session.sh as it is, with pgrep, pkill and systemctl stand-ins (the sign-in screen and X: names in
# /tmp/af/up; the wait for the session: further down)
AF=/tmp/af
mkdir -p $AF/bin
printf '#!/bin/bash\ncase "$*" in *xfreerdp3*) grep -qx rdp /tmp/af/up ;; *OtrLogin*) grep -qx login /tmp/af/up ;; *Xorg*) grep -qx x /tmp/af/up ;; *) exit 1 ;; esac\n' >$AF/bin/pgrep
printf '#!/bin/bash\nexit 0\n' >$AF/bin/pkill
printf '#!/bin/bash\necho "$*" >> /tmp/af/sc\n' >$AF/bin/systemctl
chmod +x $AF/bin/*
after() {
  rm -f $AF/sc $OTR_KRUN/openthinrdp-poweroff-pending
  printf '%s\n' "$@" >$AF/up
  [ -z "${OFF-}" ] || : >$OTR_KRUN/openthinrdp-poweroff-pending
  PATH=$AF/bin:$PATH timeout 20 $OTR/kiosk-after-session.sh >/dev/null 2>&1
}
ok "after an update with a session open: a Shut down from the kiosk of before is respected" 'OFF=1 after x login && [ ! -e $AF/sc ]'
ok "after an update with a session open: X gone with the session is restarted" 'after && grep -qx "start openthinrdp-session.service" $AF/sc'
rm -rf $AF $OTR_KRUN/openthinrdp-poweroff-pending
rm -f /tmp/obl.log
cp /tmp/conf.kb $OTR_CONF
# kbd_set of the kiosk with an X that has the layout set (or keeps us), and the status it gives.
# KBSET only when setxkbmap took it: a layout that failed is tried again at the next sign-in screen
XL=us
setxkbmap() {
  [ "$1" = -query ] && {
    printf 'rules:      evdev\nmodel:      pc105\nlayout:     %s\n' "$XL"; return
  }
  [ -n "${SXFAIL-}" ] && return 1
  XL=$1
}
cp $OTR_CONF /tmp/conf.kx
unset -f setxkbmap
cp /tmp/conf.kx $OTR_CONF
# the language and the keyboard of the first start (region_question), run with a screen that keeps what it is given
# and answers as told; save-config.sh run as the kiosk's sudo runs it
cp $OTR_CONF /tmp/conf.rq
cp $OTR_SITE /tmp/site.rq
cp /tmp/conf.rq $OTR_CONF
cp /tmp/site.rq $OTR_SITE

ok "the secrets unit never pulls tpm2.target (on Debian it waits 90 s for a TPM a device may not have)" '! grep -q "^Wants=.*tpm2.target" /src/rootfs/etc/systemd/system/openthinrdp-secrets.service && grep -q "acpi/tables/TPM2" $OTR/otr/vault.py'
ok "session: ordered only after logind, the boot picture and the secrets, not after the network (systemd-user-sessions); the boot settings run below it" 'grep -qx "After=systemd-logind.service plymouth-start.service openthinrdp-secrets.service" /src/rootfs/etc/systemd/system/openthinrdp-session.service &&
  ! grep -q "^After=.*systemd-user-sessions" /src/rootfs/etc/systemd/system/openthinrdp-session.service && ! grep -q pam_nologin /src/rootfs/etc/pam.d/openthinrdp-session &&
  grep -qx "Nice=10" /src/rootfs/etc/systemd/system/openthinrdp-boot.service'
# the parts of the image that are for one kind of PC, run as they are with pretend commands: what each of the two asks for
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
ok "image: the firmware of recent PCs and Broadcom's wl for the kernel of the image on a PC, none of them on a Raspberry Pi" \
  'image_parts amd64 | grep -q "^apt .*firmware-iwlwifi" && image_parts amd64 | grep -qx "run -I $OTR/run broadcom.build 6.12.1-test" && ! image_parts arm64 | grep -q "iwlwifi\|broadcom"'
# setsid really leaves no console: a program that opens /dev/tty fails at once instead of waiting
printf 'import os, pty, sys\nsys.exit(os.waitstatus_to_exitcode(pty.spawn(["sh", "-c", "exec 3</dev/tty"])))\n' >/tmp/pty-open.py
ok "setsid: no controlling terminal for the child (setsid is there; with a terminal the same open works)" 'command -v setsid >/dev/null && ! setsid -w sh -c "exec 3</dev/tty" 2>/dev/null && python3 /tmp/pty-open.py >/dev/null 2>&1; r=$?; rm -f /tmp/pty-open.py; [ $r = 0 ]'

# --- the kiosk block of the audit (settings PIN window, Wake-on-LAN, the wait after a session, the redaction, texts)
# the wait after a session never restarts X while FreeRDP runs (a fake one: a file says it is alive); when it ends the
# restart is called
t_after_wait() { (
  d=$(mktemp -d)
  touch $d/alive
  printf '#!/bin/sh\ncase "$*" in *xfreerdp3*) [ -e %s/alive ] ;; *) exit 1 ;; esac\n' $d >$d/pgrep
  printf '#!/bin/sh\nexec /bin/sleep 0.1\n' >$d/sleep
  printf '#!/bin/sh\nexit 0\n' >$d/pkill
  printf '#!/bin/sh\necho "$*" >> %s/restart\n' $d >$d/systemctl
  chmod +x $d/*
  : >$OTR_EVENTS
  PATH=$d:$PATH $OTR/kiosk-after-session.sh &
  p=$!
  /bin/sleep 2
  a=0
  [ ! -e $d/restart ] && kill -0 $p 2>/dev/null && a=1
  rm -f $d/alive
  wait $p
  r=$?
  b=0
  [ -e $d/restart ] && b=1
  rm -rf $d
  [ $a = 1 ] && [ $r = 0 ] && [ $b = 1 ]
); }
ok "after an update with a session open: the wait never restarts X while the session runs, and restarts it when it ends" 't_after_wait'
