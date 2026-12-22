# Tests of the kiosk: brokers, keyboard, the screen of the kiosk, secrets in the TPM, USB devices held until the
# desktop. Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
# --- the broker that answered is kept, the desktop told from the welcome screen, the failed attempt in words
(
  kload
  usb_reclaim(){ :; }; usb_reset_id(){ :; }; usb_opt(){ :; }; touch_ids(){ :; }; audio_defaults(){ echo "speaker none, microphone none"; }
  sleep(){ :; }; xrandr(){ :; }; sudo(){ :; }; ev(){ echo "$*" >> /tmp/bp.ev; }; frdp
  HASUDP=0 HASCAM=0 NTLMPKG=n KRBPKG=k MTUDP=() FRCAPS=1 CAMID=""
  cp $OTR_CONF /tmp/conf.save; : > /tmp/bp.ev
  printf 'RDP_AUTH=negotiate\n' > $OTR_CONF
  echo "rdbroker.example.test broker2.example.test" > $OTR_KRUN/kiosk.brpin
  for i in 1 2 3 4 5 6 7 8; do connect u p rdbroker.example.test; grep -h "^/v:" /tmp/frdp.args; done | sort -u > /tmp/bp.pinned
  cp $OTR_KRUN/kiosk.srv /tmp/bp.srv
  echo "other.example.test broker2.example.test" > $OTR_KRUN/kiosk.brpin
  for i in $(seq 1 20); do connect u p rdbroker.example.test; grep -h "^/v:" /tmp/frdp.args; done | sort -u > /tmp/bp.free
  rm -f $OTR_KRUN/kiosk.brpin
  # the failed attempt: what the manager reads up to the parenthesis, then the words, without the Kerberos notice
  att=1 U=frank B=rdbroker.example.test d=22 ec=131 LAST_ERR=vm
  echo "rdbroker.example.test broker1.example.test" > $OTR_KRUN/kiosk.srv
  printf '%s\n' '[07:59:00:001] [1:2] [ERROR][com.winpr.sspi.Kerberos] - [kerberos_QueryContextAttributesCommon]: TODO: QueryContextAttributes implement ulAttribute=0x00000456' \
    '[07:59:16:001] [1:2] [ERROR][com.freerdp.core] - [transport_connect]: ERRCONNECT_CONNECT_TRANSPORT_FAILED [0x0002000D]' > $OTR_KRUN/kiosk.log
  attempt_failed > /tmp/bp.vm
  LAST_ERR=broker; attempt_failed > /tmp/bp.broker
  # the desktop: the text input channel in the log, the VM learned, known only on that VM and never through a gateway
  SHELLSEEN=/tmp/bp.seen; rm -f $SHELLSEEN $OTR_KRUN/kiosk.shell
  echo '[x] [DEBUG][com.freerdp.channels.drdynvc.client] - [drdynvc_process_create_request]: process_create_request: ChannelId=9 ChannelName=Microsoft::Windows::RDS::Input' > $OTR_KRUN/kiosk.log
  echo 192.0.2.20:3389 > $OTR_KRUN/kiosk.vm
  { shell_check && echo yes || echo no; shell_known && echo yes || echo no; } > /tmp/bp.welcome
  echo '[x] [DEBUG][com.freerdp.channels.drdynvc.client] - [drdynvc_process_create_request]: no listener for '"'"'TextInput_ServerToClientDVC'"'"'' >> $OTR_KRUN/kiosk.log
  { shell_check && echo yes || echo no; shell_learn; shell_learn; shell_known && echo yes || echo no; } > /tmp/bp.desktop
  echo 192.0.2.21:3389 > $OTR_KRUN/kiosk.vm; { shell_known && echo yes || echo no; } >> /tmp/bp.desktop
  echo 192.0.2.20:3389 > $OTR_KRUN/kiosk.vm; printf 'RDP_GATEWAY=rdg.example.test\n' > $OTR_CONF; { shell_known && echo yes || echo no; } >> /tmp/bp.desktop
  rm -f $OTR_KRUN/kiosk.shell $OTR_KRUN/kiosk.srv $OTR_KRUN/kiosk.log $OTR_KRUN/kiosk.vm
  cp /tmp/conf.save $OTR_CONF
)
ok "the broker that answered before is taken again: the alias does not pick the other one" '[ "$(cat /tmp/bp.pinned)" = "/v:broker2.example.test" ] &&
  grep -qx "rdbroker.example.test broker2.example.test" /tmp/bp.srv && grep -q "the broker that answered before" /tmp/bp.ev'
ok "a pin for another alias is ignored: both brokers still get picked" '[ "$(wc -l < /tmp/bp.free)" = 2 ]'
ok "FreeRDP logs the dynamic channels it is asked to open (the text input channel tells the desktop)" 'grep -qx "com.freerdp.channels.drdynvc.client:DEBUG" /tmp/frdp.wlog'
ok "failed attempt: the manager still reads user, broker, code and where; vm says the broker answered, never the Kerberos notice" 'grep -qE "^attempt 1 for frank on rdbroker.example.test failed after 22s \(code 131, vm\): the broker broker1.example.test answered, the virtual machine was not ready - ERRCONNECT_CONNECT_TRANSPORT_FAILED" /tmp/bp.vm &&
  grep -qE "^attempt 1 for frank on rdbroker.example.test failed after 22s \(code 131, broker\): ERRCONNECT_" /tmp/bp.broker && ! grep -q QueryContextAttributes /tmp/bp.vm /tmp/bp.broker'
ok "desktop: not ready on the welcome screen, ready with the text input channel; the VM learned once, unknown elsewhere and through a gateway" '[ "$(tr "\n" " " < /tmp/bp.welcome)" = "no no " ] &&
  [ "$(tr "\n" " " < /tmp/bp.desktop)" = "yes yes no no " ] && [ "$(cat /tmp/bp.seen)" = 192.0.2.20:3389 ]'
# --- the keyboard: it follows the language unless set, can be chosen on the device and applies at once
cp $OTR_CONF /tmp/conf.save
kbt(){ printf '%s\n' "$@" > $OTR_CONF; otr_keyboard; }
ok "keyboard: not set it follows the language (it, de, fr, es; others us), set it wins" '[ "$(kbt LANGUAGE=fr)" = fr ] && [ "$(kbt LANGUAGE=it)" = it ] && [ "$(kbt LANGUAGE=nl)" = us ] &&
  [ "$(kbt LANGUAGE=zh)" = us ] && [ "$(kbt LANGUAGE=en)" = us ] && [ "$(kbt LANGUAGE=fr KEYBOARD=ch)" = ch ]'
cp /tmp/conf.save $OTR_CONF
ok "keyboard and language: none fixed by the site file of the downloadable ISO (the language asked at the first start), no layout by the defaults" 'grep -qx "KEYBOARD=" $OTR/defaults.conf &&
  ! grep -q "^KEYBOARD=" /src/image/site.example/site.conf && ! grep -q "^LANGUAGE=" /src/image/site.example/site.conf && grep -qx "LANGUAGE=en" $OTR/defaults.conf'
# the versions an update comes from: FROM_MIN and later; an older device goes through an intermediate release, whose
# update still has the older migrations. Every migration left says its version, none older than FROM_MIN
IS=/src/management/publish/install.sh; FM=$(mktemp -d)
{ echo 'log(){ echo "$*"; }'; echo "OTR=$FM"; sed -n '/^FROM_MIN=/,/^fi$/p' $IS; } > $FM/floor.sh
fl(){ if [ -n "$1" ]; then echo "$1" > $FM/VERSION; else rm -f $FM/VERSION; fi; bash $FM/floor.sh; }
ok "update: from the minimum version or later only; an older device is told to install the intermediate release first, nothing touched" '[ -z "$(fl 0.4.3)" ] && [ -z "$(fl 0.4.4)" ] &&
  [ -z "$(fl 0.10.0)" ] && fl 0.4.2 | grep -q "has OpenThinRDP 0.4.2, this update needs 0.4.3 or later: install 0.4.4 first (UPDATE_TO=0.4.4)" && ! fl 0.3.15 >/dev/null && ! fl "" >/dev/null &&
  [ "$(grep -n "^FROM_MIN=" $IS | cut -d: -f1)" -lt "$(grep -n "^apt_update\|^  *apt_update\|^must cp -a " $IS | head -1 | cut -d: -f1)" ]'
ok "update: every migration says the version that made it needed, none older than FROM_MIN" '( m=$(sed -n "/^# Migrations:/,/^# the version last/p" $IS | grep "^rm "); [ -n "$m" ] &&
  ! echo "$m" | grep -v "   # [0-9]*\.[0-9]*\.[0-9]*:" && for v in $(echo "$m" | sed "s/.*   # \([0-9.]*\):.*/\1/"); do dpkg --compare-versions "$v" ge "$(sed -n "s/^FROM_MIN=//p" $IS)" ||
  exit 1; done )'
rm -rf $FM
ok "keyboard: the settings take it empty (it follows the language) or a layout, never a malformed one" 'check x "KEYBOARD=" && check x "KEYBOARD=fr" && ! check x "KEYBOARD=fr;x" &&
  grep -qx "KEYBOARD            kbd? BAD_KEYBOARD" $OTR/settings.schema'
# the keyboard block of apply.sh, run here (apply.sh is a no-op in the tests): /etc/default/keyboard is what the console
# and every keyboard X adds later take (64-xorg-xkb.rules of xserver-xorg-core imports it into the device)
KBD0=$(cat /etc/default/keyboard 2>/dev/null); cp $OTR_CONF /tmp/conf.kb
kba(){ printf '%s\n' "$@" > $OTR_CONF; ( set +u; setupcon(){ :; }; eval "$(xsed -n '/^ap_keyboard(){/,/^}/p' /src/rootfs/opt/openthinrdp/apply.sh)"; ap_keyboard ); sed -n 's/^XKBLAYOUT="\(.*\)"$/\1/p' /etc/default/keyboard; }
ok "keyboard: apply.sh writes the layout in use for the console and new keyboards (the language's, or the one set)" '[ "$(kba LANGUAGE=fr)" = fr ] && [ "$(kba LANGUAGE=fr KEYBOARD=ch)" = ch ] &&
  [ "$(kba LANGUAGE=nl)" = us ] && [ "$(kba LANGUAGE=de)" = de ]'
if [ -n "$KBD0" ]; then printf '%s\n' "$KBD0" > /etc/default/keyboard; else rm -f /etc/default/keyboard; fi; cp /tmp/conf.kb $OTR_CONF
# the screen of the kiosk: a service, not an automatic login on tty1 (Debian's ~/.xinitrc, openbox-session and
# /etc/xdg/openbox/autostart run with dash, common.sh is bash: sourced by dash it stops and X falls back to us). systemd -> kiosk.sh -> Xorg: no startx, no xinit, no shell of Debian in between, nothing of the
# home folder (no ~/.bash_profile, no ~/.config/openbox/rc.xml) runs at the start; Openbox beside the kiosk
SVC=/src/rootfs/etc/systemd/system/openthinrdp-session.service
ok "screen of the kiosk: a service on tty1 (a PAM session of its own) running kiosk.sh, which starts X; no session.sh" 'grep -qx "User=kiosk" $SVC && grep -qx "PAMName=openthinrdp-session" $SVC &&
  [ -f /src/rootfs/etc/pam.d/openthinrdp-session ] && grep -qx "TTYPath=/dev/tty1" $SVC && grep -qx "Conflicts=getty@tty1.service plymouth-quit.service" $SVC && grep -qx "Restart=always" $SVC &&
  grep -qx "StartLimitIntervalSec=0" $SVC && grep -qx "TimeoutStopSec=10" $SVC && grep -qx "ExecStart=/opt/openthinrdp/kiosk.sh" $SVC && ! grep -qE "^ExecStart(Pre|Post)=" $SVC &&
  ! grep -qE "^[^#]*(startx|xinit|session\.sh)" $SVC && grep -q "<openbox_config" $OTR/openbox-rc.xml && head -1 $OTR/kiosk.sh | grep -qx "#!/bin/bash" &&
  [ -x /src/rootfs/opt/openthinrdp/kiosk.sh ] && [ ! -e /src/rootfs/opt/openthinrdp/session.sh ] && ! grep -rq "session\.sh" /src/rootfs/etc/systemd /src/rootfs/etc/sudoers.d'
# the X server as kiosk.sh starts it, with a stand-in Xorg: what it is given, the signals it gets as xinit gives them
# (SIGUSR1, SIGTTIN and SIGTTOU ignored, SIGPIPE not), its SIGUSR1 to its parent when it takes connections; one that
# never sends it (a wait of 15 s, then xset), one that ends at once (the kiosk ends with it, systemd starts both again)
XS=$(mktemp -d); mkdir -p $XS/bin; printf '#!/bin/sh\necho "$*" > %s/xset.calls\nexit 0\n' $XS > $XS/bin/xset
printf '#!/bin/bash\necho $$ > %s/pid; printf "%%s\\n" "$@" > %s/args; grep "^SigIgn:" /proc/self/status > %s/sigign\n[ "$XUP" = 1 ] && kill -USR1 $PPID\n[ "$XUP" = die ] && exit 3\nexec sleep 30\n' $XS $XS $XS > $XS/Xorg; chmod +x $XS/Xorg $XS/bin/xset
xst(){ rm -f $XS/args $XS/sigign $XS/xset.calls $XS/res $XS/err; ( kload; XORG=$XS/Xorg; HOME=$XS; XAUTHORITY=$XS/Xauthority; PATH=$XS/bin:$PATH; t=$EPOCHSECONDS
  x_key; x_start 2>$XS/err; x_wait; r=$?; echo "rc=$r s=$(( EPOCHSECONDS - t )) fd=$([ -e /proc/$BASHPID/fd/$XFD ] && echo open || echo closed)" > $XS/res
  kill "$(cat $XS/pid)" 2>/dev/null; command sleep 1; echo "still running" >> $XS/res ); echo "exit=$?" >> $XS/res; }
XUP=1 xst; cp $XS/res $XS/res.up; cp $XS/args $XS/args.up; cp $XS/sigign $XS/sigign.up; [ -e $XS/xset.calls ] && cp $XS/xset.calls $XS/xset.up
ok "X start: the key of X written for any name of the device (FamilyWild, MIT-MAGIC-COOKIE-1 of 16 random bytes), private, ~/.Xauthority on it" 'xauth -f $XS/Xauthority nlist | grep -qxE "ffff 0000 +0001 30 0012 4d49542d4d414749432d434f4f4b49452d31 0010 [0-9a-f]{32}" &&
  [ "$(xauth -f $XS/Xauthority nlist | wc -l)" = 1 ] && [ "$(stat -c %a $XS/Xauthority)" = 600 ] && [ "$XS/.Xauthority" -ef "$XS/Xauthority" ]'
ok "X start: Xorg on vt1 with the key, no TCP, no reset; SIGUSR1, SIGTTIN and SIGTTOU ignored, SIGPIPE not (as xinit starts it)" '[ "$(tr "\n" " " < $XS/args.up)" = ":0 vt1 -keeptty -background none -nolisten tcp -noreset -auth $XS/Xauthority " ] &&
  m=$((16#$(sed "s/^SigIgn:[[:space:]]*//" $XS/sigign.up))) && (( m & (1 << 9) )) && (( m & (1 << 20) )) && (( m & (1 << 21) )) && ! (( m & (1 << 12) ))'
ok "X start: the signal of Xorg ends the wait at once, the end of the pipe is closed after it, no xset asked; Xorg ending ends the kiosk" 'grep -qE "^rc=0 s=[0-2] fd=closed$" $XS/res.up &&
  [ ! -e $XS/xset.up ] && ! grep -q "still running" $XS/res.up && grep -qx "exit=143" $XS/res.up'
XUP=die xst; cp $XS/res $XS/res.die; cp $XS/err $XS/err.die
ok "X start: an Xorg that ends at once ends the kiosk (systemd starts it again), said on stderr" '[ "$(cat $XS/res.die)" = exit=143 ] && grep -q "the X server ended (code 3): the kiosk ends with it" $XS/err.die'
XUP=0 xst; cp $XS/res $XS/res.none
ok "X start: an Xorg that never signals: the wait of x_wait, then xset tells when X takes connections" 'w=$(sed -n "s/.*read -r -t \([0-9]*\) -u \"\$XFD\".*/\1/p" $KSH | head -1); [ -n "$w" ] && grep -qE "^rc=0 s=($w|$((w + 1))|$((w + 2))|$((w + 3))) fd=closed$" $XS/res.none && [ -e $XS/xset.calls ]'
# x_fail: said on stderr each time, in the events once per reason (and boot), then 10 s and the kiosk ends
xf(){ ( kload; XFAIL=$XS/xfail; sleep(){ echo "sleep $*" >> $XS/xf.sleep; }; ev(){ echo "$*" >> $XS/xf.ev; }; x_fail "$1" ) 2>>$XS/xf.err; echo $?; }
ok "X start: a failure in the events once per reason, every time on stderr, 10 s before the kiosk ends" '[ "$(xf "no X server after 2 minutes")$(xf "no X server after 2 minutes")$(xf "the key of X could not be written: /x")" = 111 ] &&
  [ "$(wc -l < $XS/xf.ev)" = 2 ] && [ "$(grep -c "no X server after 2 minutes" $XS/xf.err)" = 2 ] && [ "$(sort -u $XS/xf.sleep)" = "sleep 10" ] &&
  grep -q "kiosk tries again every 10 s (said once)" $XS/xf.ev'
rm -rf $XS
# the key of X is for any name: X does not wait for the rename of a new device
ok "X start: no wait for the name of the device, nothing marks it" '! grep -q "name-ready" $OTR/boot.sh $KSH $SVC'
ok "screen of the kiosk: nothing of the old start left in the image (no automatic login, no files in the home folder, no sh)" '[ ! -e /src/rootfs/etc/skel/.xinitrc ] &&
  [ ! -e /src/rootfs/etc/skel/.bash_profile ] && [ ! -e /src/rootfs/etc/skel/.config/openbox/rc.xml ] && [ ! -e /src/rootfs/etc/xdg/openbox/autostart ] &&
  [ ! -e /src/rootfs/etc/systemd/system/getty@tty1.service.d/autologin.conf ] && grep -q "openthinrdp-session.service" $OTR/lib/units.sh'
ok "screen of the kiosk: the screens run Python without the kiosk's own site folder" '( unset PYTHONNOUSERSITE; kload; [ "$(env | grep "^PYTHONNOUSERSITE=")" = PYTHONNOUSERSITE=1 ] && [ "$DISPLAY" = :0 ] )'
ok "screen of the kiosk: an update enables it, the switch through otr_session_restart" 'grep -q "^\. \$OTR/lib/units.sh; units_set " /src/management/publish/install.sh &&
  grep -q "log \"restarting the X session with the new kiosk\"; sleep 1; otr_session_restart; fi" /src/management/publish/install.sh &&
  ! grep -q "pkill -x Xorg" /src/management/publish/install.sh $OTR/kiosk-after-session.sh && grep -qx "    otr_session_restart" $OTR/kiosk-after-session.sh'
# the units: one list for the image and for an update (lib/units.sh), so what a new version enables or masks reaches
# every device; systemctl faked, what it is asked written down
mkdir -p /tmp/fakesc && printf '#!/bin/sh\necho "$*" >> /tmp/fakesc/log\n' > /tmp/fakesc/systemctl && chmod +x /tmp/fakesc/systemctl
( PATH=/tmp/fakesc:$PATH; OTR_GENERATOR_DIR=/tmp/fakesc/gen; . $OTR/lib/units.sh; units_set ); r=$?
ok "units: OpenThinRDP's services and the kiosk's screen on, no login on tty1, no sleep, no e2scrub, Debian's updates never masked" '[ $r = 0 ] && L=/tmp/fakesc/log &&
  grep -q "^enable .*openthinrdp-session.service" $L && grep -q "^enable .*openthinrdp-firmware.timer" $L && grep -qx "disable getty@tty1.service" $L &&
  grep -q "^mask sleep.target .*e2scrub_all.timer" $L && grep -qx "unmask apt-daily.timer apt-daily-upgrade.timer" $L'
ok "units: the SSH generator of systemd masked (no vsock lines counted as errors of the kernel)" '[ "$(readlink /tmp/fakesc/gen/systemd-ssh-generator)" = /dev/null ]'
ok "units: the image and an update set the same list" 'grep -qxF ". \$OTR/lib/units.sh; units_set" /src/image/lb/hook.chroot && grep -q "^\. \$OTR/lib/units.sh; units_set " /src/management/publish/install.sh'
rm -rf /tmp/fakesc
# otr_session_restart with systemctl, pkill and pgrep stand-ins: the order of what it does
sr(){ ( systemctl(){ echo "systemctl $*" >> /tmp/sr.log; }; pkill(){ echo "pkill $*" >> /tmp/sr.log; }; pgrep(){ return 1; }; : > /tmp/sr.log; otr_session_restart ); cat /tmp/sr.log; }
ok "screen of the kiosk: the switch after an update ends X, then starts the service should it be stopped" '[ "$(sr | tr "\n" "|")" = "pkill -x Xorg|systemctl start openthinrdp-session.service|" ]'
rm -f /tmp/sr.log
ok "after an update with a session open: a Shut down from the kiosk of before is respected, X gone is restarted" 'grep -qxF "  [ -f \$OTR_KRUN/openthinrdp-poweroff-pending ] && exit 0" $OTR/kiosk-after-session.sh &&
  grep -qF "|| ! pgrep -x Xorg >/dev/null; then" $OTR/kiosk-after-session.sh'
# openbox_loop with openbox, xset, sleep and ev stand-ins: an Openbox that ends at once is started again and said once;
# one that ends with X (xset q fails) ends the loop with nothing said
obl(){ ( kload; n=0; openbox(){ n=$((n+1)); [ $n -ge 9 ] && exit 0; [ $n -ge 3 ] && XGONE=1; return 0; }; xset(){ [ -z "${XGONE-}" ]; }; sleep(){ :; }
  ev(){ echo "ev $*" >> /tmp/obl.log; }; : > /tmp/obl.log; XGONE=${1-}; openbox_loop; echo "starts $n" >> /tmp/obl.log ); cat /tmp/obl.log; }
ok "Openbox: one that ends at once is started again and said once; when X is gone the loop ends without a word" '[ "$(obl | grep -c "^ev Openbox ended within a minute")" = 1 ] && obl | grep -qx "starts 3" && [ "$(obl gone)" = "starts 1" ]'
rm -f /tmp/obl.log
# the keyboard of the settings at once when X is up (x_desktop, before anything waits for it): setxkbmap stubbed
kbx(){ printf '%s\n' "$@" > $OTR_CONF; rm -f /tmp/kbx.out; ( kload; setxkbmap(){ [ "$1" = -query ] && return 0; echo "$1" > /tmp/kbx.out; }; openbox_loop(){ :; }; x_desktop; wait ) >/dev/null 2>&1; cat /tmp/kbx.out 2>/dev/null; }
ok "keyboard: X gets the layout in use as soon as it is up, never an empty one" '[ "$(kbx LANGUAGE=fr)" = fr ] && [ "$(kbx LANGUAGE=it KEYBOARD=ch)" = ch ] && [ "$(kbx LANGUAGE=nl)" = us ] &&
  sed -n "/^main(){/,/^}/p" $KSH | grep -A4 "^  x_wait$" | grep -qx "  x_desktop"'
cp /tmp/conf.kb $OTR_CONF
ok "keyboard: the sign-in screen sets it again when it changes, or when setting it failed before" 'sed -n "/^sign_in_loop(){/,/^}/p" $KSH | grep -qxF "    [ \"\$(otr_keyboard)\" = \"\$KBSET\" ] || kbd_set" &&
  [ "$(grep -c "^ *kbd_set$" $KSH)" = 3 ] && [ "$(grep -c "setxkbmap \"\$KBNOW\"" $KSH)" = 1 ] && sed -n "/^kbd_set(){/,/; }$/p" $KSH | grep -qF "setxkbmap \"\$KBNOW\" 2>/dev/null && KBSET=\$KBNOW"'
# kbd_set of the kiosk with an X that has the layout set (or keeps us), and the status it gives.
# KBSET only when setxkbmap took it: a layout that failed is tried again at the next sign-in screen
XL=us; setxkbmap(){ [ "$1" = -query ] && { printf 'rules:      evdev\nmodel:      pc105\nlayout:     %s\n' "$XL"; return; }; [ -n "${SXFAIL-}" ] && return 1; XL=$1; }
KXL=$(grep -A1 '^ *echo "KEYBOARD=\$(otr_keyboard)"$' $OTR/lib/report-status.sh)
cp $OTR_CONF /tmp/conf.kx
ok "keyboard: the kiosk writes the layout X really has after setting it, the status sends the one set and that one" '( kload; printf "LANGUAGE=it\n" > $OTR_CONF && KBSET="" && kbd_set &&
  [ "$KBSET" = it ] && [ "$(cat $OTR_KRUN/kiosk.kbd)" = it ] && chown kiosk $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = "$(printf "KEYBOARD=it\nKEYBOARD_X=it")" ] && XL=us &&
  printf "KEYBOARD=ch\n" > $OTR_CONF && KBSET=it && SXFAIL=1 kbd_set && [ -z "${SXFAIL-}" ] && [ "$KBSET" = it ] && [ "$KBNOW" = ch ] &&
  [ "$(eval "$KXL")" = "$(printf "KEYBOARD=ch\nKEYBOARD_X=us")" ] )'
ok "keyboard: the status takes from the file of the kiosk a layout name only, else no line" 'printf "it;touch /tmp/otr-pwnk\n" > $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = KEYBOARD=ch ] &&
  [ ! -e /tmp/otr-pwnk ] && : > $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = KEYBOARD=ch ] && rm -f $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = KEYBOARD=ch ]'
unset -f setxkbmap; cp /tmp/conf.kx $OTR_CONF
ok "keyboard: in the settings of both kinds of setup, read back, saved through kbd_saved" '[ "$(grep -c "spec_fld KEYBOARD choice \"\$L_F_KEYBOARD\" \"\$kb\" \"\$(spec_chs KBV KBL)\" \"\$L_H_KEYBOARD\"" $KSH)" = 2 ] &&
  grep -qF "KEYBOARD) kb=\$v ;;" $KSH && sed -n "/^settings_page(){/,/^}/p" $KSH | grep -qF "\"KEYBOARD=\$(kbd_saved \"\$kb\" \"\$kb0\" \"\$ln\")\")" &&
  for l in $OTR/lang/*.txt; do grep -q "^F_KEYBOARD = " $l && grep -q "^H_KEYBOARD = " $l || echo "missing $l"; done | grep -q missing; [ $? = 1 ]'
# what the settings save: kbd_saved <shown> <shown at the opening> <language saved>, with the file as it was
ks(){ local c=$1; shift; printf '%s\n' $c > $OTR_CONF; printf '[%s]' "$( ( kload; kbd_saved "$@" ) )"; }
ok "keyboard: the settings save what the field shows; only the language changed never changes the layout" '[ "$(ks LANGUAGE=it it it it)" = "[]" ] &&
  [ "$(ks "LANGUAGE=it KEYBOARD=it" it it it)" = "[it]" ] && [ "$(ks LANGUAGE=it it it en)" = "[it]" ] && [ "$(ks LANGUAGE=en us us it)" = "[us]" ] && [ "$(ks LANGUAGE=en de us en)" = "[de]" ] &&
  [ "$(ks "LANGUAGE=it KEYBOARD=de" it de it)" = "[]" ] && [ "$(ks LANGUAGE=en fr us fr)" = "[]" ]'
cp /tmp/conf.kx $OTR_CONF
# the language and the keyboard of the first start (region_question), run with a screen that keeps what it is given
# and answers as told; save-config.sh run as the kiosk's sudo runs it
cp $OTR_CONF /tmp/conf.rq; cp $OTR_SITE /tmp/site.rq
rq(){ : > $OTR_CONF; printf '%s\n' TITLE=x "${@:2}" > $OTR_SITE; rm -f /tmp/rq.in /tmp/rq.kb /tmp/rq.ev /tmp/rq.next
  ( kload; GREETER=${RQG:-1}; RQ_OUT=$1
    ui(){ echo "$*" > /tmp/rq.args; cat > /tmp/rq.in; [ -z "$RQ_OUT" ] || echo "$RQ_OUT"; }; sudo(){ [ "$1" = -n ] && shift; "$@"; }
    ev(){ echo "$*" >> /tmp/rq.ev; }; setxkbmap(){ [ "$1" = -query ] && return 0; echo "$1" > /tmp/rq.kb; }
    otr_lang; region_question; echo "$L_NEXT" > /tmp/rq.next ) >/dev/null 2>&1; }
ok "first start: the screen gets every language in its own words with its usual keyboard, and the keyboards" 'rq "fr fr" && [ "$(grep -c "^L	" /tmp/rq.in)" = "$(otr_langs | wc -l)" ] &&
  grep -qF "$(printf "L\tit\tItaliano\tit\tLingua e tastiera\t")" /tmp/rq.in && grep -q "	Avanti$" /tmp/rq.in && grep -q "^L	zh	.*	us	语言和键盘	.*	下一步$" /tmp/rq.in &&
  grep -qxF "$(printf "K\tch\tSchweiz / Suisse")" /tmp/rq.in && [ "$(grep -c "^K	" /tmp/rq.in)" = "$(otr_kbds | wc -l)" ] && grep -q "^region --kbd=us$" /tmp/rq.args'
ok "first start: the language chosen is saved and in use at once, its usual keyboard not stored (it keeps following the language)" 'rq "fr fr" && grep -qx "LANGUAGE=fr" $OTR_CONF &&
  ! grep -q "^KEYBOARD=" $OTR_CONF && [ "$(cat /tmp/rq.kb)" = fr ] && [ "$(cat /tmp/rq.next)" = Suivant ] && grep -qx "language and keyboard chosen at the first start: fr fr" /tmp/rq.ev'
ok "first start: another keyboard is stored and set" 'rq "it ch" && grep -qx "LANGUAGE=it" $OTR_CONF && grep -qx "KEYBOARD=ch" $OTR_CONF && [ "$(cat /tmp/rq.kb)" = ch ] && [ "$(cat /tmp/rq.next)" = Avanti ]'
ok "first start: no answer (the screen failed) or an unknown language saves nothing, the keyboard of the settings back" 'rq "" && [ ! -s $OTR_CONF ] && [ "$(cat /tmp/rq.kb)" = us ] &&
  [ ! -f /tmp/rq.ev ] && rq "xx us" && [ ! -s $OTR_CONF ] && rq "fr fr;x" && [ ! -s $OTR_CONF ]'
ok "first start: not asked when the site set the language or a broker, or when a kind of setup is chosen, nor without the screens of ui.py" 'rq "fr fr" LANGUAGE=de && [ ! -f /tmp/rq.in ] &&
  rq "fr fr" BROKER=pc1 && [ ! -f /tmp/rq.in ] && rq "fr fr" SETUP=workgroup && [ ! -f /tmp/rq.in ] && RQG=0 rq "fr fr" && [ ! -f /tmp/rq.in ] && [ ! -s $OTR_CONF ]'
ok "first start: the language asked first (no update question before it), then the hardware test (background), the network, the other questions" 'M=$(sed -n "/^main(){/,/^}/p" $KSH); b=$(echo "$M" | grep -nx "  region_question" | cut -d: -f1); c=$(echo "$M" | grep -nx "  first_hardware_test" | cut -d: -f1); n=$(echo "$M" | grep -nx "  first_network" | cut -d: -f1); f=$(echo "$M" | grep -nx "  first_start" | cut -d: -f1); [ -n "$b" ] &&
  ! echo "$M" | grep -v "^ *#" | grep -q update && [ "$c" = $((b + 1)) ] && [ "$n" = $((c + 1)) ] && [ "$f" = $((n + 1)) ]'
ok "first start: every language has the texts of the screen; ui.py has it, the field names reused" 'for l in $OTR/lang/*.txt; do for k in REGION_T REGION REGION_TRY NEXT; do grep -q "^$k = ..*$" $l ||
  echo "missing $k in $l"; done; done | grep -q missing; [ $? = 1 ] && grep -q "^if MODE == .region.:" $OTR/ui.py && grep -q "subprocess.run(\[.setxkbmap., k\]" $OTR/ui.py &&
  python3 -m py_compile $OTR/ui.py'
cp /tmp/conf.rq $OTR_CONF; cp /tmp/site.rq $OTR_SITE
ok "code 1 before the desktop on a known VM waits for the VM and signs in again, before the rules of an open session, at most 3 times" 'S=$(sesstxt); a=$(echo "$S" | grep -nF "if [ \"\$ec\" = 1 ] && [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! shell_check && shell_known && [ \"\$d\" -ge 20 ] && [ \"\$d\" -lt 300 ] && [ \$noshell -lt 3 ]; then" | cut -d: -f1); b=$(echo "$S" | grep -nF "if [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! {" | cut -d: -f1); [ -n "$a" ] &&
  [ -n "$b" ] && [ "$a" -lt "$b" ] && echo "$S" | sed -n "$a,$((a+5))p" | grep -q "vm_wait && { att=\$((att-1)); return 10; }" &&
  echo "$S" | grep -qF "rm -f \"\$OTR_KRUN/kiosk.vm\" \"\$OTR_KRUN/kiosk.quality\" \"\$OTR_KRUN/kiosk.desktop\" \"\$OTR_KRUN/kiosk.shell\""'
ok "a desktop that was ready ends the wait for the VM: a drop after it reconnects at once, never as a VM not ready" 'S=$(sesstxt); r=$(echo "$S" | grep -nxF "  shell_check && { vmwait=0; vmfails=0; }" | cut -d: -f1); a=$(echo "$S" | grep -nF "if [ \"\$ec\" = 1 ] && [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! shell_check" | cut -d: -f1); [ -n "$r" ] &&
  [ -n "$a" ] && [ "$r" -lt "$a" ]'

ok "the secrets unit never pulls tpm2.target (on Debian it waits 90 s for a TPM a device may not have)" '! grep -q "^Wants=.*tpm2.target" /src/rootfs/etc/systemd/system/openthinrdp-secrets.service && grep -q "acpi/tables/TPM2" $OTR/secrets.sh'
# the loop of apply.sh that unmounts the storage now passed whole to Windows, run on a list of mounts of its own
APM=$(mktemp); printf '%s\n' '/dev/sda1 /boot/efi vfat rw 0 0' '/dev/sda2 /media/internal ext4 rw 0 0' '/dev/sdb1 /media/usbhold ext4 rw 0 0' '/dev/sdc1 /media/usbkeep ext4 rw 0 0' '/dev/sdd1 /media/usbnomount ext4 rw 0 0' '/dev/mmcblk0p1 /boot/firmware vfat rw 0 0' '/dev/sde1 /mnt/other ext4 rw 0 0' > $APM
apm_run(){ rm -f /tmp/apm.calls /tmp/apm.asked; ( usb_of_block(){ echo "$1" >> /tmp/apm.asked; [ "$1" != sda2 ] && echo "usb-$1"; }
  usb_mount_here(){ [ "$1" != usb-sdd1 ]; }; usb_dev_id(){ echo "id-${1#/dev/}"; }; usb_redirected(){ [ "$1" = id-sdb1 ]; }
  systemd-mount(){ echo "$*" >> /tmp/apm.calls; }
  eval "$(xsed -n "/^    awk .\$1 ~ \"\^\/dev\/sd\" \&\& \$2 ~ \"\^\/media\/\"/,/^    done\$/p" /src/rootfs/opt/openthinrdp/apply.sh | sed "s#/proc/mounts#$APM#")" ); }
apm_run
ok "apply.sh unmounts only disks on USB when the USB rules change (an internal SATA disk is sd* too: /boot/efi), the ones passed whole or no longer mountable here" '[ "$(sort /tmp/apm.asked | tr "\n" " ")" = "sda2 sdb1 sdc1 sdd1 " ] &&
  [ "$(sort /tmp/apm.calls | tr "\n" ",")" = "--umount /media/usbhold,--umount /media/usbnomount," ]'
ok "apply.sh unmounts only what usb-mount.sh mounted in /media (a Pi booting from USB: /boot/firmware, /boot/efi and other mounts untouched)" '! grep -q "boot\|/mnt/other" /tmp/apm.calls && [ -s /tmp/apm.calls ]'
rm -f $APM
# the first block of boot.sh (the name from the MAC address) run for real, with its own copy of the libraries, a
# save-config.sh that accepts or refuses, and fakes for hostname and hostnamectl
HNB=$(mktemp -d); mkdir -p $HNB/lib $HNB/bin; cp $OTR/lib/netif.sh $HNB/lib/
sed -n '/^if \[ "\$(hostname)" = thinclient \]; then$/,/^fi$/p' $OTR/boot.sh | sed "s#/etc/hosts#$HNB/hosts#g" > $HNB/block.sh
printf '#!/bin/sh\necho "$*" >> %s/hostname.set\n' $HNB > $HNB/bin/hostnamectl
printf '#!/bin/sh\n[ -n "$1" ] && { echo "$1" >> %s/hostname.set; exit 0; }\ncat %s/hostname\n' $HNB $HNB > $HNB/bin/hostname
printf '#!/bin/sh\ngrep -q "^HOSTNAME=" "$1" && cp "$1" %s/saved\n[ -f %s/refuse ] && { echo "- BROKER is not valid"; exit 1; }; exit 0\n' $HNB $HNB > $HNB/save-config.sh
chmod +x $HNB/bin/* $HNB/save-config.sh
hn_run(){ rm -f $HNB/hostname.set $HNB/saved; printf '127.0.0.1\tlocalhost\n127.0.1.1\tthinclient\n' > $HNB/hosts; : > $OTR_EVENTS
  ( OTR=$HNB; PATH=$HNB/bin:$PATH; . $HNB/block.sh ); }
MACN=thinclient-$(tr -d ':' < /sys/class/net/"$(. "$OTR"/lib/netif.sh; main_nic)"/address | cut -c7-)
echo thinclient > $HNB/hostname; hn_run; grep -qx "HOSTNAME=$MACN" $HNB/saved; hn_saved=$?; if [ ! -e $HNB/hostname.set ]; then hn_noset=0; else hn_noset=1; fi; grep -q "name of this device: $MACN (from its MAC address)" $OTR_EVENTS; hn_ev=$?
touch $HNB/refuse; hn_run; hn_set=$(cat $HNB/hostname.set); hn_hosts=$(grep -c "^127.0.1.1.$MACN$" $HNB/hosts); grep -q "settings not valid, fix them in the settings dialog: BROKER is not valid" $OTR_EVENTS; hn_why=$?
rm -f $HNB/refuse; echo mypc > $HNB/hostname; hn_run; if [ ! -e $HNB/saved ] && [ ! -s $OTR_EVENTS ]; then hn_own=0; else hn_own=1; fi
rm -rf $HNB
ok "a new device gets its name even when another setting is not valid, and the log says why" '[ $hn_saved = 0 ] && [ $hn_noset = 0 ] && [ $hn_ev = 0 ] && [ "$hn_set" = "set-hostname $MACN" ] &&
  [ "$hn_hosts" = 1 ] && [ $hn_why = 0 ] && [ $hn_own = 0 ]'
# the fallback really renames: an invalid setting in the device file, save-config.sh refuses, the name is set anyway
ok "save-config.sh refuses a rename while another stored setting is invalid (the case the fallback covers)" 'printf "WAKE_MAC=zz\n" > /etc/openthinrdp/openthinrdp.conf; printf "HOSTNAME=thinclient-3af1d7\n" > "$T"; R=$($OTR/save-config.sh "$T" --print 2>&1); rc=$?; : > /etc/openthinrdp/openthinrdp.conf; [ $rc -ne 0 ] &&
  [ -n "$R" ]'
# --- secrets in the TPM (lib/secrets.sh, secrets.sh). A fake TPM: systemd-creds "seals" with base64 while
# /tmp/faketpm exists (and gives back something else while /tmp/fakebad exists); systemd-analyze has-tpm2 answers
# like a full TPM then, like "partial" (16) otherwise
mkdir -p /usr/local/bin
printf '#!/bin/bash\n[ "$1" = has-tpm2 ] || exit 1\n[ -f /tmp/faketpm ] && exit 0 || exit 16\n' > /usr/local/bin/systemd-analyze
printf '#!/bin/bash\nin="${@: -2:1}"; out="${@: -1}"; [ -f /tmp/faketpm ] || exit 1\ncase "$1" in\n  encrypt) { echo SEALED; base64 -w0 "$in"; } > "$out" ;;\n  decrypt) echo "$out" >> /run/creds-outs; [ "$(head -1 "$in")" = SEALED ] || exit 1; if [ -f /tmp/fakebad ]; then echo garbage > "$out"; else tail -n +2 "$in" | base64 -d > "$out"; fi ;;\n  *) exit 1 ;;\nesac\n' > /usr/local/bin/systemd-creds
chmod 755 /usr/local/bin/systemd-analyze /usr/local/bin/systemd-creds
. $OTR/lib/secrets.sh
C=$OTR_ETC/smb.cred; R=/run/openthinrdp/secrets
rm -rf $OTR_SEALED /run/openthinrdp; printf 'username=svc\npassword=Secret1\n' > $C; chmod 600 $C; otr_krun   # (the directory of the kiosk is in it)
ok "secrets: without a TPM the plain file stays" '$OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && [ "$(secret_path smb.cred)" = $C ] && [ "$(secret_mode)" = "file (no TPM)" ]'
touch /tmp/faketpm; : > $OTR_EVENTS
ok "secrets: with a TPM the plain file moves into it, its path a link to memory" '$OTR/secrets.sh && [ -L $C ] && [ "$(readlink $C)" = $R/smb.cred ] && grep -qx password=Secret1 $C &&
  [ -s $OTR_SEALED/smb.cred.cred ] && ! grep -q Secret1 $OTR_SEALED/smb.cred.cred && grep -q "secrets moved into the TPM: smb.cred" $OTR_EVENTS'
ok "secrets: read back from memory, root only" '[ "$(secret_path smb.cred)" = $R/smb.cred ] && [ "$(stat -c %a $R/smb.cred)" = 600 ] && [ "$(secret_mode)" = tpm ]'
rm -rf /run/openthinrdp; otr_krun
ok "secrets: at the next start out of the TPM again, through the same path" '$OTR/secrets.sh && grep -qx password=Secret1 $C'
rm -f $C; printf 'username=x\npassword=stray\n' > $C
ok "secrets: a stray plain copy is replaced by the link" '$OTR/secrets.sh && [ -L $C ] && grep -qx password=Secret1 $C'
rm -f /run/creds-outs
printf 'username=svc\npassword=Secret2\n' > /tmp/new.cred; secret_store smb.cred /tmp/new.cred
ok "secrets: a new value goes into the TPM, never to the plain file" '[ ! -e /tmp/new.cred ] && [ -L $C ] && grep -qx password=Secret2 $C && ! grep -q Secret2 $OTR_SEALED/smb.cred.cred'
ok "secrets: the check that the TPM gives the secret back decrypts into the root-only folder in memory, nothing in /tmp" '[ -s /run/creds-outs ] && ! grep -v "^$R/" /run/creds-outs | grep -q .'; rm -f /run/creds-outs
touch /tmp/fakebad; printf 'ctrl_interface=/run/wpa_supplicant\n' > /tmp/w.conf; : > $OTR_EVENTS; secret_store wifi.conf /tmp/w.conf; rm -f /tmp/fakebad
ok "secrets: a TPM that does not give it back correctly leaves the plain file" '[ -f /etc/wpa_supplicant/openthinrdp-wifi.conf ] && [ ! -L /etc/wpa_supplicant/openthinrdp-wifi.conf ] &&
  [ ! -e $OTR_SEALED/wifi.conf.cred ] && grep -q "did not give it back correctly" $OTR_EVENTS'
rm -f /etc/wpa_supplicant/openthinrdp-wifi.conf
mkdir -p /etc/ssh/sshd_config.d; printf 'fake host key\n' > /tmp/hk; secret_store ssh_host_ed25519_key /tmp/hk
ok "secrets: sshd is pointed at the host key in memory before it starts" '$OTR/secrets.sh && grep -qx "HostKey $R/ssh_host_ed25519_key" /etc/ssh/sshd_config.d/00-openthinrdp-hostkeys.conf &&
  [ -s $R/ssh_host_ed25519_key ] && [ ! -e /etc/ssh/ssh_host_ed25519_key ]'
mkdir -p $OTR_ETC/dot1x; printf 'KEY\n' > /tmp/k; secret_store eap-client.key /tmp/k
ok "secrets: the 802.1X key in the TPM keeps its path (the Wi-Fi configuration names it), a link to memory" '[ -L $OTR_ETC/dot1x/client.key ] &&
  [ "$(readlink $OTR_ETC/dot1x/client.key)" = $R/eap-client.key ] && grep -qx KEY $OTR_ETC/dot1x/client.key && ! grep -q KEY $OTR_SEALED/eap-client.key.cred'
rm -rf $OTR_SEALED/eap-client.key.cred $R/eap-client.key $OTR_ETC/dot1x
echo TPM_SECRETS=off >> $OTR_CONF; : > $OTR_EVENTS
ok "secrets: TPM_SECRETS=off puts them back in root-only files" '$OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && grep -qx password=Secret2 $C && [ "$(stat -c %a $C)" = 600 ] &&
  [ -f /etc/ssh/ssh_host_ed25519_key ] && [ ! -e $OTR_SEALED/smb.cred.cred ] && [ ! -e /etc/ssh/sshd_config.d/00-openthinrdp-hostkeys.conf ] && grep -q "back to root-only files" $OTR_EVENTS &&
  [ "$(secret_mode)" = "file (TPM_SECRETS=off)" ]'
ok "secrets: TPM_SECRETS=off moves nothing in" '$OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && [ ! -e $OTR_SEALED/smb.cred.cred ]'
sed -i '/^TPM_SECRETS=/d' $OTR_CONF; rm -f /etc/ssh/ssh_host_ed25519_key
printf '\xef\xbb\xbfTPM_SECRETS = off\r\n' > $OTR_LIB/central-common.conf
ok "secrets: off in the central settings counts before they are applied" '[ "$(secret_setting)" = off ] && $OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && [ ! -e $OTR_SEALED/smb.cred.cred ]'
printf 'TPM_SECRETS=on\n' > $OTR_LIB/central-host.conf
ok "secrets: on for this device in the central settings wins over the common off" '[ "$(secret_setting)" = on ] && $OTR/secrets.sh && [ -L $C ] && [ -s $OTR_SEALED/smb.cred.cred ]'
rm -f $OTR_LIB/central-common.conf $OTR_LIB/central-host.conf
rm -f /tmp/faketpm; rm -rf /run/openthinrdp; : > $OTR_EVENTS; otr_krun
ok "secrets: a TPM that does not give them back is tried three times at a start, kept for the next starts, given up and reported once at the third" '$OTR/secrets.sh &&
  [ -f $OTR_SEALED/smb.cred.cred ] && [ "$(cat $OTR_SEALED/smb.cred.fails)" = 1 ] && grep -q "not readable from the TPM at this start: smb.cred" $OTR_EVENTS && ! grep -q "NOT readable" $OTR_EVENTS &&
  $OTR/secrets.sh && [ -f $OTR_SEALED/smb.cred.cred ] && $OTR/secrets.sh && [ -f $OTR_SEALED/smb.cred.cred.unreadable ] && [ ! -f $OTR_SEALED/smb.cred.cred ] && [ ! -e $OTR_SEALED/smb.cred.fails ] &&
  [ ! -e $C ] && grep -q "NOT readable from the TPM: smb.cred" $OTR_EVENTS && $OTR/secrets.sh && [ "$(grep -c "NOT readable" $OTR_EVENTS)" = 1 ]'
rm -rf $OTR_SEALED /run/openthinrdp /usr/local/bin/systemd-analyze /usr/local/bin/systemd-creds /etc/ssh/sshd_config.d/00-openthinrdp-hostkeys.conf; otr_krun

# --- USB devices held until the desktop is up (usb-hold.sh runs as root through sudo from the kiosk)
ok "usb-hold: only VID:PID ids are accepted (a valid id goes through; a bad one is refused with its message and code 2)" 'mkdir -p /tmp/uh-none; USB_SYS=/tmp/uh-none $OTR/usb-hold.sh hold "abcd:1234" >/dev/null 2>&1 && e=$($OTR/usb-hold.sh hold "abcd:1234" "1-1;reboot" 2>&1 >/dev/null); r=$?; [ $r = 2 ] && [ "$e" = "not a VID:PID: 1-1;reboot" ] &&
  e=$($OTR/usb-hold.sh hold ../x 2>&1 >/dev/null); r=$?; [ $r = 2 ] && [ "$e" = "not a VID:PID: ../x" ]; k=$?; rm -rf /tmp/uh-none; [ $k = 0 ]'
ok "usb-hold: a held entry that is not a hub port is never written" 'mkdir -p /tmp/x-port1; echo 1 > /tmp/x-port1/disable; printf "%s\n" /sys/devices/../../tmp/x-port1 /tmp/x-port1 > /run/openthinrdp-usb-held; $OTR/usb-hold.sh release &&
  [ "$(cat /tmp/x-port1/disable)" = 1 ] && [ ! -e /run/openthinrdp-usb-held ]'
ok "usb-hold: the kiosk may run it through sudo, with hold or release only" 'grep -qE "/opt/openthinrdp/usb-hold.sh hold \*, /opt/openthinrdp/usb-hold.sh release," /etc/sudoers.d/openthinrdp'
ok "usb-hold: a keyboard or mouse (HID boot protocol) is never switched off, whatever ids are asked; another device is" 'U=/tmp/uh-sys; rm -rf $U; for n in 1-1 1-2; do mkdir -p $U/$n/port-$n $U/$n/$n:1.0; echo 0 > $U/$n/port-$n/disable; ln -s $U/$n/port-$n $U/$n/port; echo 00 > $U/$n/bDeviceClass; done
  echo 1111 > $U/1-1/idVendor; echo aaaa > $U/1-1/idProduct; echo 03 > $U/1-1/1-1:1.0/bInterfaceClass; echo 01 > $U/1-1/1-1:1.0/bInterfaceProtocol
  echo 2222 > $U/1-2/idVendor; echo bbbb > $U/1-2/idProduct; echo 08 > $U/1-2/1-2:1.0/bInterfaceClass
  USB_SYS=$U $OTR/usb-hold.sh hold 1111:aaaa 2222:bbbb; r=$?; k=$(cat $U/1-1/port-1-1/disable); o=$(cat $U/1-2/port-1-2/disable); rm -rf $U /run/openthinrdp-usb-held
  [ $r = 0 ] && [ "$k" = 0 ] && [ "$o" = 1 ]'
ok "USB corner: started with the desktop of the session, stopped with it; the removal through sudo" 'grep -q "usb_corner >/dev/null 2>&1 & ucp=\$!" $OTR/lib/kiosk-session.sh &&
  grep -q "kill \"\$ucp\"" $OTR/lib/kiosk-session.sh && grep -q "^\. /opt/openthinrdp/lib/kiosk-usb.sh" $OTR/kiosk.sh && grep -qF "/opt/openthinrdp/usb-eject.sh \"\"," /etc/sudoers.d/openthinrdp &&
  grep -q "sudo -n \"\$OTR/usb-eject.sh\"" $OTR/lib/kiosk-usb.sh'

# the address of the device comes from the default route when its main adapter has none
. /opt/openthinrdp/lib/netif.sh
RN=$(route_nic)
# a Wi-Fi card that no driver took (Intel BE201 on Linux 6.12) is named, the others not; a card with its driver is not
PS=$(mktemp -d); mkdir -p $PS/0000:00:14.3 $PS/0000:01:00.0 $PS/0000:02:00.0 $PS/0000:00:1f.6
printf '0x028000\n' > $PS/0000:00:14.3/class; printf '0x8086\n' > $PS/0000:00:14.3/vendor; printf '0x7740\n' > $PS/0000:00:14.3/device
printf '0x028000\n' > $PS/0000:01:00.0/class; ln -s /tmp $PS/0000:01:00.0/driver; mkdir -p $PS/0000:01:00.0/net/wlp1s0
mkdir -p $PS/0000:03:00.0/bcma0:1/net/wlan0; printf '0x028000\n' > $PS/0000:03:00.0/class
printf '0x020000\n' > $PS/0000:00:1f.6/class
printf '0x030000\n' > $PS/0000:02:00.0/class
WU=$(PCISYS=$PS wifi_unbound)
ok "netif: wifi_unbound names the Wi-Fi card without a network interface, never one with its own or its bus core's, or another kind of card" '[ "$(printf "%s\n" "$WU" | grep -c .)" = 1 ] && printf "%s\n" "$WU" | grep -qE "(0x8086:0x7740|Intel)"'
rm -rf $PS
# Broadcom's driver (wl) for a Broadcom Wi-Fi card no free driver runs, never for one that runs or another maker's
PS=$(mktemp -d); WA='pci:v*d*sv*sd*bc02sc80i*'
bc(){ mkdir -p "$PS/$1"; printf '%s\n' "$2" > "$PS/$1/vendor"; printf '0x028000\n' > "$PS/$1/class"; printf 'pci:v0000%sd0000%ssv00001028sd00000016bc02sc80i00\n' "$3" "$4" > "$PS/$1/modalias"; }
mpl(){ printf '#!/bin/sh\necho "$*" >> %s\n' "$PS/mp.log" > "$PS/mp"; chmod +x "$PS/mp"; }; mpl
bc 0000:00:14.3 0x8086 8086 7740
bc 0000:02:00.0 0x14e4 14E4 4727; mkdir -p "$PS/0000:02:00.0/bcma0:1/net/wlan0"
wb(){ PCISYS=$PS WL_ALIASES=${1-$WA} MODPROBE=$PS/mp WL_CARD=$PS/card $OTR/wifi-broadcom.sh; }
wb; WB1=$(cat $PS/mp.log 2>/dev/null); [ -e $PS/card ] && WB1+=" card"
bc 0000:03:00.0 0x14e4 14E4 4331
wb; WB2=$(cat $PS/mp.log 2>/dev/null); WBC=$(cat $PS/card 2>/dev/null)
# a start on a kernel without wl (a new one of Debian's security updates, not built yet): said
: > $OTR_EVENTS; wb ""; WBK=$(cat $OTR_EVENTS)
# the disk in a PC without a Broadcom card: nothing remembered
mkdir $PS/x.away; mv $PS/0000:02:00.0 $PS/0000:03:00.0 $PS/x.away/
wb; [ -e $PS/card ] && WBG=kept || WBG=gone
ok "wifi-broadcom.sh: wl only for a Broadcom card without an interface that wl knows; the free drivers let go first" '[ -z "$WB1" ] && printf "%s\n" "$WB2" | grep -qx -- "-r b43 b43legacy brcmsmac bcma ssb" && printf "%s\n" "$WB2" | grep -qx wl'
ok "session: ordered only after logind, the boot picture and the secrets, not after the network (systemd-user-sessions); the boot settings run below it" 'grep -qx "After=systemd-logind.service plymouth-start.service openthinrdp-secrets.service" /src/rootfs/etc/systemd/system/openthinrdp-session.service &&
  ! grep -q "^After=.*systemd-user-sessions" /src/rootfs/etc/systemd/system/openthinrdp-session.service && ! grep -q pam_nologin /src/rootfs/etc/pam.d/openthinrdp-session &&
  grep -qx "Nice=10" /src/rootfs/etc/systemd/system/openthinrdp-boot.service'
ok "wifi-broadcom.sh: wl never loads by itself, the service runs before the network settings of the boot" 'grep -qx "blacklist wl" /src/rootfs/etc/modprobe.d/openthinrdp-wl.conf &&
  grep -q "^Before=openthinrdp-boot.service network-pre.target" /src/rootfs/etc/systemd/system/openthinrdp-broadcom.service && grep -q openthinrdp-broadcom.service $OTR/lib/units.sh'
ok "wifi-broadcom.sh: the card given to wl remembered, a start on a kernel without wl said, nothing remembered without the card" '[ "$WBC" = 0000:03:00.0 ] &&
  echo "$WBK" | grep -q "Broadcom card 0000:03:00.0 needs Broadcom.s driver (wl), not built for the kernel" && [ "$WBG" = gone ] &&
  grep -q "^\[ \${#cards\[@\]} -gt 0 \] || { rm -f \"\$WL_CARD\"; exit 0; }" $OTR/wifi-broadcom.sh &&
  [ "$(grep -n "udevadm settle" $OTR/wifi-broadcom.sh | cut -d: -f1)" -gt "$(grep -n "cards+=" $OTR/wifi-broadcom.sh | cut -d: -f1)" ] && grep -q secure_boot $OTR/selftest.sh &&
  ! grep -q SecureBoot- $OTR/selftest.sh $OTR/wifi-broadcom.sh'
ok "image: wl built for the kernel of the image, then the compiler, headers and DKMS removed again; built again for each kernel of the security updates" 'grep -qx "bash \$OTR/wl-build.sh \"\$K\".*" /src/image/lb/hook.chroot &&
  grep -q "apt_install \"linux-headers-\$k\" broadcom-sta-dkms" $OTR/wl-build.sh && grep -qF "apt_purge_only \"\" \$(comm -13 <(echo \"\$before\") <(dpkg-query" $OTR/wl-build.sh &&
  grep -q "firmware-ti-connectivity" /src/image/lb/hook.chroot &&
  grep -qx "ExecStopPost=-/opt/openthinrdp/wl-build.sh new" /src/rootfs/etc/systemd/system/apt-daily-upgrade.service.d/openthinrdp.conf &&
  grep -q "^\$OTR/wl-build.sh new" /src/management/publish/install.sh && [ "$($OTR/wl-build.sh; echo $?)" != 0 ]'
rm -rf $PS
ok "first start: without a network the Wi-Fi page, or the card without a driver named; the site settings waited for up to 60 s" 'F=$(sed -n "/^first_network(){/,/^}/p" $KSH); echo "$F" | grep -q "wifi_page" &&
  echo "$F" | grep -q "wifi_unbound" && echo "$F" | grep -q "L_WP_NODRIVER" && echo "$F" | grep -qF "for ((i = 1; i <= 60; i++)); do managed && break" && echo "$F" | grep -qF "if [ -n \"\$b\" ] || [ \"\$GREETER\" != 1 ] || managed; then return 0; fi"'
rm -f /tmp/ht.*; HL=$(mktemp -d)
( kload; OTR_LOG=$HL; ip(){ echo "2: eth0 inet 192.0.2.5/24"; }; main_nic(){ echo eth0; }; sleep(){ :; }; sudo(){ echo "$*" >> /tmp/ht.sudo; }; ev(){ echo "$*" >> /tmp/ht.ev; }
  first_hardware_test; wait; cp /tmp/ht.sudo /tmp/ht.sudo1; echo "# report" > $HL/selftest.md; rm -f /tmp/ht.sudo; first_hardware_test; wait; [ -e /tmp/ht.sudo ] && echo again > /tmp/ht.second )
ok "first start: the hardware test runs in the background, once, with no screen" 'grep -qx -- "-n /opt/openthinrdp/selftest.sh --save" /tmp/ht.sudo1 &&
  [ "$(cat /tmp/ht.ev)" = "hardware test of the first start done" ] && [ ! -e /tmp/ht.second ] && [ ! -e /tmp/ht.sudo ]'
rm -rf $HL /tmp/ht.*
ok "netif: route_nic names the adapter of the default route" '[ -z "$(ip -4 route show default)" ] || [ -n "$RN" ]'
ok "netif: nic_ipv4 of that adapter is an IPv4 with prefix" '[ -z "$RN" ] || [[ $(nic_ipv4 "$RN") =~ ^[0-9]+(\.[0-9]+){3}/[0-9]+$ ]]'
ok "netif: nic_ipv4 of a missing adapter is empty" '[ -z "$(nic_ipv4 nosuchnic0)" ]'
ok "report: falls back to the route when the main adapter has no address (and then names that adapter)" '( L=$(grep "^if \[ -z \"\$IPC\" \]; then R=\$(route_nic)" $OTR/report.sh); [ -n "$L" ] || exit 1
  nic_ipv4(){ case $1 in eth1) echo 10.0.0.5 ;; esac; }; route_nic(){ echo eth1; }
  IF=eth0; IPC=""; eval "$L"; [ "$IPC" = 10.0.0.5 ] && [ "$IF" = eth1 ] || exit 1; IF=eth0; IPC=192.168.1.9; eval "$L"; [ "$IPC" = 192.168.1.9 ] && [ "$IF" = eth0 ] || exit 1
  route_nic(){ echo; }; IF=eth0; IPC=""; eval "$L"; [ -z "$IPC" ] && [ "$IF" = eth0 ] )'

# a FreeRDP that does not read any more: data waits in its socket, and what it was doing is kept (hang_report, lib/common.sh)
python3 -c 'import socket,time
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1], flush=True); s.listen(1)
c,_=s.accept(); c.sendall(b"x" * 60000)
time.sleep(30)' > /tmp/hang.port & SRV=$!
for i in $(seq 1 50); do [ -s /tmp/hang.port ] && break; command sleep 0.1; done
python3 -c 'import socket,sys,time; s=socket.create_connection(("127.0.0.1", int(sys.argv[1]))); time.sleep(30)' "$(cat /tmp/hang.port)" & DEAF=$!
# the data is in the socket when hang_report looks: waited for, not a fixed pause
for i in $(seq 1 50); do ss -tn 2>/dev/null | grep -qE "^ESTAB +[1-9][0-9]* " && break; command sleep 0.1; done
OTR_LOG=$(mktemp -d); touch $OTR_KRUN/kiosk.log; hang_report $DEAF
ok "watchdog: hang_report keeps its sockets and threads in session-hang.log" 'grep -q "^=== .* FreeRDP $DEAF" $OTR_LOG/session-hang.log && grep -q "unread [1-9]" $OTR_LOG/session-hang.log && grep -q "wchan=" $OTR_LOG/session-hang.log'
kill $SRV $DEAF 2>/dev/null; rm -rf "${OTR_LOG:?}"; OTR_LOG=/var/log/openthinrdp
ok "kiosk: no systemctl is-active on the collected update unit (journal noise every 5 s)" '! grep -q "is-active -q openthinrdp-update" $KSH && grep -q "^updating()" $OTR/lib/common.sh'

# a connection can always be left: Cancel while it connects, a time limit, a stopped FreeRDP, never an empty user
# Cancel on the connecting screen (session_screen, with its screen standing in): the FreeRDP of this attempt killed (a
# child of connect, here a sleep named xfreerdp3), the mark left for session, which goes back to the sign-in (5)
CX=$(mktemp -d); cp /bin/sleep $CX/xfreerdp3
ok "kiosk: Cancel on the connecting screen kills the attempt and goes back to the sign-in" '( kload; rm -f $OTR_KRUN/kiosk.cancel; ui(){ cat > /dev/null; return 30; }; ( $CX/xfreerdp3 30; true ) & xp=$!; command sleep 0.3; t=$EPOCHSECONDS; echo 10 | session_screen; wait $xp; [ $(( EPOCHSECONDS - t )) -lt 5 ] &&
  [ -f $OTR_KRUN/kiosk.cancel ] ); r=$?; rm -f $OTR_KRUN/kiosk.cancel; [ $r = 0 ] && sesstxt | grep -qF "if [ -f \"\$OTR_KRUN/kiosk.cancel\" ]; then rm -f" &&
  signtxt | grep -qF "[ \$res -eq 5 ] && break"'
ok "kiosk: without the screens of ui.py the attempt runs without one, nothing is cancelled" '( kload; rm -f $OTR_KRUN/kiosk.cancel; GREETER=0; ( $CX/xfreerdp3 2; true ) & xp=$!; echo 10 | session_screen; wait $xp; [ ! -f $OTR_KRUN/kiosk.cancel ] )'
rm -rf $CX
# ui: GREETER=0 starts nothing, gives UI_NONE (125) and keeps the message for the emergency form; ui.py failing is
# UI_NONE too (an event), its own answers (Cancel 1, a button) pass as they are; never a Cancel made up
ok "ui: no screen = UI_NONE, the message kept for the emergency form; ui.py failing = UI_NONE with an event, its answers as they are" '( kload; ev(){ echo "EV $*" >> /tmp/ui.ev; }; : > /tmp/ui.ev; python3(){ echo RAN >> /tmp/ui.ev; return ${PYRC:-1}; }; GREETER=0; UI_LAST=""; ui message --heading="No network" --text="Check the cable" --timeout=2; [ $? = 125 ] &&
  [ "$UI_LAST" = "No network - Check the cable" ] && ! grep -q RAN /tmp/ui.ev && GREETER=1 && PYRC=125 && { ui message --text=x; [ $? = 125 ]; } &&
  grep -q "EV screen message of ui.py failed (code 125)" /tmp/ui.ev && PYRC=1 && { ui question --text=x; [ $? = 1 ]; } && PYRC=30 && { ui progress; [ $? = 30 ]; } &&
  [ "$(grep -c "^EV" /tmp/ui.ev)" = 1 ] ); r=$?; rm -f /tmp/ui.ev; [ $r = 0 ]'
ok "kiosk: every pgrep and pkill limited to the kiosk account (-u), never another account's processes" '[ -z "$(grep -E "^[^#]*\<(pgrep|pkill)\>" $KSH | grep -v -- "-u \"\?\$UID")" ] && grep -qE "^[^#]*\<pkill\>" $KSH'
ok "ui text helpers: plain drops the Pango tags, markup escapes & < >" '( kload; [ "$(plain "<b>Hello</b> <i>a</i> & b")" = "Hello a & b" ] && [ "$(markup "a & <b>")" = "a &amp; &lt;b&gt;" ] )'
ok "kiosk: no desktop after the time limit (FreeRDP killed, or the steps of connect stopped when it is not there yet): said, not retried" '( kload; rm -f $OTR_KRUN/kiosk.timeout /tmp/sw.ev; ev(){ echo "$*" >> /tmp/sw.ev; }
  U=frank; ctmo=150; s3=0; st=$((EPOCHSECONDS - 10)); sleep 60 & fp=$!; trap "kill $fp 2>/dev/null" EXIT; sw_timeout && kill -0 $fp && [ ! -e $OTR_KRUN/kiosk.timeout ] || exit 1
  s3=1; st=$((EPOCHSECONDS - 200)); sw_timeout && kill -0 $fp || exit 1
  s3=0; sw_timeout; r=$?; wait $fp 2>/dev/null; w=$?; [ $r = 1 ] && [ $w = 137 ] && [ -e $OTR_KRUN/kiosk.timeout ] && grep -q "no desktop after 150 s, stopped" /tmp/sw.ev || exit 1
  rm -f $OTR_KRUN/kiosk.timeout; bash -c "sleep 60 & wait" & xp=$!; sleep 0.3; fp=""; sw_timeout; r=$?; sleep 0.3; [ $r = 1 ] && [ -z "$(pgrep -P $xp)" ] && [ -e $OTR_KRUN/kiosk.timeout ]; ec=$?; kill $xp 2>/dev/null; rm -f $OTR_KRUN/kiosk.timeout; exit $ec )'
ok "kiosk: FreeRDP stopped by the kernel (state T) for 10 s: killed, said, the attempt ends with an error, not retried" '( kload; rm -f $OTR_KRUN/kiosk.stopped /tmp/sw.ev /tmp/sw.hang; ev(){ echo "$*" >> /tmp/sw.ev; }; hang_report(){ echo "$1" >> /tmp/sw.hang; }
  sleep 60 & fp=$!; trap "kill $fp 2>/dev/null" EXIT; sleep 0.2; stopped=7; dt=5; sw_stopped && [ $stopped = 0 ] && [ ! -e $OTR_KRUN/kiosk.stopped ] || exit 1
  kill -STOP $fp; sleep 0.3; sw_stopped && [ $stopped = 5 ] && kill -0 $fp || exit 1
  sw_stopped; r=$?; wait $fp 2>/dev/null; w=$?; [ $r = 1 ] && [ $w = 137 ] && [ -e $OTR_KRUN/kiosk.stopped ] && grep -q "FreeRDP stopped (state T) for 10 s, killed" /tmp/sw.ev && [ "$(cat /tmp/sw.hang)" = $fp ]; ec=$?; rm -f $OTR_KRUN/kiosk.stopped; exit $ec )'
ok "kiosk: FreeRDP without a console (setsid, stdin /dev/null): it can never wait for an answer on tty1; its output in kiosk.log" '[ "$(cat /tmp/frdp.setsid)" = "-w stdbuf -oL xfreerdp3 /args-from:fd:3" ] &&
  [ "$(cat /tmp/frdp.stdin)" = /dev/null ] && [ "$(cat /tmp/frdp.stdout)" = $OTR_KRUN/kiosk.log ]'
ok "kiosk: the signature of the sign-in screen names the files it looks at (name, inode, size, time) and is written also when one is missing (no update offered, no logos)" '( kload; echo x > /tmp/fs.conf; OTR_CONF=/tmp/fs.conf; OTR_SITE=/nonexistent/site.conf; o=$(form_sig); r=$?; rm -f /tmp/fs.conf
  [ $r = 0 ] && [ "$(echo "$o" | grep -c "^/tmp/fs.conf [0-9]* 2 [0-9]*$")" = 1 ] && ! echo "$o" | grep -q nonexistent )'
ok "kiosk: a start of the screen forgets a session of the kiosk before it (the watcher would leave the screen alone)" 'sed -n "/^main(){/,/^}/p" $KSH | grep -qF "rm -f \"\$XFAIL\" \"\$INSESSION\""'
ok "kiosk: the FreeRDP lines reach kiosk.log while the session runs (line by line, not in blocks of 4 KB)" 'command -v stdbuf >/dev/null &&
  [ "$(cat /tmp/frdp.stdbuf)" = "-oL xfreerdp3 /args-from:fd:3" ] &&
  { { echo early; sleep 2; echo late; } | stdbuf -oL tr x y > /tmp/lb.on & { echo early; sleep 2; echo late; } | tr x y > /tmp/lb.off & for i in $(seq 1 15); do [ -s /tmp/lb.on ] && break; sleep 0.1; done; [ "$(cat /tmp/lb.on)" = early ] &&
  [ ! -s /tmp/lb.off ]; }; r=$?; wait; [ $r = 0 ]'
ok "kiosk: an empty user is the default one read again, else the name is asked" 'L=$(signtxt); echo "$L" | grep -qxF "  [ -z \"\$P\" ] && return 1" &&
  echo "$L" | grep -qxF "  [ -z \"\$U\" ] && cfgv U DEFAULT_USER" && echo "$L" | grep -q "L_E_NOUSER"'
# what the sign-in screen gives back ("user|password|", the yad form too) and the password remembered (user TAB password):
# a password with | in it, or ending with one, is kept whole (the remembered one must not lose a | at its end)
ok "kiosk: user and password from the sign-in screen and from the password remembered, | in the password kept" 'L=$(signtxt); s=$(echo "$L" | grep -xF "  U=\${OUT%%|*}; P=\${OUT#*|}; P=\${P%|}"); a=$(echo "$L" | grep -F "OUT=\"\${AUTOL%%\$'"'"'\t'"'"'*}|\${AUTOL#*\$'"'"'\t'"'"'}|\"; rc=10"); [ -n "$s" ] &&
  [ -n "$a" ] && ( ev(){ :; }; OUT="anna|pa|ss|"; eval "$s"; [ "$U/$P" = "anna/pa|ss" ] && AUTOL=$(printf "bruno\tpw|"); eval "${a%%; ev *}"; eval "$s"; [ "$U/$P" = "bruno/pw|" ] &&
  OUT="|x|"; eval "$s"; [ "$U/$P" = "/x" ] )'
# setsid really leaves no console: a program that opens /dev/tty fails at once instead of waiting
printf 'import os, pty, sys\nsys.exit(os.waitstatus_to_exitcode(pty.spawn(["sh", "-c", "exec 3</dev/tty"])))\n' > /tmp/pty-open.py
ok "setsid: no controlling terminal for the child (setsid is there; with a terminal the same open works)" 'command -v setsid >/dev/null && ! setsid -w sh -c "exec 3</dev/tty" 2>/dev/null && python3 /tmp/pty-open.py >/dev/null 2>&1; r=$?; rm -f /tmp/pty-open.py; [ $r = 0 ]'

# the file of a device gone from the folder: its last settings stay (a default user and a kiosk must not be lost)
ok "report: no file of this device = its last central settings kept, said once" 'grep -q "central-host.missing" $OTR/lib/report-settings.sh && grep -q "its last settings kept" $OTR/lib/report-settings.sh'

ok "ui: the buttons of a progress screen take no keyboard (an Enter after the password never presses Cancel)" 'grep -q "if A.progress: bt.set_can_focus(False)" $OTR/ui.py'

# session() as the kiosk runs it, with stand-ins for what it calls: connect leaves the flag the case names (the way
# the watchers of the session do) and ends with the exit code of the case, once per attempt (counted in a file).
# sess_case FLAGS EC [PREFLAGS]: prints "<return of session> <attempts>"
sess_case(){ ( cf=$1 ce=$2; kload; rm -f $OTR_KRUN/kiosk.* /tmp/sess.n; : > $OTR_EVENTS; HASUDP=0
    net_ok(){ :; }; wake_pc(){ :; }; pick_broker(){ echo b.example.test; }; frdp_caps(){ :; }; settings_load(){ :; }
    session_watch(){ :; }; session_screen(){ cat > /dev/null; }; pointer_idle_hide(){ :; }; quality_event(){ :; }; shell_learn(){ :; }
    sleep(){ :; }; sudo(){ :; }
    connect(){ echo x >> /tmp/sess.n; for f in $cf; do : > $OTR_KRUN/kiosk.$f; done; return $ce; }
    for f in $3; do : > $OTR_KRUN/kiosk.$f; done
    session u p > /dev/null 2>&1; echo "$? $(wc -l < /tmp/sess.n)" ); }
ok "kiosk: a session disconnected from the manager goes back to the sign-in (5), never reconnects, the flag gone" '[ "$(sess_case disconnect 0)" = "5 1" ] && grep -q "disconnected from the manager" $OTR_EVENTS && [ ! -e $OTR_KRUN/kiosk.disconnect ]'
ok "kiosk: a session left for a badge or for nobody at the device goes back to the sign-in (5), never reconnects" '[ "$(sess_case signinleft 0)" = "5 1" ]'
ok "kiosk: the attempt that ends after the time limit or with FreeRDP stopped is an error of the session (return 6), not a drop" '[ "$(sess_case timeout 0)" = "6 1" ] && [ "$(sess_case stopped 0)" = "6 1" ]'

# the Wi-Fi page: what iw scan says, read right (strongest first, one line per name, security, hidden names out)
SCAN='BSS 11:22:33:44:55:66(on wlp2s0)
	capability: ESS Privacy ShortSlotTime (0x0411)
	signal: -71.00 dBm
	SSID: Office Work
	RSN:	 * Version: 1
		 * Authentication suites: PSK
BSS 11:22:33:44:55:77(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -52.00 dBm
	SSID: Office Work
	RSN:	 * Version: 1
		 * Authentication suites: PSK
BSS aa:bb:cc:dd:ee:01(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -60.00 dBm
	SSID: Office Corp
	RSN:	 * Version: 1
		 * Authentication suites: IEEE 802.1X
BSS aa:bb:cc:dd:ee:02(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -80.00 dBm
	SSID: Old Router
BSS aa:bb:cc:dd:ee:03(on wlp2s0)
	capability: ESS (0x0401)
	signal: -66.00 dBm
	SSID: Guest
BSS aa:bb:cc:dd:ee:04(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -40.00 dBm
	SSID: 
	RSN:	 * Version: 1'
WS=$(eval "$(xsed -n '/^parse_scan(){/,/^}/p' $OTR/wifi.sh)"; printf '%s\n' "$SCAN" | parse_scan)
ok "wifi.sh: scan read right: strongest first, one line per name, psk/eap/open/wep, hidden names out" '[ "$(printf "%s\n" "$WS" | head -1)" = "$(printf "%s\t%s\t%s" -52 psk "Office Work")" ] &&
  [ $(printf "%s\n" "$WS" | grep -c "Office Work") -eq 1 ] && printf "%s\n" "$WS" | grep -q "eap	Office Corp" && printf "%s\n" "$WS" | grep -q "open	Guest" &&
  printf "%s\n" "$WS" | grep -q "wep	Old Router" && [ $(printf "%s\n" "$WS" | grep -c .) -eq 4 ]'
ok "wifi.sh: the kiosk may run it through sudo; a wrong password changes nothing (tried before save-config)" 'grep -q "/opt/openthinrdp/wifi.sh" /etc/sudoers.d/openthinrdp &&
  [ $(grep -n "step test" $OTR/wifi.sh | cut -d: -f1) -lt $(grep -n "save-config.sh\" \"\$f\" --heal 2>&1" $OTR/wifi.sh | cut -d: -f1) ]'
ok "ui.py: compiles, with the Wi-Fi page and the network on the sign-in screen" 'python3 -m py_compile $OTR/ui.py && grep -q "^if MODE == .wifi.:" $OTR/ui.py && grep -q "leave(8)" $OTR/ui.py'
# the time zones of the settings dialog: tz_list() of ui.py run alone (UTC and every zone of tzdata, sorted)
TZN=$(python3 - "$OTR/ui.py" <<'PY'
import ast, os, sys
t = ast.parse(open(sys.argv[1]).read())
f = [n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == 'tz_list'][0]
ns = {}; exec(compile(ast.Module([f], []), sys.argv[1], 'exec'), ns)
z = ns['tz_list']()
need = 300 if os.path.exists('/usr/share/zoneinfo/zone1970.tab') else 1
print('ok' if 'UTC' in z and len(z) >= need and z == sorted(z) else 'bad %d' % len(z))
PY
)
ok "settings dialog: the time zone chosen from the list of tzdata, with a search" '[ "$TZN" = ok ] && grep -q "fld TIMEZONE tz " $KSH && grep -q "elif typ in (.tz., .combo.):" $OTR/ui.py'
ok "drop: 255 with the error info 0x19/0x1A of Windows is the VM shutting down/restarting, the shutdown an ending as code 1 (no reconnection), the restart a drop, else error 255" '( K=$OTR/lib/kiosk-connect.sh; eval "$(sed -n "/^reason(){/,/^  \*) echo \"error \$1\" ;; esac; }$/p" $K)"; eval "$(sed -n "/^vm_going(){/,/; fi; }$/p" $K)"; eval "$(grep "^deliberate(){" $K)"; OTR_KRUN=$(mktemp -d); echo "[ERROR][x] - [rdp_set_error_info]: ERRINFO_UNKNOWN [0x0001001A]" > $OTR_KRUN/kiosk.log; a=$(reason 255); deliberate 255 ||
  e=1; echo "[ERROR][x] - [rdp_set_error_info]: ERRINFO_UNKNOWN [0x00010019]" > $OTR_KRUN/kiosk.log; b=$(reason 255); deliberate 255 &&
  e=$e.2; : > $OTR_KRUN/kiosk.log; c=$(reason 255); deliberate 255 || e=$e.3; deliberate 147 || e=$e.4; d=$(reason 147); rm -rf $OTR_KRUN; [ "$a" = "VM restarting" ] &&
  [ "$b" = "VM shutting down" ] && [ "$c" = "error 255" ] && [ "$d" = "network lost" ] && [ "$e" = 1.2.3.4 ] )'
ok "first start: the hardware test waits for an address first (up to 3 minutes), not run before DHCP" 'rm -f /tmp/hw.*; HL=$(mktemp -d)
  ( kload; OTR_LOG=$HL; main_nic(){ echo eth0; }; sleep(){ :; }; ev(){ :; }; sudo(){ echo "$(wc -l < /tmp/hw.ip)" > /tmp/hw.at; }
    ip(){ echo x >> /tmp/hw.ip; [ "$(wc -l < /tmp/hw.ip)" -ge 4 ] && echo "2: eth0 inet 192.0.2.5/24"; return 0; }
    first_hardware_test; wait; cp /tmp/hw.at /tmp/hw.at1; rm -f /tmp/hw.ip /tmp/hw.at
    ip(){ echo x >> /tmp/hw.ip; return 0; }
    first_hardware_test; wait ) && [ "$(cat /tmp/hw.at1)" = 4 ] && [ "$(cat /tmp/hw.at)" = 180 ]; r=$?; rm -rf $HL /tmp/hw.*; [ $r = 0 ]'
# --- the kiosk block of the audit (settings PIN window, Wake-on-LAN, the wait after a session, the redaction, texts)
# the settings PIN: typed once for the dialog; when the dialog is over (Save, Cancel, a return) it no longer counts
t_pin_window(){ ( kload; GREETER=1; ev(){ :; }; n=0
  pin_ok(){ PIN_TYPED=1234; return 0; }
  settings_page(){ n=$((n + 1)); [ $n = 1 ] && return 100; return 0; }
  settings_dialog; [ "$n" = 2 ] && [ -z "$PIN_TYPED" ] ); }
ok "settings dialog: the PIN window ends with the dialog, the Wi-Fi and Bluetooth round trip draws the page again by a loop" 't_pin_window &&
  grep -q "13) wifi_page; return 100 ;;" $KSH && grep -q "14) bt_page; return 100 ;;" $KSH && ! grep -q "wifi_page; settings_dialog" $KSH'
# Wake-on-LAN: a MAC address checked before the packet, a name with a slash has none learnt
t_wake_mac(){ ( kload; mkdir -p $OTR_LIB/wake; cp $OTR_CONF /tmp/wm.conf; echo aa:bb:cc:dd:ee:01 > $OTR_LIB/wake/pc2
  printf 'BROKER=pc1.example.test\nWAKE_MAC=zz\n' > $OTR_CONF; a=$(wake_mac pc1.example.test)
  printf 'BROKER=pc1.example.test\nWAKE_MAC=AA:BB:CC:DD:EE:02\n' > $OTR_CONF; b=$(wake_mac pc1.example.test)
  printf 'BROKER=pc1.example.test\n' > $OTR_CONF; c=$(wake_mac pc2); d=$(wake_mac "a/b")
  cp /tmp/wm.conf $OTR_CONF; rm -rf $OTR_LIB/wake /tmp/wm.conf
  [ -z "$a" ] && [ "$b" = AA:BB:CC:DD:EE:02 ] && [ "$c" = aa:bb:cc:dd:ee:01 ] && [ -z "$d" ] ); }
ok "Wake-on-LAN: a WAKE_MAC that is not a MAC address sends nothing and is said, the name rule is the one of remember.sh" 't_wake_mac && grep -q "is not a MAC address" $OTR_EVENTS'
# the wait after a session never restarts X while FreeRDP runs (a fake one: a file says it is alive); it is said at
# the start and once after the limit (OTR_AFTER_WAIT, 12 hours by default); when FreeRDP ends the restart is called
t_after_wait(){ ( d=$(mktemp -d); touch $d/alive
  printf '#!/bin/sh\ncase "$*" in *xfreerdp3*) [ -e %s/alive ] ;; *) exit 1 ;; esac\n' $d > $d/pgrep
  printf '#!/bin/sh\nexec /bin/sleep 0.1\n' > $d/sleep; printf '#!/bin/sh\nexit 0\n' > $d/pkill
  printf '#!/bin/sh\necho "$*" >> %s/restart\n' $d > $d/systemctl; chmod +x $d/*; : > $OTR_EVENTS
  PATH=$d:$PATH OTR_AFTER_WAIT=2 $OTR/kiosk-after-session.sh & p=$!; /bin/sleep 2
  a=0; [ ! -e $d/restart ] && kill -0 $p 2>/dev/null && a=1
  n1=$(grep -c "still open after 12 hours" $OTR_EVENTS); rm -f $d/alive; wait $p; r=$?
  b=0; [ -e $d/restart ] && b=1; rm -rf $d
  [ $a = 1 ] && [ "$n1" = 1 ] && [ $r = 0 ] && [ $b = 1 ] ); }
ok "after an update with a session open: the wait never restarts X while the session runs, and restarts it when it ends" 't_after_wait && [ "$(grep -c "still open after 12 hours" $OTR_EVENTS)" = 1 ]'
# every text of the translations that the code uses as a printf format prints without error in every language (one
# that starts with a dash would be taken for an option)
t_printf_texts(){ ( keys=$(grep -rhoE 'printf( -v [A-Za-z_]+)? "\$L_[A-Za-z0-9_]+"' /src/rootfs | grep -oE 'L_[A-Za-z0-9_]+' | sort -u)
  for f in /src/translations/*.txt; do for k in $keys; do v=$(sed -n "s/^${k#L_} = //p" $f | head -1); [ -n "$v" ] || continue
    [[ $v == -* ]] && { echo "dash: $f $k"; exit 1; }
    e=$(printf "$v" 1 1 1 1 1 1 1 1 2>&1 >/dev/null) ; [ -z "$e" ] || { echo "error: $f $k $e"; exit 1; }
  done; done ); }
ok "texts used as a printf format: none starts with a dash, none prints an error, in all 7 languages" 't_printf_texts'
# the diagnostics bundle: the secrets of a settings file removed, with blanks or export before the name, and the values
# of a web address that look like one
t_redact(){ ( eval "$(xsed -n "/^redact(){/,/; }\$/p" $OTR/diag-bundle.sh)"
  o=$(printf '  export WIFI_PSK=abc123\nKIOSK_URL=https://x.example.test/p?token=tok99&a=1&Key=kk88\nTITLE=plain\n' | redact)
  ! grep -qE "abc123|tok99|kk88" <<< "$o" && grep -q "a=1" <<< "$o" && grep -q "TITLE=plain" <<< "$o" ); }
ok "diagnostics bundle: a secret behind blanks, export or in a web address query is removed, the rest stays" 't_redact'
# the hardware report: an IPv6 address, a UUID and the name of the computer are not in it
t_report_words(){ ( l=$(grep -n "<uuid>" $OTR/selftest.sh | head -1 | cut -d: -f1); [ -n "$l" ] || exit 1
  sed -n "${l}p" $OTR/selftest.sh | sed -E "s/^ *\| //; s/ \\\\$//" > /tmp/rw.sh
  o=$(printf "disk 123e4567-e89b-12d3-a456-426614174000 at fe80::1c2:3d4 and 2001:db8:0:0:0:0:0:1\n" | bash /tmp/rw.sh); rm -f /tmp/rw.sh
  [[ $o == *"<uuid>"* ]] && [[ $o != *"fe80"* ]] && [[ $o != *"2001:db8"* ]]
  eval "$(xsed -n "/^own_words_out(){/,/printf .%s.n. \"\$x\"; }/p" $OTR/selftest.sh)"
  h=$(hostname); [ "${#h}" -ge 3 ] && [ "$(echo "error on $h now" | own_words_out)" = "error on <name> now" ]; ); }
ok "hardware report: UUIDs, IPv6 addresses and the name of the computer are taken out of the kernel messages" 't_report_words'
# the report in the address: at most 2000 bytes of it, cut at the end of a line and said
t_report_url(){ ( d=$(mktemp -d); for i in $(seq 1 400); do echo "- line $i of the report with some text in it"; done > $d/r.md
  sed -n "/<<'PY' 2>\/dev\/null/,/^PY/p" $OTR/lib/kiosk-settings.sh | sed '1d;$d' > $d/p.py
  python3 $d/p.py $d/r.md "Hardware report: x" > $d/o.txt; l=$(sed -n 2p $d/o.txt); n=${#l}; rm -rf $d
  [ "$n" -lt 8000 ] && [ "$n" -gt 1000 ] && [[ $l == *report%20cut* ]] ); }
ok "hardware report: the address carries a short part of the report (a long one may be refused), the cut said in the text" 't_report_url'
# the problem lines of a long report come first, so the 2000 bytes of the address always name the problem
t_report_fail(){ ( d=$(mktemp -d); { echo "# Hardware report"; for i in $(seq 1 200); do echo "- line $i of the report with some text in it"; done; echo '- `FAIL` **Broker** not reachable'; } > $d/r.md
  sed -n "/<<'PY' 2>\/dev\/null/,/^PY/p" $OTR/lib/kiosk-settings.sh | sed '1d;$d' > $d/p.py
  python3 $d/p.py $d/r.md "Hardware report: x" > $d/o.txt; r=$(sed -n 2p $d/o.txt | python3 -c 'import sys,urllib.parse; print(urllib.parse.unquote(sys.stdin.read()))'); rm -rf $d
  [[ $r == *'`FAIL` **Broker**'* ]] && [[ $r == "# Hardware report"* ]] ); }
ok "hardware report: a problem at the end of a long report is in the part that goes into the address" 't_report_fail'
# the dark monitor, run: three rounds of watch_screen with stubs. A dark output is set by its name once (not every round), the
# resolution and the layout only when the set of dark outputs changes
t_dark(){ ( W=$(mktemp -d); XLOG=$W/log; : > $XLOG; R=0; KSTATE=$W/ks; echo "100 0 en" > $KSTATE; FORMSIG=$W/none; INSESSION=$W/none; OTR_KRUN=$W
  eval "$(xsed -n '/^watch_screen(){/,/^  done; }$/p' $OTR/lib/kiosk-x.sh)"
  nap(){ R=$((R + 1)); [ $R -le 3 ]; }
  xr_scan(){ XR_DARK=(HDMI-A); [ $R -ge 3 ] && XR_DARK=(HDMI-A HDMI-B); return 0; }
  xrandr(){ echo "xrandr $*" >> $XLOG; }; xset(){ :; }; sleep(){ :; }
  cfg_unload(){ :; }; otr_lang(){ :; }; ev(){ :; }; background(){ :; }; otr_splash(){ :; }; form_close(){ :; }; updating(){ false; }
  display_modes(){ echo modes >> $XLOG; }; display_layout(){ echo layout >> $XLOG; }; display_bpc(){ echo bpc >> $XLOG; }
  watch_screen
  [ "$(grep -c '^xrandr --output HDMI-A --auto$' $XLOG)" = 2 ] && [ "$(grep -c '^xrandr --output HDMI-B --auto$' $XLOG)" = 1 ] &&
    [ "$(grep -c '^modes$' $XLOG)" = 2 ] && [ "$(grep -c '^layout$' $XLOG)" = 2 ] && ! grep -q '^xrandr --auto' $XLOG; ); }
ok "screen of the kiosk: a dark monitor is set by name once, the resolution and the layout again only when the set of dark monitors changes" 't_dark'
# DISPLAY_PRIMARY from a settings file that bypassed the schema is never calculated by bash
t_pri(){ ( W=$(mktemp -d); XLOG=$W/log; : > $XLOG; DLAY=""; rm -f /tmp/pri-pwn
  eval "$(xsed -n '/^display_layout(){/,/^  return 0; }$/p' $OTR/lib/kiosk-x.sh)"
  cfgv(){ case $2 in DISPLAY_PRIMARY) printf -v "$1" '%s' 'a[$(touch /tmp/pri-pwn)]' ;; *) printf -v "$1" '%s' '' ;; esac; }
  xr_conn(){ printf 'HDMI-A 1\nHDMI-B 1\n'; }; xr_scan(){ XR_SIDE=0; }; xrandr(){ echo "xrandr $*" >> $XLOG; }; ev(){ :; }
  display_layout; [ ! -e /tmp/pri-pwn ] ); }
ok "screens: a text in DISPLAY_PRIMARY is not calculated (no command runs)" 't_pri'
# DISPLAY_ORDER too, and the badge readers' ids given to badge.py as separate words after --
t_ord(){ ( W=$(mktemp -d); XLOG=$W/log; : > $XLOG; DLAY=""; rm -f /tmp/ord-pwn
  eval "$(xsed -n '/^display_layout(){/,/^  return 0; }$/p' $OTR/lib/kiosk-x.sh)"
  cfgv(){ case $2 in DISPLAY_ORDER) printf -v "$1" '%s' '2,a[$(touch /tmp/ord-pwn)],1' ;; *) printf -v "$1" '%s' '' ;; esac; }
  xr_conn(){ printf 'HDMI-A 1\nHDMI-B 1\n'; }; xr_scan(){ XR_SIDE=0; }; xrandr(){ echo "xrandr $*" >> $XLOG; }; ev(){ :; }
  display_layout; [ ! -e /tmp/ord-pwn ] && grep -q -- '--output HDMI-B --pos 0x0 --output HDMI-A --right-of HDMI-B' $XLOG ); }
ok "screens: a bad word in DISPLAY_ORDER is skipped (no command runs), the numbers keep their order" 't_ord'
t_badge(){ ( W=$(mktemp -d); OTR_KRUN=$W; BADGE_TAP=$W/tap; BADGE_PID=""; BADGE_IDS=""
  eval "$(xsed -n '/^badge_watch(){/,/BADGE_PID=\$!; }$/p' $OTR/lib/kiosk-signin.sh)"
  cfgv(){ case $2 in SIGNIN) printf -v "$1" badge ;; BADGE_READER) printf -v "$1" '%s' '08ff:0009 1234:abcd' ;; esac; }
  python3(){ printf '%s\n' "$@" > $W/args; }
  badge_watch; wait; printf '%s\n' "$OTR/lib/badge.py" "$W/tap" -- 08ff:0009 1234:abcd > $W/want; cmp -s $W/args $W/want ); }
ok "badge readers: the ids go to badge.py as separate words after --" 't_badge'
ok "texts of the footer, the address and the Wi-Fi signal come from the translation files of every language" '( for f in /src/translations/*.txt; do for k in HOST_FOOTER HOST_IP IP_SHOWN WIFI_SIGNAL; do grep -q "^$k = " $f || exit 1; done; done ) &&
  ! grep -q "·  IP" $OTR/kiosk.sh $OTR/lib/kiosk-connect.sh'
# the names put in /etc/hosts by network-tests.sh go (cat, not mv: /etc/hosts of a container is a mount)
[ -f /tmp/hosts.keep ] && { cat /tmp/hosts.keep > /etc/hosts; rm -f /tmp/hosts.keep; }
