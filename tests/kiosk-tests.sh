# Tests of the kiosk: brokers, keyboard, the screen of the kiosk, secrets in the TPM, USB devices held until the
# desktop. Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
broker_hosts
# --- the broker that answered is kept, the desktop told from the welcome screen, the failed attempt in words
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
# (read, not run: no systemd as the first process in the container)
# the X server as kiosk.sh starts it, with a stand-in Xorg: what it is given, the signals it gets as xinit gives them
# (SIGUSR1, SIGTTIN and SIGTTOU ignored, SIGPIPE not), its SIGUSR1 to its parent when it takes connections; one that
# never sends it (a wait of 15 s, then xset), one that ends at once (the kiosk ends with it, systemd starts both again)
XS=$(mktemp -d); mkdir -p $XS/bin; printf '#!/bin/sh\necho "$*" > %s/xset.calls\nexit 0\n' $XS > $XS/bin/xset
printf '#!/bin/bash\necho $$ > %s/pid; printf "%%s\\n" "$@" > %s/args; grep "^SigIgn:" /proc/self/status > %s/sigign\n[ "$XUP" = 1 ] && kill -USR1 $PPID\n[ "$XUP" = die ] && exit 3\nexec sleep 30\n' $XS $XS $XS > $XS/Xorg; chmod +x $XS/Xorg $XS/bin/xset
XUP=1 xst; cp $XS/res $XS/res.up; cp $XS/args $XS/args.up; cp $XS/sigign $XS/sigign.up; [ -e $XS/xset.calls ] && cp $XS/xset.calls $XS/xset.up
XUP=die xst; cp $XS/res $XS/res.die; cp $XS/err $XS/err.die
XUP=0 xst; cp $XS/res $XS/res.none
rm -rf $XS
# the key of X is for any name: X does not wait for the rename of a new device
ok "screen of the kiosk: nothing of the old start left in the image (no automatic login, no files in the home folder, no sh)" '[ ! -e /src/rootfs/etc/skel/.xinitrc ] &&
  [ ! -e /src/rootfs/etc/skel/.bash_profile ] && [ ! -e /src/rootfs/etc/skel/.config/openbox/rc.xml ] && [ ! -e /src/rootfs/etc/xdg/openbox/autostart ] &&
  [ ! -e /src/rootfs/etc/systemd/system/getty@tty1.service.d/autologin.conf ] && grep -q "openthinrdp-session.service" $OTR/lib/units.sh'
# the units: one list for the image and for an update (lib/units.sh), so what a new version enables or masks reaches
# every device; systemctl faked, what it is asked written down
mkdir -p /tmp/fakesc && printf '#!/bin/sh\necho "$*" >> /tmp/fakesc/log\n' > /tmp/fakesc/systemctl && chmod +x /tmp/fakesc/systemctl
( PATH=/tmp/fakesc:$PATH; OTR_GENERATOR_DIR=/tmp/fakesc/gen; . $OTR/lib/units.sh; units_set ); r=$?
ok "units: OpenThinRDP's services and the kiosk's screen on, no login on tty1, no sleep, no e2scrub, Debian's updates never masked" '[ $r = 0 ] && L=/tmp/fakesc/log &&
  grep -q "^enable .*openthinrdp-session.service" $L && grep -q "^enable .*openthinrdp-firmware.timer" $L && grep -qx "disable getty@tty1.service" $L &&
  grep -q "^mask sleep.target .*e2scrub_all.timer" $L && grep -qx "unmask apt-daily.timer apt-daily-upgrade.timer" $L'
ok "units: the SSH generator of systemd masked (no vsock lines counted as errors of the kernel)" '[ "$(readlink /tmp/fakesc/gen/systemd-ssh-generator)" = /dev/null ]'
ok "units: the image and an update set the same list" 'grep -qxF ". \$OTR/lib/units.sh; units_set" /src/image/lb/hook.chroot && grep -q "^\. \$OTR/lib/units.sh; units_set " /src/management/publish/install.sh'
# (read, not run: the build of the image needs live-build, root and hours; the ISO is tried by hand before a release)
rm -rf /tmp/fakesc
# otr_session_restart with systemctl, pkill and pgrep stand-ins: the order of what it does
sr(){ ( systemctl(){ echo "systemctl $*" >> /tmp/sr.log; }; pkill(){ echo "pkill $*" >> /tmp/sr.log; }; pgrep(){ return 1; }; : > /tmp/sr.log; otr_session_restart ); cat /tmp/sr.log; }
rm -f /tmp/sr.log
# kiosk-after-session.sh as it is, with pgrep, pkill and systemctl stand-ins (the sign-in screen and X: names in /tmp/af/up; the wait for the session: further down)
AF=/tmp/af; mkdir -p $AF/bin
printf '#!/bin/bash\ncase "$*" in *xfreerdp3*) grep -qx rdp /tmp/af/up ;; *OtrLogin*) grep -qx login /tmp/af/up ;; *Xorg*) grep -qx x /tmp/af/up ;; *) exit 1 ;; esac\n' > $AF/bin/pgrep
printf '#!/bin/bash\nexit 0\n' > $AF/bin/pkill; printf '#!/bin/bash\necho "$*" >> /tmp/af/sc\n' > $AF/bin/systemctl; chmod +x $AF/bin/*
after(){ rm -f $AF/sc $OTR_KRUN/openthinrdp-poweroff-pending; printf '%s\n' "$@" > $AF/up; [ -z "${OFF-}" ] || : > $OTR_KRUN/openthinrdp-poweroff-pending; PATH=$AF/bin:$PATH timeout 20 $OTR/kiosk-after-session.sh >/dev/null 2>&1; }
ok "after an update with a session open: a Shut down from the kiosk of before is respected" 'OFF=1 after x login && [ ! -e $AF/sc ]'
ok "after an update with a session open: X gone with the session is restarted" 'after && grep -qx "start openthinrdp-session.service" $AF/sc'
rm -rf $AF $OTR_KRUN/openthinrdp-poweroff-pending
rm -f /tmp/obl.log
cp /tmp/conf.kb $OTR_CONF
# kbd_set of the kiosk with an X that has the layout set (or keeps us), and the status it gives.
# KBSET only when setxkbmap took it: a layout that failed is tried again at the next sign-in screen
XL=us; setxkbmap(){ [ "$1" = -query ] && { printf 'rules:      evdev\nmodel:      pc105\nlayout:     %s\n' "$XL"; return; }; [ -n "${SXFAIL-}" ] && return 1; XL=$1; }
cp $OTR_CONF /tmp/conf.kx
unset -f setxkbmap; cp /tmp/conf.kx $OTR_CONF
cp /tmp/conf.kx $OTR_CONF
# the language and the keyboard of the first start (region_question), run with a screen that keeps what it is given
# and answers as told; save-config.sh run as the kiosk's sudo runs it
cp $OTR_CONF /tmp/conf.rq; cp $OTR_SITE /tmp/site.rq
cp /tmp/conf.rq $OTR_CONF; cp /tmp/site.rq $OTR_SITE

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
ok "usb-hold: a keyboard or mouse (HID boot protocol) is never switched off, whatever ids are asked; another device is" 'U=/tmp/uh-sys; rm -rf $U; for n in 1-1 1-2; do mkdir -p $U/$n/port-$n $U/$n/$n:1.0; echo 0 > $U/$n/port-$n/disable; ln -s $U/$n/port-$n $U/$n/port; echo 00 > $U/$n/bDeviceClass; done
  echo 1111 > $U/1-1/idVendor; echo aaaa > $U/1-1/idProduct; echo 03 > $U/1-1/1-1:1.0/bInterfaceClass; echo 01 > $U/1-1/1-1:1.0/bInterfaceProtocol
  echo 2222 > $U/1-2/idVendor; echo bbbb > $U/1-2/idProduct; echo 08 > $U/1-2/1-2:1.0/bInterfaceClass
  USB_SYS=$U $OTR/usb-hold.sh hold 1111:aaaa 2222:bbbb; r=$?; k=$(cat $U/1-1/port-1-1/disable); o=$(cat $U/1-2/port-1-2/disable); rm -rf $U /run/openthinrdp-usb-held
  [ $r = 0 ] && [ "$k" = 0 ] && [ "$o" = 1 ]'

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
# (read, not run: no systemd as the first process in the container)
ok "wifi-broadcom.sh: the card given to wl remembered, a start on a kernel without wl said, nothing remembered without the card" '[ "$WBC" = 0000:03:00.0 ] &&
  echo "$WBK" | grep -q "Broadcom card 0000:03:00.0 needs Broadcom.s driver (wl), not built for the kernel" && [ "$WBG" = gone ] &&
  grep -q "^\[ \${#cards\[@\]} -gt 0 \] || { rm -f \"\$WL_CARD\"; exit 0; }" $OTR/wifi-broadcom.sh &&
  [ "$(grep -n "udevadm settle" $OTR/wifi-broadcom.sh | cut -d: -f1)" -gt "$(grep -n "cards+=" $OTR/wifi-broadcom.sh | cut -d: -f1)" ] &&
  ! grep -q SecureBoot- $OTR/wifi-broadcom.sh'
ok "image: wl built for the kernel of the image, then the compiler, headers and DKMS removed again; built again for each kernel of the security updates" 'grep -qx "bash \$OTR/wl-build.sh \"\$K\".*" /src/image/lb/hook.chroot &&
  grep -q "apt_install \"linux-headers-\$k\" broadcom-sta-dkms" $OTR/wl-build.sh && grep -qF "apt_purge_only \"\" \$(comm -13 <(echo \"\$before\") <(dpkg-query" $OTR/wl-build.sh &&
  grep -q "firmware-ti-connectivity" /src/image/lb/hook.chroot &&
  grep -qx "ExecStopPost=-/opt/openthinrdp/wl-build.sh new" /src/rootfs/etc/systemd/system/apt-daily-upgrade.service.d/openthinrdp.conf &&
  grep -q "^\$OTR/wl-build.sh new" /src/management/publish/install.sh && [ "$($OTR/wl-build.sh; echo $?)" != 0 ]'
# (read, not run: the build of the image needs live-build, root and hours; the ISO is tried by hand before a release)
rm -rf $PS
rm -f /tmp/ht.*; HL=$(mktemp -d)
rm -rf $HL /tmp/ht.*
ok "netif: nic_ipv4 of that adapter is an IPv4 with prefix" '[ -z "$RN" ] || [[ $(nic_ipv4 "$RN") =~ ^[0-9]+(\.[0-9]+){3}/[0-9]+$ ]]'
ok "netif: nic_ipv4 of a missing adapter is empty" '[ -z "$(nic_ipv4 nosuchnic0)" ]'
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

# a connection can always be left: Cancel while it connects, a time limit, a stopped FreeRDP, never an empty user
# Cancel on the connecting screen (session_screen, with its screen standing in): the FreeRDP of this attempt killed (a
# child of connect, here a sleep named xfreerdp3), the mark left for session, which goes back to the sign-in (5)
CX=$(mktemp -d); cp /bin/sleep $CX/xfreerdp3
rm -rf $CX
# setsid really leaves no console: a program that opens /dev/tty fails at once instead of waiting
printf 'import os, pty, sys\nsys.exit(os.waitstatus_to_exitcode(pty.spawn(["sh", "-c", "exec 3</dev/tty"])))\n' > /tmp/pty-open.py
ok "setsid: no controlling terminal for the child (setsid is there; with a terminal the same open works)" 'command -v setsid >/dev/null && ! setsid -w sh -c "exec 3</dev/tty" 2>/dev/null && python3 /tmp/pty-open.py >/dev/null 2>&1; r=$?; rm -f /tmp/pty-open.py; [ $r = 0 ]'




# the time zones of the settings dialog: tz_list() of screens/form.py run alone (UTC and every zone of tzdata, sorted)
TZN=$(python3 - "$OTR/screens/form.py" <<'PY'
import ast, os, sys
t = ast.parse(open(sys.argv[1]).read())
f = [n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == 'tz_list'][0]
ns = {}; exec(compile(ast.Module([f], []), sys.argv[1], 'exec'), ns)
z = ns['tz_list']()
need = 300 if os.path.exists('/usr/share/zoneinfo/zone1970.tab') else 1
print('ok' if 'UTC' in z and len(z) >= need and z == sorted(z) else 'bad %d' % len(z))
PY
)
# --- the kiosk block of the audit (settings PIN window, Wake-on-LAN, the wait after a session, the redaction, texts)
# the wait after a session never restarts X while FreeRDP runs (a fake one: a file says it is alive); when it ends the restart is called
t_after_wait(){ ( d=$(mktemp -d); touch $d/alive
  printf '#!/bin/sh\ncase "$*" in *xfreerdp3*) [ -e %s/alive ] ;; *) exit 1 ;; esac\n' $d > $d/pgrep
  printf '#!/bin/sh\nexec /bin/sleep 0.1\n' > $d/sleep; printf '#!/bin/sh\nexit 0\n' > $d/pkill
  printf '#!/bin/sh\necho "$*" >> %s/restart\n' $d > $d/systemctl; chmod +x $d/*; : > $OTR_EVENTS
  PATH=$d:$PATH $OTR/kiosk-after-session.sh & p=$!; /bin/sleep 2
  a=0; [ ! -e $d/restart ] && kill -0 $p 2>/dev/null && a=1
  rm -f $d/alive; wait $p; r=$?
  b=0; [ -e $d/restart ] && b=1; rm -rf $d
  [ $a = 1 ] && [ $r = 0 ] && [ $b = 1 ] ); }
ok "after an update with a session open: the wait never restarts X while the session runs, and restarts it when it ends" 't_after_wait'
# every text of the translations that the code uses as a printf format prints without error in every language (one
# that starts with a dash would be taken for an option)
t_printf_texts(){ ( keys=$(grep -rhoE 'printf( -v [A-Za-z_]+)? "\$L_[A-Za-z0-9_]+"' /src/rootfs | grep -oE 'L_[A-Za-z0-9_]+' | sort -u)
  for f in /src/translations/*.txt; do for k in $keys; do v=$(sed -n "s/^${k#L_} = //p" $f | head -1); [ -n "$v" ] || continue
    [[ $v == -* ]] && { echo "dash: $f $k"; exit 1; }
    e=$(printf "$v" 1 1 1 1 1 1 1 1 2>&1 >/dev/null) ; [ -z "$e" ] || { echo "error: $f $k $e"; exit 1; }
  done; done ); }
ok "texts used as a printf format: none starts with a dash, none prints an error, in all 7 languages" 't_printf_texts'
