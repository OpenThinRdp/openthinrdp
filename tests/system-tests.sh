# Tests of hardening, the kiosk account, settings.schema, a release complete. Sourced by run-tests.sh (ok, $OTR and what
# the parts before set up), in its order.
# --- hardening
# the session quality in the status comes from a file the kiosk writes: numbers only, never evaluated as code (an
# array index in bash arithmetic runs $(...) as root)
QL=$(grep -A1 '^ *Q=(); read -r -a Q <<< "\$(kread kiosk.quality 256)"' $OTR/lib/report-status.sh)
ok "status: the session quality only from numbers; a quality file with code in it runs nothing and gives no line" '( INS=1; printf "%s\n" "5 x[\$(touch /tmp/otr-pwnq)] 1 1 1 1 1" > $OTR_KRUN/kiosk.quality; o=$(eval "$QL" 2>&1); [ -z "$o" ] &&
  [ ! -e /tmp/otr-pwnq ] && printf "10 5000 0 1000 26000 0 5\n" > $OTR_KRUN/kiosk.quality && o=$(eval "$QL") &&
  [ "$o" = "SESSION_QUALITY=50.0 ms 40 kbit/s" ]; r=$?; rm -f $OTR_KRUN/kiosk.quality /tmp/otr-pwnq; exit $r )'
# (the kiosk account needs no plymouth at all; the screen is handed over at the last moment by the kiosk,
# through screen-handover.sh with two fixed words, never plymouth itself)
ok "sudo: no plymouth for the kiosk account (plymouth with other arguments runs commands as root), the kiosk calls none" 'none -E "^[^#]*plymouth" /src/rootfs/etc/sudoers.d/openthinrdp && none -E "^[^#]*plymouth" $KSH &&
  command -v visudo >/dev/null && visudo -cqf /src/rootfs/etc/sudoers.d/openthinrdp'
ok "screen handover: the kiosk lets the boot picture go right before X and ends it once X is there, through two fixed words; anything else refused" 'may $OTR/screen-handover.sh release && may $OTR/screen-handover.sh quit && ! may $OTR/screen-handover.sh && ! may $OTR/screen-handover.sh ask-for-password && [ -x /src/rootfs/opt/openthinrdp/screen-handover.sh ] &&
  grep -q "^  sudo -n \"\$OTR/screen-handover.sh\" release" $OTR/lib/kiosk-x.sh && grep -q "^x_handed(){ sudo -n \"\$OTR/screen-handover.sh\" quit" $OTR/lib/kiosk-x.sh &&
  [ $(grep -n "screen-handover.sh\" release" $OTR/lib/kiosk-x.sh | cut -d: -f1) -lt $(grep -n "exec \"\$XORG\"" $OTR/lib/kiosk-x.sh | cut -d: -f1) ] &&
  ( PATH=/tmp/otr-sh-bin:$PATH; mkdir -p /tmp/otr-sh-bin; printf "#!/bin/sh\necho 1\n" > /tmp/otr-sh-bin/pidof; printf "#!/bin/sh\necho \"\$*\" >> /tmp/otr-sh-args\n" > /tmp/otr-sh-bin/plymouth; chmod +x /tmp/otr-sh-bin/*; rm -f /tmp/otr-sh-args; sed "s#/usr/bin/plymouth#plymouth#" /src/rootfs/opt/openthinrdp/screen-handover.sh > /tmp/otr-sh.sh; bash /tmp/otr-sh.sh release &&
  bash /tmp/otr-sh.sh quit &&
  ! bash /tmp/otr-sh.sh "ask-for-password --command=id" 2>/dev/null; r=$?; [ "$(cat /tmp/otr-sh-args)" = "$(printf "deactivate\nquit --retain-splash")" ]; r2=$?; rm -rf /tmp/otr-sh-bin /tmp/otr-sh.sh /tmp/otr-sh-args; [ $r = 0 ] &&
  [ $r2 = 0 ] )'
# apply.sh at every start must not enable ssh and the apt timers again: each enable reloads systemd (ssh three times,
# through its SysV script) and the screen of the kiosk waits for it. Only what is not so yet is touched.
ok "apply: units enabled or disabled only when not so yet (no reload of systemd at every start)" '( eval "$(sed -n "/^want(){/,/done; return 0; }/p" /src/rootfs/opt/openthinrdp/apply.sh | xne)"; systemctl(){ echo "$*" >> /tmp/otr-want; case "$1" in is-enabled) [ "$2" = on.service ] &&
  echo enabled ||
  echo disabled ;; is-active) [ "$3" = on.service ] ;; esac; }; rm -f /tmp/otr-want; want on on.service; want off off.service; a=$(grep -cE "^(enable|disable|start|stop)" /tmp/otr-want); want on off.service; b=$(grep -E "^(enable|start)" /tmp/otr-want | tr "\n" ";"); rm -f /tmp/otr-want; [ "$a" = 0 ] &&
  [ "$b" = "enable off.service;start --no-block off.service;" ] && ! grep -qE "systemctl (enable|disable) --now" /src/rootfs/opt/openthinrdp/apply.sh )'
ok "the live system boots with noroot (live-config gives the kiosk account no sudo)" 'grep -q -- "--bootappend-live \".* username=kiosk noroot " /src/image/lb/inside.sh'
# (read, not run: the build of the image needs live-build, root and hours; the ISO is tried by hand before a release)
ok "management folder mounted for root only (0600/0700, no noperm), read-only when asked: the kiosk can neither read nor swap the files root takes" '( B=$(mktemp -d); printf "#!/bin/sh\necho \"\$*\" >> $B/args\n" > $B/mount; chmod +x $B/mount; PATH=$B:$PATH cifs_mount //s/h /mnt/x /c.cred && PATH=$B:$PATH cifs_mount //s/h /mnt/x /c.cred ro && [ "$(grep -c "uid=0,gid=0,file_mode=0600,dir_mode=0700" $B/args)" = 2 ] && ! grep -q noperm $B/args && grep -q -- "-o ro,credentials=/c.cred" $B/args; r=$?; rm -rf $B; exit $r ) &&
  [ $(grep -c "cifs_mount " $OTR/report.sh) = 1 ] && grep -q "cifs_mount " $OTR/share-test.sh && grep -qF "mountpoint -q \"\$MNT\" || chmod 700 \"\$MNT\"" $OTR/report.sh'
# (that report.sh and share-test.sh mount through it, and the mode of the empty folder: a mount needs an SMB server)
# USB storage (usb-mount.sh with blkid, udevadm and systemd-mount standing in)
UB=$(mktemp -d)
printf '#!/bin/bash\ncase "$*" in *TYPE*) cat %s/type ;; *LABEL*) cat %s/label ;; esac\n' $UB $UB > $UB/blkid; echo STICK > $UB/label
printf '#!/bin/bash\nexit 0\n' > $UB/udevadm; printf '#!/bin/bash\necho "$*" > %s/mount\n' $UB > $UB/systemd-mount; chmod +x $UB/*
cp -a $OTR_CONF $UB/conf.keep 2>/dev/null || : > $UB/conf.keep   # the settings file as it was, put back after the USB checks
um(){ echo $1 > $UB/type; rm -f $UB/mount; printf 'USB_MODE=disks\n' > $OTR_CONF; PATH=$UB:$PATH $OTR/usb-mount.sh sdz1; : > $OTR_CONF; cat $UB/mount 2>/dev/null; }
ok "USB storage: FAT, exFAT and NTFS mounted nosuid,nodev,noexec for the kiosk, discs read-only as well" '[ "$(um vfat)" = "--no-block --collect -t vfat -o nosuid,nodev,noexec,uid=$(id -u kiosk),gid=$(id -g kiosk),umask=022,utf8,flush /dev/sdz1 /media/STICK" ] &&
  um exfat | grep -q -- "-t exfat -o nosuid,nodev,noexec," && um ntfs | grep -q -- "-t ntfs3 -o nosuid,nodev,noexec,uid=" && um iso9660 | grep -q -- "-t iso9660 -o nosuid,nodev,noexec,ro /dev/sdz1"'
ok "USB storage: ext4 and other Linux file systems not mounted (a set-user-ID shell on a stick), said in the events" '[ -z "$(um ext4)" ] && [ -z "$(um xfs)" ] &&
  grep -q "USB storage sdz1 (ext4, STICK) not mounted: only FAT, exFAT, NTFS and discs (ISO 9660, UDF)" $OTR_EVENTS'
# a label made only of dots, or with a leading dot, would mount on /media/.. (the root) or hide: the device name is used
ok "USB storage: a label of dots ('..', '...', '.x') or an empty one never becomes the mount point (/media/.. is /); the device name is used" '[ "$(for l in .. ... .hid ""; do echo "$l" > $UB/label; um vfat; done | grep -c " /dev/sdz1 /media/USB-sdz1$")" = 4 ] &&
  echo "A.B-1" > $UB/label && [[ $(um vfat) == *" /dev/sdz1 /media/A.B-1" ]] && echo STICK > $UB/label &&
  ( . $OTR/lib/common.sh; otr_name_ok "A.b" && otr_name_ok "x..y" && ! otr_name_ok ".." && ! otr_name_ok "." && ! otr_name_ok "..." && ! otr_name_ok "" && ! otr_name_ok ".a" && ! otr_name_ok "a/b" )'
cp -a $UB/conf.keep $OTR_CONF; rm -rf $UB /media/STICK /media/A.B-1 /media/USB-sdz1; unset -f um
# the browser outside app mode: no local files, no internal pages, no file dialogs (the real script: the installed one is a no-op here)
rm -f /etc/chromium/policies/managed/openthinrdp.json /etc/firefox/policies/policies.json   # not the files of an earlier install
bash /src/rootfs/opt/openthinrdp/browser-policy.sh nostart; BPRC=$?
ok "browser outside app mode: file://, view-source and the internal pages blocked (print and new tab left), no file dialogs, about:config closed; valid JSON" 'C=/etc/chromium/policies/managed/openthinrdp.json; F=/etc/firefox/policies/policies.json; python3 -m json.tool $C >/dev/null &&
  python3 -m json.tool $F >/dev/null && grep -qF "\"URLBlocklist\": [\"file://*\", \"view-source:*\", \"chrome://*\", \"edge://*\", \"brave://*\"]" $C &&
  grep -qF "\"URLAllowlist\": [\"chrome://print\"" $C && grep -qF "\"AllowFileSelectionDialogs\": false" $C && grep -qF "\"Block\": [\"file:///*\"]" $F && grep -qF "\"BlockAboutConfig\": true" $F &&
  grep -qF "\"BlockAboutProfiles\": true" $F && [ $BPRC = 0 ]'
ok "no names of devices or people of a real site in the code, the issues are named by number" '! grep -rqiE "soso192|VM-MARIA|vendite" /src/rootfs /src/image'
# --- the kiosk account. Its scripts run as root through sudo, which sets SUDO_UID (the kiosk cannot): asK calls
# them as sudo does for the kiosk; root's own callers have no SUDO_UID
KU=$(id -u kiosk); KG=$(id -g kiosk)
asK(){ SUDO_UID=$KU SUDO_GID=$KG SUDO_USER=kiosk "$@"; }
KFD=$(mktemp -d); chmod 755 $KFD   # the files of kf are all in this folder, removed with it at the end of this file
kf(){ local f; f=$(mktemp -p $KFD); printf "$1" > $f; chown kiosk: $f; echo $f; }
ok "the directory of the files the kiosk writes for root: /run/openthinrdp of root, the kiosk's own inside, made at every boot" '[ "$(stat -c %U:%a /run/openthinrdp)" = root:755 ] &&
  [ "$(stat -c %U:%a $OTR_KRUN)" = kiosk:700 ] && grep -q "^otr_krun" $OTR/boot.sh'
ok "kread: what the kiosk wrote, read with its rights: a link it put there to a file of root gives nothing, a size limit" '( printf "secret-of-root\n" > /root/otr-secret; chmod 600 /root/otr-secret; ln -sf /root/otr-secret $OTR_KRUN/kiosk.log; [ -z "$(kread kiosk.log 100)" ] &&
  rm -f $OTR_KRUN/kiosk.log && printf "line\n%.0s" $(seq 1 100) > $OTR_KRUN/kiosk.log && [ "$(kread kiosk.log 10 | wc -c)" = 10 ] &&
  [ "$(kread ../../../root/otr-secret 100)" = "" ]; r=$?; rm -f /root/otr-secret $OTR_KRUN/kiosk.log; exit $r )'
# the one exception: kiosk-after-session.sh, right after an update, asks only whether the kiosk of before the update
# left its Shut down mark there ([ -f ]): nothing read, nothing written
ok "no script of root reads or writes the files of the kiosk in /tmp any more" '! grep -n "/tmp/kiosk\.\|/tmp/openthinrdp-\|/tmp/otr-policy" $OTR/*.sh $OTR/lib/*.sh $OTR/ui.py $OTR/screens/*.py &&
  grep -q "kread kiosk.log" $OTR/keep-session-log.sh && grep -q "kread kiosk.log" $OTR/diag-bundle.sh && grep -q "kread openthinrdp-update-now" $OTR/auto-update.sh'
# install.sh runs with the kiosk of before the update: Shut down pressed during the install is in /run/openthinrdp/kiosk
# (an older kiosk: /tmp), either way X is not restarted under the notice
ok "update: Shut down pressed during the install keeps X running for the power off" '[ "$(grep -c "openthinrdp-poweroff-pending" /src/management/publish/install.sh)" = 1 ] &&
  grep -qF "if [ -f \$OTR_KRUN/openthinrdp-poweroff-pending ]; then" /src/management/publish/install.sh && [ "$OTR_KRUN" = /run/openthinrdp/kiosk ]'
printf '10 5000 0 1000 26000 0 5\n' > /root/otr-q; chmod 600 /root/otr-q; ln -sf /root/otr-q $OTR_KRUN/kiosk.quality
ok "status: a quality file that is a link to a file of root is not read (the same file as a plain one is)" '( SU=x; INS=1; printf "10 5000 0 1000 26000 0 5\n" > /root/otr-q; chmod 600 /root/otr-q; rm -f $OTR_KRUN/kiosk.quality; ln -s /root/otr-q $OTR_KRUN/kiosk.quality; [ -z "$(eval "$QL")" ] && rm -f $OTR_KRUN/kiosk.quality && cat /root/otr-q > $OTR_KRUN/kiosk.quality && [ -n "$(eval "$QL")" ]; r=$?; rm -f $OTR_KRUN/kiosk.quality /root/otr-q; exit $r )'
rm -f /root/otr-q $OTR_KRUN/kiosk.quality
# save-config.sh for the kiosk: the PIN, its own file only, nothing of the management folder
PINH=$(printf 1234 | sha256sum | cut -c1-64); printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > $OTR_SITE; : > $OTR_CONF; rm -f $OTR_LIB/pin-fails
ok "kiosk: with a PIN set, a save without it or with a wrong one is refused, with the right one taken; the PIN is never stored" 'f=$(kf "TITLE=a\n"); asK $OTR/save-config.sh $f | grep -q "PIN of the settings is missing or wrong" &&
  [ "$(cfg TITLE)" != a ] && f=$(kf "TITLE=a\nSETTINGS_PIN=9999\n") && ! asK $OTR/save-config.sh $f >/dev/null && f=$(kf "TITLE=a\nSETTINGS_PIN=1234\n") && asK $OTR/save-config.sh $f >/dev/null &&
  [ "$(cfg TITLE)" = a ] && ! grep -q "^SETTINGS_PIN=" $OTR_CONF && grep -q "settings: wrong PIN (save-config.sh for the kiosk account)" $OTR_EVENTS'
ok "kiosk: the same save from root (central-apply.sh, the first boot) needs no PIN" 'printf "TITLE=b\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null && [ "$(cfg TITLE)" = b ]'
ok "kiosk: five wrong PINs lock the PIN for a minute, the right one included" 'for i in 1 2 3 4 5; do asK $OTR/save-config.sh $(kf "TITLE=x\nSETTINGS_PIN=0000\n") >/dev/null; done; asK $OTR/save-config.sh $(kf "TITLE=c\nSETTINGS_PIN=1234\n") | grep -q "Too many wrong PINs" &&
  [ "$(cfg TITLE)" = b ] && rm -f $OTR_LIB/pin-fails && asK $OTR/save-config.sh $(kf "TITLE=c\nSETTINGS_PIN=1234\n") >/dev/null && [ "$(cfg TITLE)" = c ]'
ok "kiosk: a file of root named by the kiosk is not read (its own rights), nothing saved" '( f=$(mktemp); printf "TITLE=from-root\nSETTINGS_PIN=1234\n" > $f; chmod 600 $f; asK $OTR/save-config.sh $f | grep -q "Settings data missing" &&
  [ "$(cfg TITLE)" = c ]; r=$?; rm -f $f; exit $r )'
# The saved password of the management folder stays with the saved server. The kiosk may name any server in MGMT_SHARE (the
# settings screen is its own), and report.sh would mount the new one with the saved account: a save from the kiosk that names
# another server without a password typed now is refused, with a PIN set (the right one typed) and without. One of root
# (central-apply.sh moves the folder, the devices follow with their saved account) is not asked, nor a folder of the same server.
MPS=/tmp/mgmt-pinstate; rm -rf $MPS; mkdir $MPS; for f in OTR_SITE OTR_PIN OTR_PIN_SITE; do [ -e "${!f}" ] && cp -a "${!f}" $MPS/$f; done
cp $OTR_CONF $MPS/conf; [ -e $OTR_ETC/smb.cred ] && cp -a $OTR_ETC/smb.cred $MPS/cred
mcred(){ printf 'username=svc\npassword=%s\n' "$1" > $OTR_ETC/smb.cred; chmod 600 $OTR_ETC/smb.cred; printf 'MGMT_SHARE=//nas/otr\nMGMT_USER=svc\n' > $OTR_CONF; }
rm -f $OTR_LIB/pin-fails; mcred Saved1
MG1=$(asK $OTR/save-config.sh $(kf "MGMT_SHARE=//attacker/x\nMGMT_USER=svc\nSETTINGS_PIN=1234\n")); MR1=$?; MS1=$(cfg MGMT_SHARE)
rm -f $OTR_PIN $OTR_PIN_SITE $OTR_LIB/pin-fails; : > $OTR_SITE
MG2=$(asK $OTR/save-config.sh $(kf "MGMT_SHARE=//Attacker.example/x\nMGMT_USER=svc\n")); MR2=$?; MS2=$(cfg MGMT_SHARE)
MG2B=$(asK $OTR/save-config.sh $(kf "MGMT_SHARE=\\\\\\\\attacker\\\\x\nMGMT_USER=svc\n")); MR2B=$?
ok "kiosk: another server in MGMT_SHARE without a password typed is refused (a PIN set and typed, or none), the saved password stays where it was" '[ $MR1 != 0 ] && [ $MR2 != 0 ] && [ $MR2B != 0 ] &&
  grep -q "For a different management server" <<< "$MG1" && grep -q "For a different management server" <<< "$MG2" && grep -q "For a different management server" <<< "$MG2B" &&
  [ "$MS1" = //nas/otr ] && [ "$MS2" = //nas/otr ] && grep -qx password=Saved1 $OTR_ETC/smb.cred'
asK $OTR/save-config.sh $(kf "MGMT_SHARE=//NAS/other\nMGMT_USER=svc\n") >/dev/null; MS3=$(cfg MGMT_SHARE)
ok "kiosk: another folder of the same server keeps the saved password" '[ "$MS3" = //NAS/other ] && grep -qx password=Saved1 $OTR_ETC/smb.cred'
asK $OTR/save-config.sh $(kf "MGMT_SHARE=//newsrv/x\nMGMT_USER=svc\nMGMT_PASSWORD=Typed1\n") >/dev/null; MS4=$(cfg MGMT_SHARE)
ok "kiosk: another server with its password typed is saved, with that password" '[ "$MS4" = //newsrv/x ] && grep -qx password=Typed1 $OTR_ETC/smb.cred'
printf 'MGMT_SHARE=//moved/x\n' > $T; $OTR/save-config.sh $T >/dev/null; MS5=$(cfg MGMT_SHARE)
ok "root (central-apply.sh, the first boot): the folder moves to another server and the saved account follows" '[ "$MS5" = //moved/x ] && grep -qx password=Typed1 $OTR_ETC/smb.cred'
rm -f $OTR_ETC/smb.cred $OTR_LIB/pin-fails; for f in OTR_SITE OTR_PIN OTR_PIN_SITE; do if [ -e $MPS/$f ]; then cp -a $MPS/$f "${!f}"; else rm -f "${!f}"; fi; done
cp $MPS/conf $OTR_CONF; [ -e $MPS/cred ] && cp -a $MPS/cred $OTR_ETC/smb.cred; rm -rf $MPS
: > $OTR_CONF
ok "kiosk: the language and the keyboard of the first start without the PIN while that question is open; then the PIN again" 'asK $OTR/save-config.sh $(kf "LANGUAGE=it\nKEYBOARD=ch\n") >/dev/null &&
  [ "$(cfg LANGUAGE)" = it ] && [ "$(cfg KEYBOARD)" = ch ] && ! asK $OTR/save-config.sh $(kf "LANGUAGE=de\n") > /tmp/pl.out && grep -q PIN /tmp/pl.out && [ "$(cfg LANGUAGE)" = it ] &&
  ! asK $OTR/save-config.sh $(kf "LANGUAGE=it\nTITLE=z\n") > /tmp/pl.out && grep -q PIN /tmp/pl.out && [ "$(cfg TITLE)" != z ]'
ok "first start: the question of the language is open only on a new device without a management folder, a language of its own or of the site" ': > $OTR_CONF && region_open &&
  printf "SETUP=workgroup\n" > $OTR_CONF && ! region_open && printf "LANGUAGE=en\n" > $OTR_CONF && ! region_open && : > $OTR_CONF && printf "x=1\n" > $OTR_LIB/central-common.conf && ! region_open &&
  rm -f $OTR_LIB/central-common.conf && cp $OTR_SITE /tmp/site.ro && printf "BROKER=pc1\n" >> $OTR_SITE && ! region_open && cp /tmp/site.ro $OTR_SITE && printf "LANGUAGE=fr\n" >> $OTR_SITE &&
  ! region_open && cp /tmp/site.ro $OTR_SITE && region_open'
ok "kiosk: the two questions of the first start without the PIN, each once; after that the PIN again" 'asK $OTR/save-config.sh $(kf "SETUP=workgroup\n") >/dev/null &&
  asK $OTR/save-config.sh $(kf "ANON_STATS=errors\n") >/dev/null && [ "$(cfg SETUP)" = workgroup ] && [ "$(cfg ANON_STATS)" = errors ] &&
  asK $OTR/save-config.sh $(kf "SETUP=domain\n") | grep -q "PIN of the settings" && [ "$(cfg SETUP)" = workgroup ]'
cp $OTR_CONF /tmp/conf.fq; cp $OTR_SITE /tmp/site.fq
ok "kiosk: not without the PIN on a device set up (a broker), nor against the anonymous data the site chose" 'printf "BROKER=pc1\n" > $OTR_CONF &&
  asK $OTR/save-config.sh $(kf "SETUP=domain\n") | grep -q "PIN of the settings" && [ -z "$(cfg SETUP)" ] && asK $OTR/save-config.sh $(kf "ANON_STATS=full\n") | grep -q "PIN of the settings" &&
  : > $OTR_CONF && printf "ANON_STATS=off\n" >> $OTR_SITE && asK $OTR/save-config.sh $(kf "ANON_STATS=full\n") | grep -q "PIN of the settings" && [ "$(cfg ANON_STATS)" = off ]'
cp /tmp/conf.fq $OTR_CONF; cp /tmp/site.fq $OTR_SITE
P2=$(python3 -c "import hashlib;print('pbkdf2-sha256:1000:'+'00'*16+':'+hashlib.pbkdf2_hmac('sha256',b'4321',bytes(16),1000).hex())")
ok "PIN: the salted form and the plain SHA-256 both checked, in constant time (hmac)" 'printf 4321 | otr_pin_match "$P2" && ! printf 4322 | otr_pin_match "$P2" &&
  printf 1234 | otr_pin_match "$PINH" && ! printf 12345 | otr_pin_match "$PINH" && grep -q "hmac.compare_digest" $OTR/lib/common.sh && grep -q "settings-pin.sh\" check" $KSH && ! grep -q "otr_pin_match" $KSH'
ok "PIN: the dialog and the Wi-Fi and Bluetooth pages send what was typed, never stored" 'grep -qF "[ -n \"\${PIN_TYPED-}\" ] && kv+=(\"SETTINGS_PIN=\$PIN_TYPED\")" $KSH &&
  [ $(grep -cF "pinvalue \"\${PIN_TYPED-}\"" $KSH) = 2 ] && grep -qF "PIN = T.pop('"'"'pinvalue'"'"', '"'"''"'"')" $OTR/screens/wifi.py && grep -qF "PIN = T.pop('"'"'pinvalue'"'"', '"'"''"'"')" $OTR/screens/bt.py && grep -qF "input=PIN + " $OTR/screens/bt.py'
ok "wifi.sh and bt.sh for the kiosk: the PIN checked again (a wrong one: result pin), the right one goes on" 'printf "net\n9999\n" | asK $OTR/wifi.sh forget | grep -qx "result pin" &&
  printf "net\n1234\n" | asK $OTR/wifi.sh forget | grep -qx "result notpersonal"'
t_bt_pin(){ ( B=$(mktemp -d); mkdir -p $B/sys/hci0 $B/bin; for c in bluetoothctl systemctl; do printf '#!/bin/bash\nexit 0\n' > $B/bin/$c; done; chmod +x $B/bin/*
  r=$(printf '9999\n' | asK env PATH=$B/bin:$PATH OTR_BT_SYS=$B/sys OTR_LOCK_WAIT=1 $OTR/bt.sh pair AA:BB:CC:DD:EE:01); rc=$?
  [ $rc = 5 ] && [ "$r" = "$(otr_lang; printf %s "$L_BAD_PIN_NEEDED")" ] ); }
ok "bt.sh for the kiosk: a wrong PIN ends with 5 and says so (not the generic failure)" 't_bt_pin'
ok "PIN: each new round of five wrong ones waits twice as long (second round two minutes), at most an hour" 'n=$(date +%s); echo "5 $((n - 90)) 1" > $OTR_LIB/pin-fails &&
  asK $OTR/save-config.sh $(kf "TITLE=r\nSETTINGS_PIN=1234\n") | grep -q "Too many wrong PINs" && echo "5 $((n - 130)) 1" > $OTR_LIB/pin-fails &&
  asK $OTR/save-config.sh $(kf "TITLE=r\nSETTINGS_PIN=1234\n") >/dev/null && [ "$(cfg TITLE)" = r ] && echo "5 $((n - 3500)) 40" > $OTR_LIB/pin-fails && otr_pin_check 1234; [ $? = 2 ] &&
  echo "5 $((n - 3601)) 40" > $OTR_LIB/pin-fails && otr_pin_check 1234 && [ ! -e $OTR_LIB/pin-fails ]'
ok "wifi.sh: what it hands to save-config.sh for the kiosk is a file of the kiosk (read with its rights), both times" '[ $(grep -cF "if otr_from_kiosk; then chown \"\$SUDO_UID\" \"\$f\"; fi" $OTR/wifi.sh) = 2 ]'
rm -f $OTR_LIB/pin-fails
# wrong PINs in parallel (sudo calls of the kiosk at the same time): each is counted, the count is not read by all from the
# same number; a lock held by one that is still counting is waited for, not skipped (2 = locked when it is not given in time)
rm -f $OTR_LIB/pin-fails; for i in 1 2 3 4; do ( otr_pin_check 000$i >/dev/null ) & done; wait
ok "PIN: four wrong ones tried at the same time are four in the count (a lock around the count)" '[ "$(cut -d" " -f1 $OTR_LIB/pin-fails)" = 4 ]'
rm -f $OTR_LIB/pin-fails; flock /run/openthinrdp-pin.lock sleep 4 & sleep 0.5; OTR_LOCK_WAIT=1 otr_pin_check 1234; PLR=$?; wait
ok "PIN: while another try holds the lock and does not let go in time, the answer is locked (2) and the count is untouched" '[ $PLR = 2 ] && [ ! -e $OTR_LIB/pin-fails ]'
rm -f $OTR_LIB/pin-fails
# The PIN hash is a secret of root: the kiosk account reads the settings files, so it is in none of them. What is typed is
# checked by settings-pin.sh (sudo), with the lockout; the plain SHA-256 of the oldest settings is no longer taken on a
# save, and one already there is made the salted form by root when the right PIN is typed.
rm -f $OTR_LIB/pin-fails $OTR_PIN $OTR_PIN_SITE; : > $OTR_CONF; printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > $OTR_SITE
pinsh(){ printf '%s\n' "$1" | asK $OTR/settings-pin.sh check; }
sp1=$(pinsh 9999); sp2=$(pinsh 1234); for i in 1 2 3 4 5; do pinsh 0000 >/dev/null; done; sp3=$(pinsh 1234); rm -f $OTR_LIB/pin-fails
ok "settings-pin.sh check (the kiosk's way to check the PIN): ok for the right one, wrong for another, locked after five wrong ones, the right one included" '[ "$sp1" = wrong ] && [ "$sp2" = ok ] && [ "$sp3" = locked ] &&
  grep -q "^kiosk ALL=.* /opt/openthinrdp/settings-pin.sh check," /src/rootfs/etc/sudoers.d/openthinrdp && ! grep -qE "settings-pin.sh( \*|,|$)" /src/rootfs/etc/sudoers.d/openthinrdp'
ok "the hash is moved out of the settings file into a file of root (600), the right PIN makes the plain SHA-256 the salted form (600000 rounds, new salt)" '! grep -q SETTINGS_PIN_SHA256 $OTR_SITE $OTR_CONF && [ "$(stat -c %a:%U $OTR_PIN_SITE)" = 600:root ] &&
  grep -qE "^pbkdf2-sha256:600000:[0-9a-f]{32}:[0-9a-f]{64}$" $OTR_PIN_SITE && ! grep -q "^$PINH" $OTR_PIN_SITE && printf 1234 | otr_pin_match "$(cat $OTR_PIN_SITE)" &&
  grep -q "settings: the PIN hash is in the salted form now" $OTR_EVENTS && [ "$(pinsh 1234)" = ok ]'
ok "the kiosk account reads no hash anywhere (settings files, the files of root), and still knows a PIN is set" 'runuser -u kiosk -- true && [ -s $OTR_PIN_SITE ] && { runuser -u kiosk -- cat $OTR_PIN_SITE >/dev/null 2>&1; [ $? = 1 ]; } && grep -q . $OTR_PIN_SITE &&
  [ -z "$(runuser -u kiosk -- grep -rs SETTINGS_PIN_SHA256 /etc/openthinrdp /var/lib/openthinrdp)" ] &&
  runuser -u kiosk -- bash -c ". /opt/openthinrdp/lib/common.sh; otr_pin_isset && [ -z \"\$(cfg SETTINGS_PIN_SHA256)\" ]" && grep -q "umask 077; cp \"\$f\" \"\$OTR_LIB/central-\$n.conf.new\"" $OTR/lib/report-settings.sh'
# a new save: the salted form only; stored in the file of root, no line in the settings file; dropped when it is the site's again
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > "$T"; $OTR/save-config.sh "$T" > /tmp/pin.plain; r1=$?
printf 'SETTINGS_PIN_SHA256=%s\nTITLE=pin1\n' "$P2" > "$T"; $OTR/save-config.sh "$T" >/dev/null; r2=$?
ok "save-config.sh: the plain SHA-256 is refused on a new save; the salted form is stored in the file of root, never in the settings file" '[ $r1 = 1 ] && grep -q "PIN" /tmp/pin.plain && [ $r2 = 0 ] && [ "$(cat $OTR_PIN)" = "$P2" ] &&
  [ "$(stat -c %a:%U $OTR_PIN)" = 600:root ] && ! grep -q SETTINGS_PIN_SHA256 $OTR_CONF && [ "$(cfg TITLE)" = pin1 ] && [ "$(pinsh 4321)" = ok ] && [ "$(pinsh 1234)" = wrong ]'
printf 'SETTINGS_PIN_SHA256=%s\n' "$(cat $OTR_PIN_SITE)" > "$T"; $OTR/save-config.sh "$T" >/dev/null; r3=$?; e3=$([ -e $OTR_PIN ] && echo yes)
ok "save-config.sh: the PIN of the site given again drops the one of the device; given empty it clears the PIN for this device" '[ $r3 = 0 ] && [ -z "$e3" ] && [ "$(pinsh 1234)" = ok ] && printf "SETTINGS_PIN_SHA256=\n" > "$T" &&
  $OTR/save-config.sh "$T" >/dev/null && [ -e $OTR_PIN ] && [ ! -s $OTR_PIN ] && [ "$(pinsh anything)" = ok ] && ! otr_pin_isset && ! asK $OTR/save-config.sh $(kf "TITLE=q\nSETTINGS_PIN=x\n") | grep -q "PIN"'
# a hash in the file of the device from before this version (and an empty line, which cleared the PIN of the site) is moved too
printf 'SETTINGS_PIN_SHA256=%s\nTITLE=legacy\n' "$PINH" > $OTR_CONF; rm -f $OTR_PIN; otr_pin_migrate; m1=$(cat $OTR_PIN 2>/dev/null)
printf 'TITLE=legacy\nSETTINGS_PIN_SHA256=\n' > $OTR_CONF; otr_pin_migrate
ok "PIN: a hash left in the file of the device is moved to the file of root, the line out; an empty line there clears the PIN of the site for this device" '[ "$m1" = "$PINH" ] && grep -qx "TITLE=legacy" $OTR_CONF && ! grep -q SETTINGS_PIN_SHA256 $OTR_CONF &&
  [ "$(stat -c %a:%U $OTR_PIN)" = 600:root ] && [ ! -s $OTR_PIN ] && ! otr_pin_isset && [ -s $OTR_PIN_SITE ]'
rm -f $OTR_PIN $OTR_PIN_SITE $OTR_LIB/pin-fails; : > $OTR_SITE; : > $OTR_CONF
# the kiosk checks what is typed through the helper (the PIN dialog of the settings, pin_ok)
printf '%s' "$P2" > $OTR_PIN
pk(){ ( kload; ui(){ case $1 in pin) printf '%s' "$TYPED"; return 0 ;; message) echo "$*" >> /tmp/pin.msg; return 0 ;; esac; }; sudo(){ shift; "$@"; }; PIN_UNTIL=0; pin_ok; r=$?; echo "$r:${PIN_TYPED-}" ); }
rm -f /tmp/pin.msg; k1=$(TYPED=4321 pk); k2=$(TYPED=1111 pk); k2m=$(cat /tmp/pin.msg); echo "5 $(date +%s) 0" > $OTR_LIB/pin-fails; k3=$(TYPED=4321 pk); rm -f $OTR_LIB/pin-fails $OTR_PIN; k4=$(TYPED=1111 pk)
ok "kiosk pin_ok: the PIN typed is checked by the helper of root (right: in, wrong: refused and said, locked: refused even with the right one); no PIN set: not asked" '[ "$k1" = 0:4321 ] && [ "$k2" = 1:"" ] && grep -q -- "--icon=error" <<< "$k2m" && [ "$k3" = 1:"" ] && [ "$k4" = 0:"" ]'
rm -f /tmp/pin.msg /tmp/pin.plain $OTR_PIN
ok "save-config.sh --print for the kiosk: valid or not and nothing else (no value, no hash of a secret); for root the hashes as before" '[ -z "$(asK $OTR/save-config.sh $(kf "TITLE=p\n") --print)" ] &&
  asK $OTR/save-config.sh $(kf "TITLE=p\n") --print && printf "TITLE=p\n" > "$T" && $OTR/save-config.sh "$T" --print | grep -q "^MGMT_PASSWORD=" &&
  printf "SHUTDOWN_SECS=abc\n" > $OTR_CONF && $OTR/save-config.sh "$T" --print --heal | grep -qx "SHUTDOWN_SECS=10" && [ -z "$(asK $OTR/save-config.sh $(kf "TITLE=p\n") --print --heal)" ]'
rm -f $OTR_LIB/pin-fails $OTR_PIN $OTR_PIN_SITE; : > $OTR_SITE; : > $OTR_CONF
# a device with central settings: the kiosk changes nothing the folder sets, and none of the keys that decide who runs it
printf 'BROKER=central.example.test\n' > $OTR_LIB/central-common.conf; printf 'BROKER=central.example.test\n' > $OTR_CONF
ok "kiosk with central settings: a key of the folder not changed, said" 'asK $OTR/save-config.sh $(kf "BROKER=other.example.test\n") | grep -q "Set by the management folder, not changed on the device: BROKER" &&
  [ "$(cfg BROKER)" = central.example.test ] && grep -q "settings from the kiosk refused" $OTR_EVENTS'
ok "kiosk with central settings: the management folder, the updates, SSH, the PIN, the name refused even when the folder does not set them" 'o=$(asK $OTR/save-config.sh $(kf "MGMT_SHARE=//evil.example.test/share\nUPDATE_FROM=off\nSSH=on\nSETTINGS_PIN_SHA256=$(printf 1 | sha256sum | cut -c1-64)\nHOSTNAME=another1\n")); echo "$o" | grep -q "MGMT_SHARE" &&
  echo "$o" | grep -q "UPDATE_FROM" && echo "$o" | grep -q "SSH" && echo "$o" | grep -q "SETTINGS_PIN_SHA256" && echo "$o" | grep -q "HOSTNAME" && [ -z "$(cfg MGMT_SHARE)" ] && [ "$(cfg SSH)" != on ]'
ok "kiosk with central settings: the rest saved, the keys of the folder sent back unchanged too (the dialog sends every field)" 'asK $OTR/save-config.sh $(kf "BROKER=central.example.test\nTITLE=desk\nHOSTNAME=$(hostname)\n") >/dev/null &&
  [ "$(cfg TITLE)" = desk ]'
ok "root with central settings: unchanged (central-apply.sh writes the folder's values)" 'printf "BROKER=other.example.test\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null && [ "$(cfg BROKER)" = other.example.test ]'
# with a settings PIN: who has it changes on the device what the folder sets, and it stays until the manager wrote it
# into the file of this device; KSEC and the passwords stay refused
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > $OTR_SITE; rm -f $OTR_LIB/pin-fails $OTR_LIB/local-pending.conf
printf 'BROKER=central.example.test\nTITLE=Site\n' > $OTR_LIB/central-common.conf; $OTR/central-apply.sh
o=$(asK $OTR/save-config.sh $(kf "BROKER=pin.example.test\nSETTINGS_PIN=1234\n"))
ok "kiosk with a PIN and central settings: a key of the folder changed and kept for the manager, said; its key in the status" '[ "$(cfg BROKER)" = pin.example.test ] &&
  grep -qx "BROKER=pin.example.test" $OTR_LIB/local-pending.conf && [ "$(stat -c %a $OTR_LIB/local-pending.conf)" = 600 ] &&
  grep -qF "NOTE: $(printf "$(otr_lang_load $OTR/lang/en.txt; echo "$L_PENDING_FOR_MANAGER")" BROKER)" <<< "$o" &&
  grep -q "settings changed with the PIN over the management folder, kept for the file of this device in the folder: BROKER" $OTR_EVENTS && grep -q "^ *line \"LOCAL_PENDING=" $OTR/lib/report-status.sh'
# the same with a saved value no longer valid (--heal: save-config.sh runs again with the default in its place)
printf 'SHUTDOWN_SECS=abc\n' >> $OTR_CONF; o=$(asK $OTR/save-config.sh $(kf "TITLE=Mine\nSETTINGS_PIN=1234\n") --heal)
ok "kiosk with a PIN and central settings, a saved value healed: the key of the folder changed is still kept for the manager" '[ "$(cfg TITLE)" = Mine ] &&
  grep -qx "TITLE=Mine" $OTR_LIB/local-pending.conf && grep -qx "BROKER=pin.example.test" $OTR_LIB/local-pending.conf && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF'
sed -i '/^TITLE=/d' $OTR_LIB/local-pending.conf
$OTR/central-apply.sh
ok "central-apply.sh: a value changed with the PIN is not put back while the file of the device does not have it yet" '[ "$(cfg BROKER)" = pin.example.test ] && grep -qx "BROKER=pin.example.test" $OTR_LIB/local-pending.conf'
printf 'BROKER=pin.example.test\n' > $OTR_LIB/central-host.conf; $OTR/central-apply.sh
ok "central-apply.sh: once the file of the device has it, it is no longer pending (the folder decides again)" '[ "$(cfg BROKER)" = pin.example.test ] && [ ! -e $OTR_LIB/local-pending.conf ] &&
  grep -q "settings changed with the PIN: BROKER is now in the file of this device" $OTR_EVENTS'
o=$(asK $OTR/save-config.sh $(kf "MGMT_SHARE=//evil.example.test/share\nSETTINGS_PIN=1234\n"))
ok "kiosk with a PIN and central settings: the keys that decide who runs the device still refused, nothing pending" 'grep -q "Set by the management folder, not changed on the device: MGMT_SHARE" <<< "$o" && [ ! -e $OTR_LIB/local-pending.conf ]'
# the Screens button of the sign-in screen: the main screen and the order without the PIN while SCREENS_BUTTON is
# on, nothing else with them; not when the folder sets them (refused, never kept for the manager without the PIN)
rm -f $OTR_LIB/central-common.conf $OTR_LIB/central-host.conf $OTR_LIB/central-managed $OTR_LIB/pin-fails $OTR_LIB/local-pending.conf
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > $OTR_SITE; : > $OTR_CONF
asK $OTR/save-config.sh $(kf "DISPLAY_ORDER=2,1\nDISPLAY_PRIMARY=2\n") >/dev/null; r1=$?
asK $OTR/save-config.sh $(kf "DISPLAY_ORDER=1,2\nTITLE=x\n") >/dev/null; r2=$?
ok "Screens button: main screen and order saved without the PIN, anything else with them still needs it" '[ $r1 = 0 ] && [ "$(cfg DISPLAY_ORDER)" = 2,1 ] && [ "$(cfg DISPLAY_PRIMARY)" = 2 ] && [ $r2 != 0 ] && [ "$(cfg TITLE)" != x ]'
printf 'SCREENS_BUTTON=off\n' >> $OTR_SITE; asK $OTR/save-config.sh $(kf "DISPLAY_PRIMARY=1\n") >/dev/null; r3=$?
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > $OTR_SITE; printf 'DISPLAY_ORDER=1,2\n' > $OTR_LIB/central-common.conf; $OTR/central-apply.sh
o=$(asK $OTR/save-config.sh $(kf "DISPLAY_ORDER=2,1\n")); r4=$?
ok "Screens button: off = the PIN again; set by the folder = refused without the PIN, nothing kept for the manager" '[ $r3 != 0 ] && [ "$(cfg DISPLAY_PRIMARY)" = 2 ] && [ $r4 != 0 ] &&
  [ "$(cfg DISPLAY_ORDER)" = 1,2 ] && [ ! -e $OTR_LIB/local-pending.conf ]'
rm -f $OTR_LIB/central-common.conf $OTR_LIB/central-host.conf $OTR_LIB/central-managed $OTR_LIB/pin-fails $OTR_PIN $OTR_PIN_SITE; : > $OTR_SITE; : > $OTR_CONF
# a PIN set by the folder: applied once, kept apart from the settings (root's only), the same at every later run (never
# taken for a change and applied again and again)
P="pbkdf2-sha256:600000:$(printf 'a%.0s' {1..32}):$(printf 'b%.0s' {1..64})"
printf 'TITLE=Pin\nSETTINGS_PIN_SHA256=%s\n' "$P" > $OTR_LIB/central-common.conf; $OTR/central-apply.sh >/dev/null 2>&1
n1=$(grep -c "central configuration applied" $OTR_EVENTS); $OTR/central-apply.sh >/dev/null 2>&1; n2=$(grep -c "central configuration applied" $OTR_EVENTS)
ok "central-apply.sh: a PIN of the folder applied once, kept apart from the settings and only for root, the same at the next run" '[ "$(cat $OTR_PIN)" = "$P" ] && [ "$(stat -c %a $OTR_PIN)" = 600 ] &&
  [ "$(cfg TITLE)" = Pin ] && ! grep -q SETTINGS_PIN_SHA256 $OTR_CONF && [ "$n1" -ge 1 ] && [ "$n1" = "$n2" ]'
rm -f $OTR_LIB/central-common.conf $OTR_PIN; : > $OTR_CONF
# the other scripts of the kiosk in sudoers
ok "diag-bundle.sh for the kiosk: only its reasons, the button at most once a minute" 'rm -rf $OTR_LIB/diag; asK $OTR/diag-bundle.sh requested >/dev/null; asK $OTR/diag-bundle.sh device >/dev/null; [ $(ls $OTR_LIB/diag/*-device.tar.gz 2>/dev/null | wc -l) = 1 ] &&
  ! ls $OTR_LIB/diag/*-requested.tar.gz >/dev/null 2>&1'
rm -rf $OTR_LIB/diag
ok "remember.sh mac: a name and a MAC address only, at most 256 computers" '( mkdir -p $OTR_LIB/wake; for i in $(seq 1 256); do echo aa:bb:cc:dd:ee:ff > $OTR_LIB/wake/pc$i; done; ! asK $OTR/remember.sh mac newpc aa:bb:cc:dd:ee:01 &&
  [ ! -e $OTR_LIB/wake/newpc ] && ! asK $OTR/remember.sh mac "../x" aa:bb:cc:dd:ee:01 && ! asK $OTR/remember.sh mac pc1 "zz"; r=$?; rm -rf $OTR_LIB/wake; exit $r )'
ok "remember.sh: a password with a tab at each end comes back as typed (the split is at the first tab only), a newline at its end is kept in the file" '( . $OTR/lib/secrets.sh; cp $OTR_CONF /tmp/conf.rm; printf "REMEMBER_PASSWORD=on\nDEFAULT_USER=anna\n" > $OTR_CONF; pw=$(printf "\t pass\tword \t"); rm -f $(secret_path rdp-login)
  printf "%s" "$pw" | $OTR/remember.sh store anna && [ "$($OTR/remember.sh get)" = "anna"$'"'"'\t'"'"'"$pw" ] && printf "ab\n" | $OTR/remember.sh store anna && [ "$(wc -c < $(secret_path rdp-login))" = 8 ]; r=$?
  $OTR/remember.sh forget; cp /tmp/conf.rm $OTR_CONF; rm -f /tmp/conf.rm; exit $r )'
ok "sudoers: the scripts of the kiosk with their arguments checked (usb-hold VID:PID, need.sh only chromium, bt.sh a MAC)" '! printf x | asK $OTR/usb-hold.sh hold "1234:abcd;id" 2>/dev/null &&
  grep -qF "/opt/openthinrdp/need.sh chromium," /src/rootfs/etc/sudoers.d/openthinrdp && grep -q "macok \"\$m\" || exit 2" $OTR/bt.sh'
# --- settings.schema, the one description of the settings (save-config.sh and the manager read it)
SCH=$OTR/settings.schema
ok "schema: one line for every key of defaults.conf, plus HOSTNAME and the Wi-Fi keys (never stored as settings), and nothing else" '[ "$(awk "/^[A-Z]/{print \$1}" $SCH | sort)" = "$( { cfg_keys; printf "WIFI_PSK\nWIFI_PSK_2\nWIFI_PSK_3\nWIFI_PSK_4\n"; } | sort)" ]'
ok "schema: every message named is a text of the device, every pattern kind has its pattern" '( for m in $(awk "/^[A-Z]/ && \$3 ~ /^BAD_/ {print \$3}" $SCH | sort -u) $(sed -n "s/^\[\([A-Za-z_]*\)\]$/\1/p" $SCH | grep -vx -- -); do grep -q "^$m = " $OTR/lang/en.txt ||
  { echo "no $m"; exit 1; }; done; for p in $(awk "/^[A-Z]/ && \$3 ~ /^BAD_/ && \$2 !~ /^(int|text)\$/ {sub(/\\?\$/, \"\", \$2); print \$2}" $SCH | sort -u); do grep -q "^@$p " $SCH ||
  { echo "no @$p"; exit 1; }; done )'
ok "schema: the 802.1X identity and the times of the jobs use the same patterns as the schema" '[ "$(sed -n "s/^@eapid *//p" $SCH)" = "$(sed -n "s/^EAP_IDRE=.\(.*\).$/\1/p" /src/rootfs/opt/openthinrdp/lib/eap.sh)" ] &&
  [ "$(sed -n "s/^@time *//p" $SCH)" = "$(sed -n "s/^TIMERE=.\(.*\).$/\1/p" /src/rootfs/opt/openthinrdp/schedule.sh)" ]'
ok "schema: on/off and the anonymous data as the device reads them at run time (onoff, anon_level)" '( for v in on yes true 1 si sì attivo acceso ON off no x ""; do printf "SSH=%s\n" "$v" > "$T"; [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^SSH=//p")" = "$(case "$(echo "$v" | tr A-Z a-z)" in on|yes|true|1|si|sì|attivo|acceso) echo on ;; *) echo off ;; esac)" ] ||
  exit 1; done; for v in off no 0 false disattivato spento uit errors errori error errors-only fouten full; do printf "ANON_STATS=%s\n" "$v" > "$T"; [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^ANON_STATS=//p")" = "$(case "$v" in off|no|0|false|disattivato|spento|uit) echo off ;; errors|errori|error|errors-only|fouten) echo errors ;; full) echo full ;; esac)" ] ||
  exit 1; done )'
ok "schema: &fixed lists only keys of the settings, every key of the management folder and of who controls the device among them" '( F=$(sed -n "s/^&fixed //p" $SCH | tr " " "\n"); for k in $F; do { grep -q "^$k " $SCH ||
  cfg_keys | grep -qx $k || [[ $k == *_PASSWORD ]]; } ||
  { echo "not a key: $k"; exit 1; }; done; for k in MGMT_SHARE MGMT_PASSWORD CONFIG_SIGNED UPDATE_KEY SETTINGS_PIN_SHA256 SSH DEVICE_GROUP HOSTNAME; do echo "$F" | grep -qx $k ||
  { echo "missing: $k"; exit 1; }; done )'
ok "schema: without the file nothing is saved" '( mv $SCH $SCH.away; printf "TITLE=no-schema\n" > "$T"; o=$($OTR/save-config.sh "$T"); r=$?; mv $SCH.away $SCH; [ $r != 0 ] &&
  echo "$o" | grep -q "settings.schema missing" && [ "$(cfg TITLE)" != no-schema ] )'
# docs/configuration.md: every key in a table, with the default of defaults.conf when the row is about one key
docrow(){ awk -F'|' -v k="\`$1\`" '/^\| `/ && index($2, k) { print; exit }' /src/docs/configuration.md; }
ok "docs: every key of the settings has its row in docs/configuration.md, and its default there is the one of defaults.conf" '( for k in $(awk "/^[A-Z]/{print \$1}" $SCH); do r=$(docrow $k); [ -n "$r" ] ||
  { echo "no row: $k"; exit 1; }; c1=$(echo "$r" | cut -d"|" -f2); c2=$(echo "$r" | cut -d"|" -f3 | sed "s/^ *//; s/ *$//; s/^\`//; s/\`$//"); [ "$(echo "$c1" | grep -o "\`" | wc -l)" = 2 ] &&
  grep -q "^$k=" $OTR_DEFAULTS || continue; d=$(sed -n "s/^$k=//p" $OTR_DEFAULTS); [ "$c2" = "$d" ] || { echo "$k: docs \"$c2\", defaults \"$d\""; exit 1; }; done )'
# --- a release is complete: the version has its dated entry in the changelog, the newest entry is never behind it, and
# the one file per language (translations/, what translators get) holds the texts of the devices as they are now
VER=$(tr -d '[:space:]' < /src/VERSION); TOPV=$(sed -n 's/^## \([0-9][0-9.]*\).*/\1/p' /src/CHANGELOG.md | head -1)
ok "release: VERSION ($VER) has its dated entry in CHANGELOG.md, and the newest entry ($TOPV) is not older" 'grep -qE "^## ${VER//./\\.} \([0-9]{4}-[0-9]{2}-[0-9]{2}\)" /src/CHANGELOG.md &&
  [ "$(printf "%s\n%s\n" "$VER" "$TOPV" | sort -V | tail -1)" = "$TOPV" ]'
ok "release: every entry of CHANGELOG.md below the newest one is dated (a release that went out has its day)" '[ -z "$(grep "^## " /src/CHANGELOG.md | tail -n +2 | grep -vE "^## [0-9][0-9.]* \([0-9]{4}-[0-9]{2}-[0-9]{2}(, pre-release)?\)$")" ]'
# ShellCheck at the level of errors on every script of the devices, the images and the update package (its warnings
# are read by hand: the commas of FreeRDP options, "fi" the Finnish keyboard, globals of the kiosk across its files)
apt-get install -y -qq --no-install-recommends shellcheck >/dev/null 2>&1
SCF=$(cd /src && { find rootfs image management/publish -type f -name "*.sh"; grep -rlE "^#!/bin/(ba)?sh" rootfs/opt/openthinrdp rootfs/usr image --exclude="*.py" 2>/dev/null; } | sort -u)
ok "shellcheck: no error in the scripts of the devices, the images and the update package" '[ -n "$SCF" ] && (cd /src && shellcheck -s bash -S error $SCF) > /tmp/sc.out 2>&1 || { cat /tmp/sc.out | head -20; false; }'
# the one file of each language: every key once; a language has only keys of English; two keys never say the same
# sentence in every language (one text, said where it is needed).
trk(){ grep -oE '^[A-Za-z][A-Za-z0-9_]* =' /src/translations/$1.txt | cut -d' ' -f1; }
ok "translations: every key once in each file (small or capital letters alike: Windows reads them so), every key of a language one of English, and every key of English in every language" '( for f in /src/translations/*.txt; do l=$(basename $f .txt); [ -z "$(trk $l | sort -f | uniq -di)" ] ||
  { echo "twice in $l: $(trk $l | sort -f | uniq -di | head -3)"; exit 1; }; [ -z "$(comm -13 <(trk en | sort) <(trk $l | sort))" ] ||
  { echo "not in English, $l: $(comm -13 <(trk en | sort) <(trk $l | sort) | head -3)"; exit 1; }; [ -z "$(comm -23 <(trk en | sort) <(trk $l | sort))" ] ||
  { echo "missing from $l: $(comm -23 <(trk en | sort) <(trk $l | sort) | head -3)"; exit 1; }; done )'
trdup(){ ( cd /src/translations && LC_ALL=C awk '
  FNR == 1 { f = FILENAME; k = "" }
  /^[A-Za-z][A-Za-z0-9_]* = / { k = $1; T[k] = T[k] "\001" f "=" substr($0, length(k) + 4); next }
  /^[ \t]*\|/ { if (k != "") T[k] = T[k] "\n" $0; next }
  { k = "" }
  END { for (k in T) { if (T[k] in S) print S[T[k]], k; S[T[k]] = k } }' en.txt de.txt es.txt fr.txt it.txt nl.txt zh.txt ); }
ok "translations: no two keys with the same sentence in every language" 'd=$(trdup); [ -z "$d" ] || { echo "$d" | head -5; false; }'
ok "release: every file of translations/ says the version it holds the texts of (the newest entry of the changelog), in its heading" '( for f in /src/translations/*.txt; do sed "/^[^#]/q" "$f" | tr "\n" " " | grep -qF "Texts of OpenThinRDP $TOPV. " ||
  exit 1; done )'
# check-release.sh (after a release): the sha256 of a file read from the JSON of GitHub as it comes (the uploader of
# each file has fields of its own, a file may have no digest), and its ML-DSA check the one of the devices
CRS=/src/management/publish/check-release.sh
eval "$(xsed -n '/^digest(){/,/exit }.; }$/p' $CRS)"
printf '%s\n' '{"name": "v9", "assets": [ {"url": "u", "name": "a.tar.gz", "uploader": {"login": "x", "id": 1}, "size": 5,' \
  ' "digest": "sha256:'"$(printf 'a%.0s' $(seq 64))"'"}, {"name": "b.iso", "uploader": {"login": "x"}, "digest": null},' \
  ' {"name": "e.txt", "uploader": {"login": "x"}}, {"name": "c.zip", "digest": "sha256:'"$(printf 'c%.0s' $(seq 64))"'"} ]}' > /tmp/crs.json
ok "release: check-release.sh is valid bash and reads the sha256 of each file of a release, none when GitHub gives none" \
  'bash -n $CRS && [ "$(digest /tmp/crs.json a.tar.gz)" = "$(printf "a%.0s" $(seq 64))" ] && [ -z "$(digest /tmp/crs.json b.iso)" ] && [ "$(digest /tmp/crs.json c.zip)" = "$(printf "c%.0s" $(seq 64))" ] && [ -z "$(digest /tmp/crs.json d.zip)" ] && [ -z "$(digest /tmp/crs.json e.txt)" ]'
ok "release: check-release.sh checks ML-DSA with the pq_verify of the devices, against the project key: a good signature passes, another key's and a changed file fail" '( C=$(mktemp -d); trap "rm -rf $C" EXIT; mkdir $C/keys; OTR=/src/rootfs/opt/openthinrdp; OTR_ETC=/nonexistent; . $OTR/lib/signatures.sh
  eval "$(grep "^pq_ok()" $CRS)"; KEYS=$C/keys
  for n in project stranger; do openssl genpkey -algorithm ML-DSA-65 -out $C/$n.key 2>/dev/null && openssl pkey -in $C/$n.key -pubout -out $C/$n.pem 2>/dev/null || exit 1; done
  cp $C/project.pem $KEYS/openthinrdp-release-mldsa.pem; echo "version=9.9.9" > $C/L; cp $C/L $C/L2
  bash /src/management/publish/sign-mldsa.sh $C/project.key $C/L >/dev/null 2>&1 && bash /src/management/publish/sign-mldsa.sh $C/stranger.key $C/L2 >/dev/null 2>&1 || exit 1
  pq_ok $C/L $C/L.mldsa && ! pq_ok $C/L2 $C/L2.mldsa && echo more >> $C/L && ! pq_ok $C/L $C/L.mldsa )'
# the old save-config.sh against the new one, when given (tests/compare-save-config.sh)
[ -z "${OTR_COMPARE_OLD:-}" ] || . /src/tests/compare-save-config.sh

# the certificate authorities of the site in the system trust store: a copy that fails leaves the store as it was
CAB=$(mktemp -d); CAD=/usr/local/share/ca-certificates/openthinrdp; mkdir -p $OTR_ETC/ca; rm -rf $CAD $CAD.new
printf '#!/bin/sh\nexit 0\n' > $CAB/update-ca-certificates; chmod +x $CAB/update-ca-certificates
echo A > $OTR_ETC/ca/zz-test-a.crt; ( PATH=$CAB:$PATH; ca_trust ); ca_first=$(cat $CAD/zz-test-a.crt 2>/dev/null)
echo B > $OTR_ETC/ca/zz-test-b.crt; printf '#!/bin/sh\nexit 1\n' > $CAB/cp; chmod +x $CAB/cp
( PATH=$CAB:$PATH; ca_trust ); ca_rc=$?; ca_list=$(ls $CAD); ca_new=$(ls -d $CAD.new 2>/dev/null)
rm -f $CAB/cp; ( PATH=$CAB:$PATH; ca_trust ); ca_list2=$(ls $CAD | tr '\n' ' ')
rm -f $OTR_ETC/ca/zz-test-a.crt $OTR_ETC/ca/zz-test-b.crt; ( PATH=$CAB:$PATH; ca_trust ); ca_list3=$(ls $CAD 2>/dev/null)
rm -rf $CAB $CAD $CAD.new
ok "certificate authorities: a copy that fails leaves the trust store as it was (and no folder behind); once it works the new set is in; no files at all is an empty set" '[ "$ca_first" = A ] && [ $ca_rc = 1 ] && [ "$ca_list" = zz-test-a.crt ] && [ -z "$ca_new" ] &&
  [ "$ca_list2" = "zz-test-a.crt zz-test-b.crt " ] && [ -z "$ca_list3" ]'
# the central files come from Windows: central_conf strips CR and the UTF-8 mark of each file (wifi.sh says "central" by it)
printf '\xef\xbb\xbfWIFI_SSID=Office\r\nTITLE=x\r\n' > $OTR_LIB/central-zz1.conf; printf '\xef\xbb\xbfWIFI_SSID_2=Other\r\n' > $OTR_LIB/central-zz2.conf
cc_out=$(central_conf); rm -f $OTR_LIB/central-zz1.conf $OTR_LIB/central-zz2.conf
ok "central_conf: the central files as one text without CR and without the UTF-8 mark of any of them" '[ "$(grep -cx "WIFI_SSID=Office" <<< "$cc_out")" = 1 ] && grep -qx "WIFI_SSID_2=Other" <<< "$cc_out" && ! grep -q $(printf "\r") <<< "$cc_out"'
# the package policy names FreeRDP's packages as they are called (Debian: freerdp-x11, freerdp3-x11, libfreerdp3-3, libfreerdp-client3-3, libwinpr3-3)
ok "security updates: the blacklist covers freerdp, libfreerdp, libwinpr and winpr, matched from the start of the name" '( for p in freerdp libfreerdp libwinpr winpr; do grep -q "^ *\"^$p\";" /src/rootfs/etc/apt/apt.conf.d/52openthinrdp-security || exit 1; done )'
# --- the checks that guard the system, each with the stand-ins of the commands it calls: the check fails the run when its guard is taken out
G=/tmp/guards; rm -rf $G; mkdir -p $G/bin
cat > $G/bin/apt-get <<'EOS'
#!/bin/bash
if [ "$1" = -s ]; then   # the simulation
  [ -f /tmp/guards/simfail ] && { echo "E: the simulation failed" >&2; exit 100; }
  cat /tmp/guards/sim 2>/dev/null; exit 0
fi
echo "$*" >> /tmp/guards/real.log
EOS
printf '#!/bin/bash\necho "ii "\n' > $G/bin/dpkg-query
printf '#!/bin/bash\nprintf "Size: 1048576000\\nInstalled-Size: 100000\\n"\n' > $G/bin/apt-cache
cat > $G/bin/df <<'EOS'
#!/bin/bash
printf 'Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/x 1000 1 %s 1 /\n' "$(cat /tmp/guards/avail)"
EOS
cat > $G/bin/ethtool <<'EOS'
#!/bin/bash
[ "$1" = -s ] && { echo "$*" >> /tmp/guards/ethtool.log; exit 0; }
case "$1" in eth9) echo "Supports Wake-on: pumbg" ;; eth8) echo "Supports Wake-on: d" ;; esac
EOS
chmod +x $G/bin/*
ok "apt_purge_only: apt's simulation failing stops the removal (nothing is purged on a failed check); another package taken stops it; a clean one removes" '( export PATH=$G/bin:$PATH; . $OTR/lib/apt.sh
  : > $G/real.log; touch $G/simfail; o=$(apt_purge_only "" foo); [ $? = 1 ] && [[ $o == *"apt simulation failed"* ]] && [ ! -s $G/real.log ] || exit 1
  rm -f $G/simfail; printf "Purg foo [1] ()\nPurg bar [1] ()\n" > $G/sim; o=$(apt_purge_only "" foo); [ $? = 1 ] && [[ $o == *"would take bar"* ]] && [ ! -s $G/real.log ] || exit 1
  printf "Purg foo [1] ()\n" > $G/sim; apt_purge_only "" foo; [ $? = 0 ] && grep -q "purge -y -q foo" $G/real.log )'
ok "security-updates.sh room: no room on the disk for the updates = the run is refused (exit 1) and the event written once; room = exit 0" '( export PATH=$G/bin:$PATH; printf "Inst foo [1] (2 Debian-Security)\n" > $G/sim
  echo 1000 > $G/avail; : > $OTR_EVENTS; rm -f /run/openthinrdp-security-room; $OTR/security-updates.sh room; [ $? = 1 ] || exit 1; $OTR/security-updates.sh room; [ $? = 1 ] || exit 1
  [ "$(grep -c "Debian security updates wait" $OTR_EVENTS)" = 1 ] || exit 1
  echo 99999999 > $G/avail; $OTR/security-updates.sh room; r=$?; rm -f /run/openthinrdp-security-room; exit $r )'
ok "wol.sh: Wake-on-LAN is switched on for a wired adapter with a device behind it that supports it, nothing else" '( export PATH=$G/bin:$PATH; N=$G/net; mkdir -p $N/eth9/device $N/eth8/device $N/eth7; : > $G/ethtool.log
  NETSYS=$N $OTR/wol.sh > $G/wol.out; grep -qx "eth9: wake-on-lan on" $G/wol.out && [ "$(cat $G/ethtool.log)" = "-s eth9 wol g" ] )'
cat > $G/rdp-listen.py <<'EOS'
import socket, sys, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.5", 3389)); s.listen(5); open("/tmp/guards/listening", "w").close()
time.sleep(30)
EOS
ok "rdp_scan: the computers of the /24 that answer on port 3389 are listed (by address when no name leads back to it), the others not" '( . $OTR/lib/netif.sh; ipv4(){ echo 127.0.0.1; }; rm -f $G/listening; python3 $G/rdp-listen.py & P=$!
  for _ in $(seq 20); do [ -f $G/listening ] && break; sleep 0.25; done; o=$(rdp_scan); kill $P 2>/dev/null; [ "$o" = 127.0.0.5 ] )'
cat > $G/bin/dpkg-query.wl <<'EOS'
#!/bin/bash
case "$*" in
  *Package*) n=$(cat /tmp/guards/pk.n 2>/dev/null || echo 0); echo $((n + 1)) > /tmp/guards/pk.n; echo a; [ "$n" -ge 1 ] && echo newpkg ;;
  *Status-Abbrev*) echo "ii " ;;
  *Version*) echo 1.0-1 ;;
esac
EOS
printf '#!/bin/bash\n[ "$1" = status ] && echo "broadcom-sta, 1.0, 9.9-test, x86_64: installed"\nexit 0\n' > $G/bin/dkms; printf '#!/bin/bash\nexit 0\n' > $G/bin/depmod; chmod +x $G/bin/dkms $G/bin/depmod $G/bin/dpkg-query.wl
wlrun(){ rm -rf /usr/lib/modules/9.9-test; mkdir -p /usr/lib/modules/9.9-test/updates; echo wl > /usr/lib/modules/9.9-test/updates/wl.ko; : > $G/real.log; rm -f $G/pk.n; printf '%s' "$1" > $G/sim
  ( export PATH=$G/bin:$PATH; mkdir -p $G/b2; cp $G/bin/dpkg-query.wl $G/b2/dpkg-query; cp $G/bin/apt-get $G/bin/apt-cache $G/bin/dkms $G/bin/depmod $G/b2/; PATH=$G/b2:$PATH $OTR/wl-build.sh 9.9-test > $G/wl.out 2>&1 ); echo $? > $G/wl.rc; rm -rf /usr/lib/modules/9.9-test; }
wlrun $'Purg newpkg [1] ()\nPurg other [1] ()\n'; cp $G/real.log $G/wl-refused.log; cp $G/wl.out $G/wl-refused.out
wlrun $'Purg newpkg [1] ()\n'; cp $G/real.log $G/wl-clean.log
ok "wl-build.sh: the packages the build added are purged only with nothing else apt would take with them (checked first in its simulation); another package taken leaves them and says so" '! grep -q purge $G/wl-refused.log && grep -q "the packages the build added stayed: apt would take other" $G/wl-refused.out && grep -q "purge -y -q newpkg" $G/wl-clean.log'
ok "wl-build.sh: a kernel name that is not one folder name is refused" '! $OTR/wl-build.sh "6.1/../.." >/dev/null 2>&1 && [ "$($OTR/wl-build.sh "6.1/../.." 2>&1 | tail -1)" = "usage: wl-build.sh new | KERNEL" ]'
ok "sudoers: every command of the kiosk is listed with its arguments (\"\" = none, a word, or * checked by the script), none bare" '[ -z "$(grep "^kiosk ALL" /src/rootfs/etc/sudoers.d/openthinrdp | sed "s/^[^:]*: //" | tr "," "\n" | sed "s/^ *//" | grep -E "^[^ ]+$")" ]'
# a password with a newline inside comes back whole (store and get agree), and the file for the store is made in /run
t_rem_nl(){ ( . $OTR/lib/secrets.sh; cp $OTR_CONF /tmp/conf.rn; printf "REMEMBER_PASSWORD=on\nDEFAULT_USER=anna\n" > $OTR_CONF; rm -f $(secret_path rdp-login)
  pw=$(printf "ab\ncd"); printf "%s" "$pw" | $OTR/remember.sh store anna; g=$($OTR/remember.sh get); $OTR/remember.sh forget; cp /tmp/conf.rn $OTR_CONF; rm -f /tmp/conf.rn
  [ "$g" = "$(printf 'anna\tab\ncd')" ] ); }
ok "remember.sh: a password with a newline inside comes back whole" 't_rem_nl'
# a store that fails halfway (nothing can be written where the secret goes): the file made for it, in /run, is removed
ok "remember.sh: the file made for the store is in /run (memory), and removed also when the store fails" '( . $OTR/lib/secrets.sh; B=$(mktemp -d); printf "#!/bin/sh\nf=\$(/usr/bin/mktemp \"\$@\"); echo \"\$f\" >> $B/made; echo \"\$f\"\n" > $B/mktemp; for c in mv cp install; do printf "#!/bin/sh\nexit 1\n" > $B/$c; done; chmod +x $B/*
  printf "REMEMBER_PASSWORD=on\nDEFAULT_USER=anna\n" > $OTR_CONF; rm -f $(secret_path rdp-login); printf secret | PATH=$B:$PATH $OTR/remember.sh store anna >/dev/null 2>&1
  f=$(head -1 $B/made); [ "${f%/*}" = /run ] && [ ! -e "$f" ]; r=$?; /bin/rm -rf $B; exit $r )' 
# save-config.sh for the kiosk: a link is not followed
t_cfg_link(){ f=$(kf "TITLE=x\n"); ln -sf $f /tmp/kf.lnk; chown -h kiosk: /tmp/kf.lnk; o=$(asK $OTR/save-config.sh /tmp/kf.lnk --print); r=$?; rm -f /tmp/kf.lnk $f; [ $r != 0 ] && [ -z "$(grep -c TITLE <<< "$o" | grep -v '^0$')" ]; }
ok "save-config.sh for the kiosk: a link to a file is refused, never followed" 't_cfg_link'
rm -rf $KFD; unset -f asK kf
