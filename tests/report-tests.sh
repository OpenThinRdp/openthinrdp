# Tests of report.sh against a management folder that is a directory (mountpoint and umount are fakes at the front of
# PATH, the folder is a symlink where report.sh mounts it), and of the one-time move of a management folder found by an old version in the domain
# into the settings (boot.sh). Sourced by run-tests.sh; it leaves the settings and the folders as it found them.
cfg_unload   # the settings read from the files again (an earlier test may have kept them in memory)
RT=$(mktemp -d); mkdir -p "$RT/bin" "$RT/folder"
printf '#!/bin/sh\nexit 0\n' > "$RT/bin/mountpoint"; printf '#!/bin/sh\nexit 0\n' > "$RT/bin/umount"
printf '#!/bin/sh\necho "mount $*" >> %s/mount.calls\nexit 1\n' "$RT" > "$RT/bin/mount"; chmod +x "$RT/bin"/*
RCF=$(. $OTR/lib/secrets.sh; secret_path smb.cred); mkdir -p "$(dirname "$RCF")"; [ -f "$RCF" ] && cp -p "$RCF" "$RT/cred.keep"; printf 'username=svc\npassword=x\n' > "$RCF"
# the central settings the earlier tests left would answer for MGMT_SHARE
mkdir "$RT/central"; mv $OTR_LIB/central-*.conf "$RT/central/" 2>/dev/null
cp -a "$OTR_CONF" "$RT/conf.keep" 2>/dev/null; [ -e /run/openthinrdp-share ] && mv /run/openthinrdp-share "$RT/share.keep"; ln -s "$RT/folder" /run/openthinrdp-share
RH=$(hostname); RST=$RT/folder/status
rrun(){ printf 'MGMT_SHARE=//fs/folder\n' > "$OTR_CONF"; PATH=$RT/bin:$PATH $OTR/report.sh >/dev/null 2>&1; }
rm -f $OTR_LIB/events-sent; echo "2026-01-01 00:00:00 first event" > $OTR_EVENTS
rrun; rrun
ok "report.sh: the status file and the event log are in the folder after a run" '[ -s "$RST/$RH.txt" ] && cmp -s "$RST/$RH-events.log" $OTR_EVENTS'
# the second run settled what report.sh itself writes to the log; from here the log is only changed by the test
touch -d 2020-01-01 "$RST/$RH.txt" "$RST/$RH-events.log"; rrun
ok "report.sh: the status file is copied at every run (the manager reads its time as the last time the device was seen)" '[ "$(stat -c %Y "$RST/$RH.txt")" -gt "$(date -d 2021-01-01 +%s)" ]'
ok "report.sh: the event log is not copied again when it did not change since the last copy to the folder" '[ "$(stat -c %Y "$RST/$RH-events.log")" = "$(date -d 2020-01-01 +%s)" ]'
echo "2026-01-01 00:00:01 second event" >> $OTR_EVENTS; touch -d 2020-01-01 "$RST/$RH-events.log"; rrun
ok "report.sh: the event log is copied when it changed" 'cmp -s "$RST/$RH-events.log" $OTR_EVENTS && [ "$(stat -c %Y "$RST/$RH-events.log")" -gt "$(date -d 2021-01-01 +%s)" ]'
rm -f "$RST/$RH-events.log"; rrun
ok "report.sh: the event log is copied when the copy in the folder is gone" 'cmp -s "$RST/$RH-events.log" $OTR_EVENTS'
head -c 10 $OTR_EVENTS > "$RST/$RH-events.log"; touch -d 2020-01-01 "$RST/$RH-events.log"; rrun
ok "report.sh: the event log is copied when the copy in the folder has another size" 'cmp -s "$RST/$RH-events.log" $OTR_EVENTS'
printf '1\nSOFTWARE=fake\n' > $OTR_LIB/update-version; rrun
ok "status file: a line break in a value adds no line of its own" 'grep -qx "UPDATE_VERSION=1SOFTWARE=fake" "$RST/$RH.txt" && ! grep -qx SOFTWARE=fake "$RST/$RH.txt"'
rm -f $OTR_LIB/update-version
rm -f $OTR_LIB/events-sent; touch -d 2020-01-01 "$RST/$RH-events.log"; rrun
ok "report.sh: without the stamp of the last copy the log is copied once, and the stamp is written" '[ "$(stat -c %Y "$RST/$RH-events.log")" -gt "$(date -d 2021-01-01 +%s)" ] && [ -s $OTR_LIB/events-sent ]'
# the folder is not looked for in the domain any more: no folder in the settings, only the credentials, nothing is mounted
rm -f "$RT/mount.calls" $OTR_LIB/share-from-domain; : > $OTR_LOG/report.log; : > "$OTR_CONF"; PATH=$RT/bin:$PATH $OTR/report.sh >/dev/null 2>&1
ok "report.sh: no folder in the settings and an account in the credentials: nothing is mounted, no folder is looked for in the domain" '[ ! -e "$RT/mount.calls" ] &&
  [ ! -e $OTR_LIB/share-from-domain ] && grep -q "no management folder" $OTR_LOG/report.log'
rm -f /run/openthinrdp-share; [ -e "$RT/share.keep" ] && mv "$RT/share.keep" /run/openthinrdp-share; rm -rf "$RT/folder"
if [ -f "$RT/conf.keep" ]; then cp -a "$RT/conf.keep" "$OTR_CONF"; else : > "$OTR_CONF"; fi
rm -f $OTR_LIB/events-sent "$RCF"; [ -f "$RT/cred.keep" ] && cp -p "$RT/cred.keep" "$RCF"

# --- boot.sh: a folder found in the domain by an earlier version becomes the setting, once (the real block of boot.sh)
MIG=$(sed -n '/^if \[ -f "\$OTR_LIB\/share-from-domain" \]; then$/,/^fi$/p' $OTR/boot.sh)
mig(){ ( eval "$MIG" ); }
ok "boot.sh has the move of the folder found in the domain" '[ -n "$MIG" ] && printf "%s\n" "$MIG" | grep -q "save-config.sh"'
: > "$OTR_CONF"; : > $OTR_EVENTS; printf '%s\r\n' '\\fs\Share\Devices' > $OTR_LIB/share-from-domain; mig
ok "boot.sh: no folder in the settings and one found in the domain: it becomes MGMT_SHARE, is said in the events, the file goes" '[ "$(cfg MGMT_SHARE)" = "\\\\fs\\Share\\Devices" ] &&
  [ ! -e $OTR_LIB/share-from-domain ] && grep -q "management folder .* kept as a setting" $OTR_EVENTS'
: > $OTR_EVENTS; mig
ok "boot.sh: at the next start nothing is done again" '[ "$(cfg MGMT_SHARE)" = "\\\\fs\\Share\\Devices" ] && [ ! -s $OTR_EVENTS ]'
printf 'MGMT_SHARE=//fs/own\n' > "$OTR_CONF"; echo '//fs/other/folder' > $OTR_LIB/share-from-domain; mig
ok "boot.sh: a folder already in the settings is not replaced; the old file goes" '[ "$(cfg MGMT_SHARE)" = "//fs/own" ] && [ ! -e $OTR_LIB/share-from-domain ]'
: > "$OTR_CONF"; echo 'not a folder; reboot' > $OTR_LIB/share-from-domain; mig
ok "boot.sh: a file that holds no folder is dropped, nothing is set" '[ -z "$(cfg MGMT_SHARE)" ] && [ ! -e $OTR_LIB/share-from-domain ]'
if [ -f "$RT/conf.keep" ]; then cp -a "$RT/conf.keep" "$OTR_CONF"; else : > "$OTR_CONF"; fi
rm -f $OTR_LIB/central-*.conf; mv "$RT"/central/* $OTR_LIB/ 2>/dev/null
: > $OTR_EVENTS; rm -rf "$RT"

# --- report.sh: the SSH keys of the management folder (the real block of report.sh, with its helpers as stand-ins)
AKB=$(sed -n '/^    # SSH keys of the administrators: config/,$p' $OTR/lib/report-keys.sh | sed '$d')
akrun(){ ( OTR=$RT/akotr; OTR_ETC=$RT/aketc; OTR_LIB=$RT/aklib; MNT=$RT/akmnt; MODE=normal; SIGNED=${AKSIGNED-0}
    take(){ echo "$MNT/$1"; }; signed_ok(){ return 0; }; unsigned(){ :; }; gone_keep(){ return 1; }; eval "$AKB" ) >/dev/null 2>&1; }
mkdir -p $RT/akotr $RT/aketc $RT/aklib $RT/akmnt/config; printf '#!/bin/sh\necho x >> %s/apply.calls\n' "$RT" > $RT/akotr/apply.sh; chmod +x $RT/akotr/apply.sh
ok "report.sh has the block of the SSH keys of the folder" '[ -n "$AKB" ] && printf "%s\n" "$AKB" | grep -q "authorized_keys.new"'
echo "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOldKeyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx old" > $RT/aketc/authorized_keys
cp $RT/aketc/authorized_keys $RT/ak.old
printf '# nothing here is a key\nnot a key line\n' > $RT/akmnt/config/authorized_keys; akrun
ok "report.sh: a signed authorized_keys with no valid key line keeps the keys in use (the administrators are not locked out)" 'cmp -s $RT/aketc/authorized_keys $RT/ak.old && [ -s $RT/aketc/authorized_keys ]'
printf 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINewKeyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx new\n' > $RT/akmnt/config/authorized_keys; akrun
ok "report.sh: a signed authorized_keys with a valid key line replaces the keys in use" 'grep -q " new$" $RT/aketc/authorized_keys && ! grep -q " old$" $RT/aketc/authorized_keys'
KEYA='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKeyAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx a'
KEYB='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKeyBxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx b'
printf '%s\n%s\n' "$KEYA" "$KEYB" > $RT/akmnt/config/authorized_keys; akrun
ok "report.sh: a file with two valid keys installs exactly those two lines" '[ "$(wc -l < $RT/aketc/authorized_keys)" = 2 ] && grep -qx "$KEYA" $RT/aketc/authorized_keys && grep -qx "$KEYB" $RT/aketc/authorized_keys'
rm -f $RT/akmnt/config/authorized_keys; akrun
ok "report.sh: a file missing from an unsigned folder does not revoke the keys at the first report" 'grep -qx "$KEYA" $RT/aketc/authorized_keys && [ -f $RT/aklib/authorized_keys.gone ]'
akrun
ok "report.sh: missing at two reports in a row, the keys go back to the ones of the image" 'grep -q " old$" $RT/aketc/authorized_keys && ! grep -q " a$" $RT/aketc/authorized_keys'
printf '%s\n' "$KEYA" > $RT/akmnt/config/authorized_keys; akrun; rm -f $RT/akmnt/config/authorized_keys; AKSIGNED=1 akrun
ok "report.sh: with signing on, a file the signed manifest no longer lists revokes at once" 'grep -q " old$" $RT/aketc/authorized_keys'
printf '%s\n' "$KEYB" | iconv -f UTF-8 -t UTF-16 > $RT/akmnt/config/authorized_keys; akrun
ok "report.sh: a file saved as UTF-16 is read, not taken as empty" 'grep -qx "$KEYB" $RT/aketc/authorized_keys'
rm -rf $RT/akotr $RT/aketc $RT/aklib $RT/akmnt $RT/ak.old $RT/apply.calls
