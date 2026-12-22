# Tests of schedules, hours, first start, Wi-Fi, the errors sent, the live system, languages and the sign-in screens.
# Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
# --- the scheduled jobs of the manager (schedule.sh, section 2), run by the device with the manager closed
S=/tmp/sched; rm -rf $S; mkdir -p $S/bin; cp /src/rootfs/opt/openthinrdp/schedule.sh $S/schedule.sh
# systemctl: what it was asked; is-active = nothing running (no update to wait for)
printf '#!/bin/bash\ncase "$1" in is-active) exit 3 ;; esac\necho "$*" >> /tmp/sched/systemctl.log\n' > $S/bin/systemctl; chmod +x $S/bin/systemctl
# a remote session as the kiosk starts it: a process called xfreerdp3 with only /args-from:fd:3 on its
# command line, its user in kiosk.user (lib/kiosk-rdp.sh connect). The user is never on its command line
# (a test that looked for /u:alice would pass while the devices saw no session)
printf '#!/bin/bash\nsleep 300\n' > $S/xfreerdp3; chmod +x $S/xfreerdp3
sess_on(){ echo alice > $OTR_KRUN/kiosk.user; $S/xfreerdp3 /args-from:fd:3 & XP=$!; sleep 0.3; }
sess_off(){ pkill -P $XP; kill $XP 2>/dev/null; wait $XP 2>/dev/null; rm -f $OTR_KRUN/kiosk.user; }
ME=$(hostname); PAST=$(date -d '-1 min' '+%Y-%m-%d %H:%M'); PASTHM=$(date -d '-1 min' '+%H:%M'); JF=$OTR_LIB/jobs.conf
sched(){ rm -f $S/systemctl.log; PATH=$S/bin:$PATH bash $S/schedule.sh >/dev/null 2>&1; }
$S/xfreerdp3 --version & XP=$!; sleep 0.3
ok "session: an xfreerdp3 without /args-from (FreeRDP asked its version, its options) is no session" '! otr_session >/dev/null'
kill $XP 2>/dev/null; wait $XP 2>/dev/null
sess_on
ok "session: FreeRDP started by the kiosk is a session, its user from kiosk.user" '[ "$(otr_session)" = alice ]'
printf 'al\033]0;x\007ice\nsecond\n' > $OTR_KRUN/kiosk.user
ok "session: the user read as data: one line, no control characters" '[ "$(otr_session)" = "al]0;xice" ]'
rm -f $OTR_KRUN/kiosk.user
ok "session: a session whose user the kiosk did not say (started by the kiosk of before an update) is still one" 'otr_session >/dev/null && [ -z "$(otr_session)" ]'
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
ok "session: one check for the report and the schedule, nothing looks for /u: on the command line of FreeRDP any more" 'grep -qF "SU=\$(otr_session) && INS=1" $OTR/report.sh &&
  grep -qxF "in_session(){ otr_session >/dev/null; }" $S/schedule.sh && ! grep -rnE "\^/u:|#\^/u:#" $OTR --include=*.sh'
rm -f $OTR_LIB/jobs-state $OTR_LIB/jobs-last; : > $OTR_EVENTS
printf '#@j1 Riavvio\nj1|%s|once||restart|*|0|\nj2|%s|once||poweroff|other-device|0|\n' "$PAST" "$PAST" > $JF; sched
ok "jobs: a restart for all runs at its time (after the 60 s warning, nobody there to see it); one for another device does not" 'grep -qx "reboot" $S/systemctl.log &&
  ! grep -q poweroff $S/systemctl.log && grep -q "^j1=done@" $OTR_LIB/jobs-last && grep -q "job j1 (restart): done" $OTR_EVENTS'
sched
ok "jobs: a job done is not done again" '[ ! -s $S/systemctl.log ]'
sess_on
printf 'j3|%s|daily||restart|%s|0|\n' "$PASTHM" "$ME" > $JF; sched
ok "jobs: with a remote session open a restart waits for it to end, said in the report" '[ ! -s $S/systemctl.log ] && grep -q "^j3=waiting@" $OTR_LIB/jobs-last && grep -q "job j3 (restart): waiting, remote session open" $OTR_EVENTS'
printf 'j4|%s|daily||restart|%s|1|\n' "$PASTHM" "$ME" > $JF; sched
ok "jobs: forced, a restart goes also with a session open (after the warning the user can cancel)" 'grep -qx "reboot" $S/systemctl.log && grep -q "^j4=done@" $OTR_LIB/jobs-last'
sess_off
printf 'j3|%s|daily||restart|%s|0|\n' "$PASTHM" "$ME" > $JF; sched
ok "jobs: the session ended, the restart that waited runs" 'grep -qx "reboot" $S/systemctl.log && grep -q "^j3=done@" $OTR_LIB/jobs-last'
echo shop > $OTR_LIB/central-group-name
printf 'j5|%s|weekly|%s|update|g:SHOP|0|\nj6|%s|weekly|%s|poweroff|g:shop|0|\n' "$PASTHM" "$(date -d '-1 min' +%u)" "$PASTHM" "$(date -d '+1 day' +%u)" > $JF; sched
ok "jobs: a group by its name (any case), on its days only; an update job asks now, past the window and the 3 hours; the results of jobs gone from the file dropped" 'grep -q "start --no-block openthinrdp-report.service" $S/systemctl.log &&
  ! grep -q poweroff $S/systemctl.log && [ -f /run/openthinrdp-update-now ] && grep -q "^j5=done@" $OTR_LIB/jobs-last && ! grep -q "^j[34]=" $OTR_LIB/jobs-last'
rm -f $OTR_LIB/central-group-name /run/openthinrdp-update-now
printf 'j7|%s|once||restart|*|0|\n' "$(date -d '-4 hours' '+%Y-%m-%d %H:%M')" > $JF; sched
ok "jobs: past the 3 hours a job that never started is not run" '[ ! -s $S/systemctl.log ] && ! grep -q "^j7=" $OTR_LIB/jobs-last'
printf 'bad;id|%s|once||restart|*|0|\nj8|%s|once||format-disk|*|0|\n' "$PAST" "$PAST" > $JF; sched
ok "jobs: a line with a wrong name or an action it does not know is ignored" '[ ! -s $S/systemctl.log ] || { cat $S/systemctl.log; false; }'
rm -f $JF $OTR_LIB/jobs-state $OTR_LIB/jobs-last
# --- switched on outside the hours, schedule.sh section 3. The time since the start, the screen and the
# answer to the warning are fakes: /tmp/sched/uptime, xorg (0 = running), askrc (1 = Cancel, 70 = no answer)
sed -i 's|/proc/uptime|/tmp/sched/uptime|g; s|touch \$BF; sleep 10$|touch $BF|' $S/schedule.sh
printf '#!/bin/bash\n[ "$1 $2" = "-x Xorg" ] && exit "$(cat /tmp/sched/xorg)"; exec /usr/bin/pgrep "$@"\n' > $S/bin/pgrep
printf '#!/bin/bash\n[ "$1" = kiosk ] && exit 0; exec /usr/bin/id "$@"\n' > $S/bin/id
printf '#!/bin/bash\necho "$*" >> /tmp/sched/ask.log; exit "$(cat /tmp/sched/askrc)"\n' > $S/bin/runuser; chmod +x $S/bin/*
hm(){ date -d "$1" +%H:%M; }
# $1 $2 = POWER_ON_TIME POWER_OFF_TIME, $3 = seconds since the start, $4 = screen (0 = on), $5 = answer
back(){ sed -i '/^POWER_\(ON\|OFF\)_TIME=/d' $OTR_CONF; printf 'POWER_ON_TIME=%s\nPOWER_OFF_TIME=%s\n' "$1" "$2" >> $OTR_CONF
  echo "$3.00 1.00" > $S/uptime; echo "$4" > $S/xorg; echo "${5:-70}" > $S/askrc; rm -f /run/openthinrdp-schedule-boot $S/ask.log; : > $OTR_EVENTS; sched; }
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 0
ok "outside the hours: a device started 2 minutes ago outside its hours warns (with Cancel) and switches off, the alarm set before" 'grep -qx poweroff $S/systemctl.log &&
  grep -q "Cancel:1" $S/ask.log && grep -q "switched on outside the hours (.*): switched off, on again" $OTR_EVENTS && [ -f /run/openthinrdp-schedule-boot ]'
rm -f $S/ask.log; sched
ok "outside the hours: once per start" '[ ! -s $S/systemctl.log ] && [ ! -s $S/ask.log ]'
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 0 1
ok "outside the hours: Cancel keeps it on (switched on by hand)" '! grep -q poweroff $S/systemctl.log 2>/dev/null && grep -q "kept on by the user" $OTR_EVENTS'
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 1
ok "outside the hours: no screen yet, it waits for it (nothing done, asked again at the next minute)" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -f /run/openthinrdp-schedule-boot ]'
back "$(hm '+2 hours')" "$(hm '+3 hours')" 1000 0
ok "outside the hours: not after 15 minutes from the start" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -s $S/ask.log ] && [ -f /run/openthinrdp-schedule-boot ]'
back "$(hm '-1 hour')" "$(hm '+1 hour')" 120 0
ok "outside the hours: started inside its hours, nothing" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -s $S/ask.log ]'
back "$(hm '-3 hours')" "$(hm '-6 minutes')" 600 0
ok "outside the hours: started inside the hours and still on after them, section 3 leaves it to the scheduled power off" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -s $S/ask.log ]'
back "$(hm '+2 hours')" "$(hm '+2 hours')" 120 0
ok "outside the hours: the same time to switch on and off, nothing" '! grep -q poweroff $S/systemctl.log 2>/dev/null'
sess_on
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 0
ok "outside the hours: a remote session open, it stays on" '! grep -q poweroff $S/systemctl.log 2>/dev/null && grep -q "a session is open, it stays on" $OTR_EVENTS'
sess_off
ok "outside the hours: the hours over midnight (on 22:00, off 06:00)" '( ON=22:00; OFFT=06:00; DAYS=1234567; eval "$(sed -n "/^in_hours(){/,/; fi; }$/p" $S/schedule.sh)"; in_hours $(date -d "today 23:00" +%s) &&
  in_hours $(date -d "today 05:59" +%s) && ! in_hours $(date -d "today 06:00" +%s) && ! in_hours $(date -d "today 12:00" +%s) && DAYS=1 && in_hours $(date -d "next monday 23:00" +%s) &&
  in_hours $(date -d "next tuesday 03:00" +%s) && ! in_hours $(date -d "next tuesday 23:00" +%s) )'
ok "scheduled power off: its warning is the question of the jobs (ui.py ask over everything), no yad window of its own" '! grep -qw yad $S/schedule.sh &&
  grep -qF "ask --heading=\"\$(printf \"\$L_SCHED_TITLE\" \"\$OFFT\")\" --text=\"\$L_SCHED_TEXT\" --button=\"\$L_CANCEL:1\" --timeout=60; RC=\$?" $S/schedule.sh'
ok "outside the hours: the question at the top as high as its text (the width of a wrapped text is its minimum too)" 'grep -q "def fixed(l, text, chars): l.set_width_chars(min(chars, max(len(s) for s in text.split(" $OTR/ui.py &&
  grep -q "tx = fixed(label(TX" $OTR/ui.py'
sed -i '/^POWER_\(ON\|OFF\)_TIME=/d' $OTR_CONF; rm -f /run/openthinrdp-schedule-boot; : > $OTR_EVENTS
rm -rf $S
ok "jobs: copied from the folder only signed as the settings, removed with the file only when signing is off" 'grep -qF "elif [ -n \"\$JF\" ] && ! signed_ok \"\$JF\" config/jobs.conf; then unsigned config/jobs.conf" $OTR/lib/report-settings.sh &&
  grep -qF "JF=\$(take config/jobs.conf) || JF=keep" $OTR/lib/report-settings.sh && grep -qF "elif ! gone_keep config/jobs.conf; then rm -f \"\$OTR_LIB/jobs.conf\"; fi" $OTR/lib/report-settings.sh'
# --- the hours of the updates (UPDATE_HOURS), the report for the inventory and the peripherals, the sign-in times
ok "UPDATE_HOURS: from-to hours or empty" 'printf "UPDATE_HOURS=2-5\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_HOURS=2-5" && printf "UPDATE_HOURS=02:00\n" > "$T" && ! $OTR/save-config.sh "$T" --print >/dev/null 2>&1'
ok "UPDATE_HOURS: outside the hours a managed device keeps the update downloaded for later; an update job installs at once" 'grep -q "installs between \$a:00 and \$b:00 (UPDATE_HOURS)" $OTR/auto-update.sh &&
  grep -q "find /run/openthinrdp-update-now -mmin -60" $OTR/auto-update.sh'
reportrun
ok "report: what a Dell does when the power comes back (FW_AC_RECOVERY), read through dell-wmi-sysman, the module loaded only on a Dell" '( D=$(mktemp -d); mkdir -p $D/dmi; M=$D/mod; L=$(sed -n "/^  F=\/sys\/class\/firmware-attributes/,/FW_AC_RECOVERY=/p" $OTR/lib/report-status.sh | sed "s#/sys/class/firmware-attributes/dell-wmi-sysman/attributes#$D/attr#; s#/sys/class/dmi/id/sys_vendor#$D/dmi/vendor#"); [ -n "$L" ] || exit 1
  modprobe(){ echo "$*" >> $M; }; echo "Dell Inc." > $D/dmi/vendor; [ -z "$(eval "$L")" ] && [ "$(cat $M)" = "-q dell-wmi-sysman" ] || exit 1
  mkdir -p $D/attr/AcPwrRcvry; echo Off > $D/attr/AcPwrRcvry/current_value; rm -f $M; [ "$(eval "$L")" = FW_AC_RECOVERY=Off ] && [ ! -e $M ] || exit 1
  echo "Other" > $D/dmi/vendor; rm -rf $D/attr; rm -f $M; [ -z "$(eval "$L")" ] && [ ! -e $M ] )'
ok "report: model, serial number and BIOS for the inventory, the peripherals by kind, the jobs" 'grep -q "^HW_MODEL=" /run/openthinrdp-status.txt &&
  grep -q "^HW_SERIAL=" /run/openthinrdp-status.txt && grep -q "^BIOS=" /run/openthinrdp-status.txt && grep -q "^PERIPHERALS=" /run/openthinrdp-status.txt &&
  grep -q "^JOBS=" /run/openthinrdp-status.txt'
ok "kiosk: the sign-in in its phases and the quality of the session, in events the manager reads" 'grep -q "ev \"sign-in of \$U: \$(tenths \$((t3 - t0))) s (broker \$(tenths \$((t1 - t0))) s, VM \$(tenths \$((t2 - t1))) s, Windows \$(tenths \$((t3 - t2))) s)" $KSH &&
  grep -q "^  quality_event \"\$U\"" $KSH'
ok "kiosk: the quality event from the samples (latency in tenths of a ms, kbit/s over the session), none for a short session" '( kload; : > $OTR_EVENTS; echo "8 200 90 1000 3001000 9000 400" > $OTR_KRUN/kiosk.quality; quality_event alice; echo "2 20 10 0 0 0 10" > $OTR_KRUN/kiosk.quality; quality_event bob; [ "$(grep -c "session quality" $OTR_EVENTS)" = 1 ] &&
  grep -q "session quality of alice: latency 2.5 ms (max 9.0 ms), 60 kbit/s average (peak 9000 kbit/s), 6 min" $OTR_EVENTS && [ ! -f $OTR_KRUN/kiosk.quality ] )'
# the samples as the watch of the session takes them by the shell: the latency of ss in tenths of a ms, the
# time in tenths of a second whatever the decimal separator of the locale, the bytes in of the adapters
ok "kiosk: latency and clock of the samples read by the shell: ms10 rounds as awk did, t10 and tms with any separator" '( kload; ms10 a 12.345; ms10 b 0.04; ms10 c 7; ms10 d 3.25; ms10 e x; ms10 f ""; [ "$a $b $c $d $e $f" = "123 0 70 33 0 0" ] &&
  unset EPOCHREALTIME && EPOCHREALTIME=1700000000,123456 && t10 t && tms m && [ "$t" = 17000000001 ] && [ "$m" = 1700000000123 ] && EPOCHREALTIME=1700000000.987654 && t10 t && [ "$t" = 17000000009 ] )'
ok "kiosk: the bytes in of the adapters without lo, read by the shell" '( kload; sm(){ awk -F"[: ]+" "NR > 2 && \$2 != \"lo\" {s += \$3} END {print s + 0}" /proc/net/dev; }; e1=$(sm); rx_bytesv v; e2=$(sm); [ "$v" -ge "$e1" ] && [ "$v" -le "$e2" ] )'
# --- parts installed only where they are used
ok "browser: only with a web button or a kiosk page in the settings" '! web_used && printf "WEB_BUTTON=browser\nWEB_URL=https://example.com\n" > "$T" && $OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  web_used; r=$?; printf "WEB_BUTTON=none\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; [ $r = 0 ] && ! web_used'
ok "need.sh: only the parts it knows, none of them in the package list of the image" '$OTR/need.sh foo 2>/dev/null; [ $? = 2 ] && ! grep -qx -E "pcscd|bluez|openvpn|wireguard-tools|chromium" /src/image/lb/packages.list'
# --- the cable in and no address yet: the sign-in waits, it does not say to check the cable
NS=/tmp/netsys; rm -rf $NS; mkdir -p $NS/lo $NS/enp1s0 $NS/wlan0; WIFIV=off
ns(){ ( . $OTR/lib/netif.sh; NETSYS=$NS; cfg(){ [ "$1" = WIFI ] && echo "$WIFIV"; }; net_state ); }
echo 1 > $NS/enp1s0/carrier
ok "network: the cable in and no address yet = cable (the address is on its way)" '[ "$(ns)" = cable ]'
echo 0 > $NS/enp1s0/carrier
ok "network: no cable and Wi-Fi off = none (check the cable)" '[ "$(ns)" = none ]'
WIFIV=on
ok "network: no cable, Wi-Fi on and an adapter for it = wifi (connecting)" '[ "$(ns)" = wifi ]'
rm -rf $NS/wlan0
ok "network: Wi-Fi on but no adapter = none" '[ "$(ns)" = none ]'
rm -rf $NS
ok "kiosk: with the cable in it waits for the address up to 2 minutes on one screen with Cancel, the attempts not spent" 'grep -q "if \[ \"\$ns\" != none \]; then" $KSH &&
  grep -q "\[ \$n -lt 120 \] && ! net_ok; do" $KSH && grep -q "att=\$((att-1)); return 10" $KSH && grep -q "ui message --progress --icon=busy --heading=\"\$(plain \"\$L_P_NETWAIT_T\")\"" $KSH'
ok "kiosk: still no address after the wait, the message says the cable is fine (noaddr), the cable only without cable" 'grep -qF "noaddr) t=\"\$L_T_NOADDR" $KSH &&
  grep -qF "if [ \"\$LAST_ERR\" = net ]; then printf -v t \"\$L_P_NONET\" \"\$att\" \"\$max\"; else printf -v t \"\$L_P_NOADDR\" \"\$att\" \"\$max\"; fi" $KSH && grep -qF "IPC=\$L_NO_ADDR" $KSH'
ok "kiosk: a default route on an adapter with its link down (dhcpcd persistent, linkdown) is no network" '( nf; AD="2: eth0    inet 10.0.0.5/24 brd 10.0.0.255 scope global eth0"; RT="default via 10.0.0.1 dev eth0 proto dhcp linkdown"; ! net_ok &&
  RT=$(printf "%s\n" "default via 10.0.0.1 dev eth0 linkdown" "default via 192.168.1.1 dev wlan0") && net_ok && AD="" && ! net_ok && AD="2: eth0    inet 10.0.0.5/24 scope global eth0" && RT="" &&
  ! net_ok )'
# --- the sign-in screen first on a device without a management folder
ok "start: no wait for the network or the update source in front of the sign-in screen, the first start included" '! grep -q "openthinrdp-update-checked" $KSH $OTR/auto-update.sh && ! grep -q "first_update" $KSH $OTR/kiosk.sh'
# the sign-in screen closed to be drawn again (an offer, new settings or pictures, a monitor woken up): only after 10 s
# without input, never under somebody typing; during a connection or a session nothing is closed
FC=$(mktemp -d)
ok "kiosk: the sign-in screen is closed to be drawn again only after 10 s without input, never during a session" '( kload; INSESSION=$FC/ins; pkill(){ echo "pkill $*" >> $FC/pk; }; xprintidle(){ echo 3000; }; ! form_close &&
  [ ! -e $FC/pk ] && xprintidle(){ echo 12000; } && form_close && [ "$(cat $FC/pk)" = "pkill -u $UID -f -- --class=OtrLogin" ] && rm $FC/pk && : > $INSESSION && form_close && [ ! -e $FC/pk ] )'
rm -rf $FC
ok "start: the sign-in screen ready event only within 10 minutes of power on" 'grep -qF "[ \"\$up\" -lt 600 ] && ev \"sign-in screen ready \$up s after power on\"" $KSH'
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
ok "kiosk: the dialog and the Wi-Fi page save with --heal (only they), after Save the NOTE lines are shown; the Wi-Fi line of the settings uses /usr/sbin/iw (not in the kiosk path)" '( kload; sudo(){ [ "$1" = -n ] &&
  shift; echo "$*" > /tmp/sk.args; cat "$2" > /tmp/sk.in; echo "NOTE: kept"; return 3; }; settings_load(){ :; }; ! save_keys "A=1" "B=x y" && [ "$SAVE_MSG" = "NOTE: kept" ] &&
  grep -qx "$OTR/save-config.sh $OTR_KRUN/kiosk.save.[A-Za-z0-9]* --heal" /tmp/sk.args && [ "$(cat /tmp/sk.in)" = "$(printf "A=1\nB=x y")" ] && [ -z "$(ls $OTR_KRUN/kiosk.save.* 2>/dev/null)" ] ) &&
  grep -q "save-config.sh\" \"\$f\" --heal 2>&1" $OTR/wifi.sh && ! grep -q -- "--heal" $OTR/central-apply.sh $OTR/boot.sh && grep -qF "[[ \$l == \"NOTE: \"* ]] && note+=" $KSH &&
  grep -q "elif iwl=\$(/usr/sbin/iw dev" $KSH && ! grep -qE "[ (]iw dev" $KSH'
# up() of wifi.sh with the lock of the script (fd 9) open: neither the scope nor the plain ifup may inherit it. The scope
# is made to fail, so both run
UPB=$(mktemp -d); exec 9>$UPB/lock
printf '#!/bin/sh\n[ -e /proc/$$/fd/9 ] && echo "scope open" >> %s/fds || echo "scope closed" >> %s/fds\nexit 1\n' $UPB $UPB > $UPB/systemd-run
printf '#!/bin/sh\n[ -e /proc/$$/fd/9 ] && echo "ifup open" >> %s/fds || echo "ifup closed" >> %s/fds\n' $UPB $UPB > $UPB/ifup
chmod +x $UPB/systemd-run $UPB/ifup
( eval "$(grep '^up(){' $OTR/wifi.sh)"; WL=wlan0; PATH=$UPB:$PATH up ); exec 9>&-
up_fds=$(paste -sd, $UPB/fds); rm -rf $UPB
ok "Wi-Fi page: wpa_supplicant and the DHCP client started without its lock (it said busy at every later try until a restart)" '[ "$up_fds" = "scope closed,ifup closed" ]'
ok "Wi-Fi page: the settings checked (save-config --print) before the Wi-Fi of now is stopped" 'a=$(grep -n "save-config.sh\" \"\$f\" --print --heal" $OTR/wifi.sh | cut -d: -f1); b=$(grep -n "echo \"step stop\"" $OTR/wifi.sh | cut -d: -f1); [ -n "$a" ] &&
  [ -n "$b" ] && [ "$a" -lt "$b" ]'
# --- the first start of a new device: the network first, the settings of the site, the hardware test in the background
ok "kiosk: first start = the hardware test in the background, then the network, then the settings; the anonymous data not asked, said in the corner" 'grep -q "^  first_hardware_test$" $OTR/kiosk.sh &&
  grep -q "^  first_network$" $OTR/kiosk.sh && a=$(grep -n "^  first_network$" $OTR/kiosk.sh | cut -d: -f1) && b=$(grep -n "^  first_start$" $OTR/kiosk.sh | cut -d: -f1) && [ "$a" -lt "$b" ] &&
  ! grep -q "L_STATS_ASK" $KSH && grep -q "corner --icon=info" $KSH'
ok "kiosk: the Wi-Fi page of the settings opens the settings again after it" 'grep -q "13) PIN_UNTIL=.*wifi_page; return 100 ;;" $KSH && grep -q "pin_ok && wifi_page; PIN_UNTIL=0" $KSH'
# --- the live system from a USB stick
ok "kiosk: a live stick ends a session as an installed device, and power off writes to the stick with a message first" '! grep -q "BOPT" $KSH && sed -n "/^power_off(){/,/^}/p" $KSH | grep -q "L_LIVE_SAVING" && grep -q "live_unsaved && KTXT=" $KSH'
ok "kiosk: a stick that cannot keep the settings (Ventoy, CD, no room) is told on the sign-in screen; installed never" '( otr_installed(){ false; }; mkdir -p /run/live/medium; echo "not a live stick" > /run/openthinrdp-persist; live_unsaved &&
  echo on > /run/openthinrdp-persist && ! live_unsaved && echo "no room" > /run/openthinrdp-persist && live_unsaved && otr_installed(){ true; } &&
  ! live_unsaved ); r=$?; rm -rf /run/live /run/openthinrdp-persist; [ $r = 0 ]'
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
ok "logo: the boot splash, the ISO menu and the update follow the same choice; the card never next to a site picture" 'grep -q "IMG_SPLASH=\$(otr_image_splash \"\$(img_cfg BG_TOP)\" \"\$(img_cfg BG_BOTTOM)\")" $OTR/branding.sh &&
  grep -q "\[ -f \$S/splash.png \] || cp \$B/image/branding/splash-card.png" /src/image/lb/inside.sh &&
  grep -q "otr_image_splash \"\$(get BG_TOP)\" \"\$(get BG_BOTTOM)\"" /src/image/lb/inside.sh /src/image/rpi/customize.sh &&
  grep -q "if cmp -s project-branding/splash.png \$OTR/branding/splash.png; then must install -m644 project-branding/splash-card.png" /src/management/publish/install.sh &&
  grep -q "image/branding/splash-card.png \"\$STAGE/project-branding/\"" /src/management/publish/make-update.sh'
ok "screens: on light background colours dark text and icons, by the same rule as the logo; white icon on the red network pill" 'python3 - <<"PY"
import re
s = open("/opt/openthinrdp/ui.py").read()
assert "s // n > 127500" in s and "LIGHT = light_bg()" in s and "FG = (0.06, 0.09, 0.16) if LIGHT else (1, 1, 1)" in s
assert ".clock { color: #0f172a; }" in s and "nic.st[\"color\"] = (1, 1, 1) if down else FG".replace("\"", chr(39)) in s
assert "def icon(kind, size=22, color=None" in s and "def net_icon(kind=" in s and "if color is None: color = FG" in s
c = open("/opt/openthinrdp/lib/common.sh").read(); assert "-gt 127500 ]" in c
PY'
# --- the device file must not freeze site.conf and the defaults; unknown choices; interfaces
: > $OTR_CONF; printf 'SHUTDOWN_SECS=10\nDEFAULT_USER=dora\nANON_STATS=full\nTRANSPORT=auto\n' > "$T"
ok "settings: a value equal to what the device inherits is not written into the device file (site.conf and the defaults keep counting); ANON_STATS always" '$OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  grep -qx "DEFAULT_USER=dora" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && ! grep -q "^TRANSPORT=" $OTR_CONF && grep -qx "ANON_STATS=full" $OTR_CONF'
printf 'SHUTDOWN_SECS=30\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=10\n' > "$T"
ok "settings: a key of the device file set back to the inherited value is dropped from it (it follows site.conf and the defaults again)" '$OTR/save-config.sh "$T" >/dev/null 2>&1 &&
  ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
: > $OTR_CONF
# (the screens are ui.py only: no yad dialog, no combo/unlabel helpers)
ok "screens: a value a choice list does not know stays selected as it is (ui.py), never the first item; no yad dialog helpers left" 'grep -A3 "if not w.set_active_id(val):" $OTR/ui.py | grep -q "w.append(val, val)" &&
  ! grep -qE "^(combo|unlabel)\(\)" $KSH'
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
# (the options themselves: the connect tests above, /tmp/frdp.cam and /tmp/frdp.none)
ok "kiosk: closed with the key = a disconnect (0, end page, no reconnection); flags left by an earlier attempt count for nothing" '[ "$(sess_case userclose 0)" = "0 1" ] &&
  grep -q "closed on the device with the key" $OTR_EVENTS && sess_case "" 0 "userclose disconnect" > /dev/null && ! grep -q "closed on the device\|disconnected from the manager" $OTR_EVENTS'
for l in en de fr it nl; do ok "language $l: the texts of the session bar and of the close key" '( otr_lang_load $OTR/lang/'$l'.txt; [ -n "$L_F_SESSIONBAR" ] && [ -n "$L_H_SESSIONBAR" ] && [ -n "$L_F_CLOSEKEY" ] && [ -n "$L_H_CLOSEKEY" ] && [ -n "$L_BAD_CLOSEKEY" ] )'; done
ok "kiosk: Ctrl+Alt+Enter does not take the session out of full screen (-toggle-fullscreen; RDP_EXTRA=+toggle-fullscreen gives it back)" 'grep -q " /f -toggle-fullscreen /smartcard " $KSH && grep -q "\"\${extra\[@\]}\"" $KSH'
ok "kiosk: a minimized session is brought back also without the session bar (only once the desktop is up)" '( kload; xdotool(){ if [ "$1" = search ]; then echo "11 12"; else echo "$*" >> /tmp/sw.xd; fi; }; xprop(){ [ "$2" = 11 ] && echo "WM_STATE(WM_STATE) = window state: Iconic" || echo "WM_STATE(WM_STATE) = window state: Normal"; }
  rm -f /tmp/sw.xd; fp=1; s3=0; sw_unminimize; [ ! -e /tmp/sw.xd ] || exit 1; s3=1; sw_unminimize; [ "$(cat /tmp/sw.xd)" = "windowactivate 11" ] )'
ok "kiosk: the error names the computer of this connection (the one chosen in the list), with words for a broker and a PC" 'grep -qF "printf -v t \"\$L_T_DNS\" \"\${CONN:-\$b}\"" $KSH &&
  ( otr_lang_load $OTR/lang/en.txt $OTR/lang/it.txt; [[ $L_T_DNS != *broker* ]] && [[ $L_E_DNS != *Broker* ]] )'
# --- more Wi-Fi networks (the main one, three more of the settings, up to 10 of the device itself)
WC=/etc/wpa_supplicant/openthinrdp-wifi.conf; rm -f $WC /etc/openthinrdp/wifi-known; : > $OTR_CONF
wf(){ ( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; "$@" ); }
ok "Wi-Fi: a network name to hex and back, spaces and accents included" '[ "$(wf wifi_unhex "$(wf wifi_hex "Caffè Wi-Fi 5G")")" = "Caffè Wi-Fi 5G" ] && [ "$(wf wifi_hex AB)" = 4142 ]'
K1=$(printf 'a%.0s' $(seq 64)); K2=$(printf 'b%.0s' $(seq 64)); K3=$(printf 'c%.0s' $(seq 64))
wf wifi_known_add "Home" "$K1"; wf wifi_known_add "Phone hotspot" "$K2"; wf wifi_known_add "Home" "$K3"
ok "Wi-Fi: the device's own networks, the last joined first, a name once (its new key)" '[ "$(wf wifi_known_names | paste -sd "|")" = "Home|Phone hotspot" ] &&
  wf wifi_known | head -1 | grep -q "	$K3$" && [ "$(stat -c %a /etc/openthinrdp/wifi-known)" = 600 ]'
for i in $(seq 1 12); do wf wifi_known_add "Net $i" "$K1"; done
ok "Wi-Fi: at most 10 networks of the device, the oldest dropped" '[ "$(wf wifi_known | grep -c .)" = 10 ] && wf wifi_known_names | head -1 | grep -qx "Net 12" && ! wf wifi_known_names | grep -qx Home'
for i in $(seq 1 12); do wf wifi_known_forget "Net $i"; done
ok "Wi-Fi: forgetting the last one removes the secret" '[ -z "$(wf wifi_known)" ] && [ ! -e /etc/openthinrdp/wifi-known ]'
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\nWIFI_SSID_2=Office B\n' > $OTR_CONF
( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; declare -A WIFI_NEWKEY=([2]=$K2); wifi_known_add "Home" "$K3"; wifi_known_add "Office" "$K1"; wifi_conf_update "$K1" )
ok "Wi-Fi: the file has the main network, the other one of the settings, the device's own; a name only once" '[ "$(grep -c "^network={" $WC)" = 3 ] && grep -q "ssid=\"Office\"" $WC &&
  grep -q "ssid=$(wf wifi_hex "Office B")" $WC && grep -q "ssid=$(wf wifi_hex Home)" $WC && grep -q "psk=$K3" $WC'
ok "Wi-Fi: the key of each network found by its name, in clear or in hex" '[ "$(wf wifi_saved_psk Office)" = "$K1" ] && [ "$(wf wifi_saved_psk "Office B")" = "$K2" ] && [ "$(wf wifi_saved_psk Home)" = "$K3" ] && [ -z "$(wf wifi_saved_psk Nowhere)" ]'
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
ok "wifi.sh known: the main network, the other ones of the settings, the device's own" '[ "$(bash $OTR/wifi.sh known | paste -sd "|")" = "$(printf "main\tOffice|extra\tOffice B|personal\tOffice|personal\tHome")" ]'
ok "wifi.sh forget: only a network of the device; the others say so" '[ "$(printf "Office B\n" | bash $OTR/wifi.sh forget)" = "result notpersonal" ] &&
  [ "$(printf "Home\n" | bash $OTR/wifi.sh forget)" = "result forgotten" ] && ! wf wifi_known_names | grep -qx Home && ! grep -q "ssid=$(wf wifi_hex Home)" $WC'
rm -f /etc/openthinrdp/wifi-known; ( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; wifi_known_add "Home" "$K3" )
rm -f $WC; printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\n' > $OTR_CONF; wf wifi_conf_update ""
ok "Wi-Fi: the main network set but its key not readable: the file left as it is; written when the device's networks change" '[ ! -e $WC ] &&
  ( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; WIFI_FORCE=1 wifi_conf_update "" ) && grep -q "ssid=$(wf wifi_hex Home)" $WC && ! grep -q "ssid=\"Office\"" $WC'
ok "wifi.sh connect: with a main network another one is added to the device (result added), one of the settings gets its key again" 'grep -q "mode=personal slot=\"\"" $OTR/wifi.sh &&
  grep -q "wifi_known_add \"\$SSID\" \"\$key\"; WIFI_FORCE=1 wifi_conf_update \"\"" $OTR/wifi.sh && grep -q "printf .WIFI_PSK_%s=%s\\\\n. \"\$slot\" \"\$PSK\"" $OTR/wifi.sh &&
  grep -q "ok=ok; \[ \$mode = personal \] && ok=added" $OTR/wifi.sh'
ok "Wi-Fi page: saved networks marked (also when not around), Forget only for the device's own, the added one said" 'python3 - <<"PY"
s = open("/opt/openthinrdp/ui.py").read()
for x in ("WIFI + [\"known\"]", "WIFI + [\"forget\"]", "\"away\": True", "t(\"known_\" + k)", "== \"personal\")", "t(\"added\", s,"):
    assert x.replace("\"", chr(39)) in s, x
PY'
for l in en de fr it nl; do ok "language $l: the texts of the saved Wi-Fi networks" '( otr_lang_load $OTR/lang/'$l'.txt; for v in L_WP_ADDED L_WP_FORGET L_WP_FORGOTTEN L_WP_AWAY L_WP_KNOWN_MAIN L_WP_KNOWN_EXTRA L_WP_KNOWN_PERSONAL; do [ -n "${!v}" ] || exit 1; done )'; done
ok "report and anonymous data: the networks by name in the status, by number only in the anonymous data" 'grep -q "echo \"WIFI_NETWORKS=" $OTR/lib/report-status.sh && grep -q "p \$e wifi_networks" $OTR/stats.sh'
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
ok "kiosk: Connect after the session ended asks the password again, the name filled in; the remembered password connects" 'grep -qF "remember.sh\" get 2>/dev/null)\" = \"\$U\"" $KSH &&
  grep -qF "NEXTU=\$U; P=\"\"; OUT=\"\"; break" $KSH && grep -qF -- "--user=\"\${NEXTU:-\$DEF}\"" $KSH'
ok "power: the kiosk switches off and restarts through sudo (no polkit in the image: Access denied), these two commands only; a refusal is written in the events" 'grep -qF "sudo -n /usr/bin/systemctl \$act" $KSH &&
  grep -qF ", /usr/bin/systemctl poweroff \"\", /usr/bin/systemctl reboot \"\"" /src/rootfs/etc/sudoers.d/openthinrdp && ! grep -qE "systemctl( \*|\$|,)" /src/rootfs/etc/sudoers.d/openthinrdp &&
  grep -q "|| ev \"\$act refused" $KSH'
ok "kiosk: USB sound first in WirePlumber, the old fixed card gone from the devices; a webcam plugged in during the session reopens it, said first" 'W=/src/rootfs/etc/wireplumber/wireplumber.conf.d/91-openthinrdp-usb-first.conf; grep -q "node.name = \"~alsa_output.usb-" $W &&
  grep -q "node.name = \"~alsa_input.usb-" $W && [ "$(grep -A9 "alsa_input.usb-" $W | grep -oE "priority.session = [0-9]+")" = "priority.session = 4000" ] &&
  [ "$(grep -A9 "alsa_output.usb-" $W | grep -oE "priority.session = [0-9]+" | head -1)" = "priority.session = 3000" ] && [ ! -e /src/rootfs/etc/alsa/conf.d/60-openthinrdp-card.conf ] &&
  grep -q "^rm -f /etc/alsa/conf.d/60-openthinrdp-card.conf" /src/management/publish/install.sh && grep -q "usb_cam_sigv a" $OTR/lib/kiosk-session.sh &&
  grep -q "toast --timeout=8 --text=\"\$L_CAM_RECONNECT\"" $OTR/lib/kiosk-session.sh && ( for l in /src/translations/*.txt; do grep -q "^CAM_RECONNECT = " $l || exit 1; done )'
ok "remote screen: a blue frame on every screen while it is on, clicks going through; the notice can be hidden, the frame stays; both again after X restarts" 'grep -q "f = Gtk.Window(type=Gtk.WindowType.POPUP)" $OTR/ui.py &&
  grep -q "input_shape_combine_region(cairo.Region())" $OTR/ui.py && grep -q "get_n_monitors" $OTR/ui.py && grep -q "lambda _b: win.hide()" $OTR/ui.py &&
  grep -q -- "--t-hide=\"\$L_REMOTE_HIDE\"" $OTR/remote-screen.sh && grep -q "while \[ -f \"\$ON\" \]; do" $OTR/remote-screen.sh && ( for l in /src/translations/*.txt; do grep -q "^REMOTE_HIDE = " $l ||
  exit 1; done )'
# system files owned by the kiosk account (ISOs built from a copied cache): the build of the image refuses such
# files, so no device gets them
id kiosk >/dev/null 2>&1 || useradd -M kiosk
mkdir -p /home/kiosk; chown kiosk: /home/kiosk
ok "fix-owners: gone (its work was done by 0.4.3), taken off the devices by the update; the image build still refuses files of a user account" '[ ! -e $OTR/fix-owners.sh ] &&
  grep -q "^rm -f \$OTR/fix-owners.sh " /src/management/publish/install.sh && grep -q "files of the image owned by a user account" /src/image/lb/inside.sh'
# USB_MODE=list: usb_opt with the devices of the machine replaced
(
  kload
  usb_all_ids(){ echo "1111:2222"; }; usb_system_ids(){ :; }; usb_scard_ids(){ :; }; CAMID=""; USBFILTER=",filter:03"
  printf 'USB_MODE=list\nUSB_REDIRECT=AAAA:0001 bbbb:0002\n' > $OTR_CONF; usb_opt > /tmp/usb.list
  printf 'USB_MODE=list\n' > $OTR_CONF; usb_opt > /tmp/usb.empty
  printf 'USB_MODE=all\nUSB_REDIRECT=aaaa:0001\n' > $OTR_CONF; usb_opt > /tmp/usb.all
  : > $OTR_CONF
)
ok "USB_MODE=list: only the listed devices, no auto, no class filter; nothing listed = no USB option; all as before" '[ "$(cat /tmp/usb.list)" = "/usb:id:aaaa:0001#bbbb:0002" ] &&
  [ ! -s /tmp/usb.empty ] && grep -qx "/usb:auto,id:1111:2222#aaaa:0001,filter:03" /tmp/usb.all'
ok "USB_MODE=list: no drives unless USB_LOCAL; saved from list or elenco; offered on the screen" 'grep -qF "DRIVES=(/drive:hotplug,'"'"'*'"'"'); [ \"\$m\" = list ] && [ -z \"\$loc\" ] && DRIVES=()" $KSH &&
  grep -qF "\"\${DRIVES[@]}\"" $KSH && printf "USB_MODE=Elenco\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "USB_MODE=list" && grep -q "USBV=(auto all disks list)" $KSH'
