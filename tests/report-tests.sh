# Tests of report.run against a management folder that is a directory (mountpoint and umount are fakes at the front of
# PATH, the folder is a symlink where report.run mounts it). Sourced by run-tests.sh; it leaves the settings and the
# folders as it found them.
RT=$(mktemp -d)
mkdir -p "$RT/bin" "$RT/folder"
printf '#!/bin/sh\nexit 0\n' >"$RT/bin/mountpoint"
printf '#!/bin/sh\nexit 0\n' >"$RT/bin/umount"
printf '#!/bin/sh\necho "mount $*" >> %s/mount.calls\nexit 1\n' "$RT" >"$RT/bin/mount"
chmod +x "$RT/bin"/*
RCF=$OTR_ETC/smb.cred
mkdir -p "$(dirname "$RCF")"
[ -f "$RCF" ] && cp -p "$RCF" "$RT/cred.keep"
printf 'username=svc\npassword=x\n' >"$RCF"
# the central settings the earlier tests left would answer for MGMT_SHARE
mkdir "$RT/central"
mv $OTR_LIB/central-*.conf "$RT/central/" 2>/dev/null
cp -a "$OTR_CONF" "$RT/conf.keep" 2>/dev/null
[ -e /run/openthinrdp-share ] && mv /run/openthinrdp-share "$RT/share.keep"
ln -s "$RT/folder" /run/openthinrdp-share
RH=$(hostname)
RST=$RT/folder/status
rrun() {
  printf 'MGMT_SHARE=//fs/folder\n' >"$OTR_CONF"
  PATH=$RT/bin:$PATH $OTR/run report.run >/dev/null 2>&1
}
rm -f $OTR_LIB/events-sent
echo "2026-01-01 00:00:00 first event" >$OTR_EVENTS
rrun
rrun
ok "report.run: the status file and the event log are in the folder after a run" '[ -s "$RST/$RH.txt" ] &&
  cmp -s "$RST/$RH-events.log" $OTR_EVENTS'
# the second run settled what report.run itself writes to the log; from here the log is only changed by the test
touch -d 2020-01-01 "$RST/$RH.txt" "$RST/$RH-events.log"
rrun
ok "report.run: the status file is copied at every run (the manager reads its time as the last time the device was seen)" \
  '[ "$(stat -c %Y "$RST/$RH.txt")" -gt "$(date -d 2021-01-01 +%s)" ]'
ok "report.run: the event log is not copied again when it did not change since the last copy to the folder" \
  '[ "$(stat -c %Y "$RST/$RH-events.log")" = "$(date -d 2020-01-01 +%s)" ]'
echo "2026-01-01 00:00:01 second event" >>$OTR_EVENTS
touch -d 2020-01-01 "$RST/$RH-events.log"
rrun
ok "report.run: the event log is copied when it changed" 'cmp -s "$RST/$RH-events.log" $OTR_EVENTS &&
  [ "$(stat -c %Y "$RST/$RH-events.log")" -gt "$(date -d 2021-01-01 +%s)" ]'
rm -f "$RST/$RH-events.log"
rrun
ok "report.run: the event log is copied when the copy in the folder is gone" 'cmp -s "$RST/$RH-events.log" $OTR_EVENTS'
head -c 10 $OTR_EVENTS >"$RST/$RH-events.log"
touch -d 2020-01-01 "$RST/$RH-events.log"
rrun
ok "report.run: the event log is copied when the copy in the folder has another size" \
  'cmp -s "$RST/$RH-events.log" $OTR_EVENTS'
printf '1\nSOFTWARE=fake\n' >$OTR_LIB/update-version
rrun
ok "status file: a line break in a value adds no line of its own" \
  'grep -qx "UPDATE_VERSION=1SOFTWARE=fake" "$RST/$RH.txt" && ! grep -qx SOFTWARE=fake "$RST/$RH.txt"'
rm -f $OTR_LIB/update-version
rm -f $OTR_LIB/events-sent
touch -d 2020-01-01 "$RST/$RH-events.log"
rrun
ok "report.run: without the stamp of the last copy the log is copied once, and the stamp is written" \
  '[ "$(stat -c %Y "$RST/$RH-events.log")" -gt "$(date -d 2021-01-01 +%s)" ] && [ -s $OTR_LIB/events-sent ]'
# the folder is not looked for in the domain any more: no folder in the settings, only the credentials, nothing is
# mounted
rm -f "$RT/mount.calls" $OTR_LIB/share-from-domain
: >$OTR_LOG/report.log
: >"$OTR_CONF"
PATH=$RT/bin:$PATH $OTR/run report.run >/dev/null 2>&1
ok "report.run: no folder in the settings and an account in the credentials: nothing is mounted, no folder is looked for in the domain" \
  '[ ! -e "$RT/mount.calls" ] &&
  [ ! -e $OTR_LIB/share-from-domain ] && grep -q "no management folder" $OTR_LOG/report.log'
rm -f /run/openthinrdp-share
[ -e "$RT/share.keep" ] && mv "$RT/share.keep" /run/openthinrdp-share
rm -rf "$RT/folder"
if [ -f "$RT/conf.keep" ]; then cp -a "$RT/conf.keep" "$OTR_CONF"; else : >"$OTR_CONF"; fi
rm -f $OTR_LIB/events-sent "$RCF"
[ -f "$RT/cred.keep" ] && cp -p "$RT/cred.keep" "$RCF"
rm -f $OTR_LIB/central-*.conf
mv "$RT"/central/* $OTR_LIB/ 2>/dev/null
: >$OTR_EVENTS
rm -rf "$RT"
