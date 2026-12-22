#!/bin/bash
# Status of this device in the management folder (MGMT_SHARE), and everything that comes back from it.
# Runs as root every 5 minutes, at boot and at every new event (openthinrdp-report.timer / .path).
#   status\<hostname>.txt          status (KEY=value) + last errors and events
#   status\<hostname>-events.log   event log
#   status\SUMMARY.csv             one line per device, rewritten by whoever reports
#   config\common.conf, config\<hostname>.conf, config\authorized_keys   central settings (central-apply.sh)
#   config\branding\, config\branding\<hostname>\   logo and background picture (branding.sh)
#   updates\                       signed updates (auto-update.sh)
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/netif.sh"
. "$OTR/lib/secrets.sh"
. "$OTR/lib/usb.sh"
CRED=$(secret_path smb.cred)
LOG=$OTR_LOG/report.log
OUT=/run/openthinrdp-status.txt
MNT=/run/openthinrdp-share
mkdir -p "$OTR_LOG" "$OTR_LIB"
# one report at a time (a run by hand over SSH can overlap the timer's); the second one leaves at once
exec 8>"$OTR_LIB/report.lock"; flock -n 8 || exit 0

H=$(hostname)
IF=$(main_nic)
# the VPN first: outside the office the management folder is reached through it
[ "$(cfg VPN)" != off ] && "$OTR/vpn.sh" check
RS=$(cfg MGMT_SHARE)
SHARE=$(echo "$RS" | tr '\\' '/')
IPC=$(nic_ipv4 "$IF")
# no address on the main adapter: the one of the default route (the device is reachable there)
if [ -z "$IPC" ]; then R=$(route_nic); [ -n "$R" ] && IPC=$(nic_ipv4 "$R") && [ -n "$IPC" ] && IF=$R; fi
# a remote session open and its user (lib/common.sh otr_session)
INS=0; SU=$(otr_session) && INS=1
# the status file ($OUT): lib/report-status.sh
. "$OTR/lib/report-status.sh"
# the parts that work with the management folder: one file each, run below with the folder mounted
for f in send trust lang settings ca keys summary; do . "$OTR/lib/report-$f.sh"; done

# event log: keep the last 2000 lines. The same file (its owner, the kiosk, writes it too), under the lock of ev
if [ -f "$OTR_EVENTS" ] && [ "$(wc -l < "$OTR_EVENTS")" -gt 3000 ]; then
  { flock -w 10 9 && tail -n 2000 "$OTR_EVENTS" > "$OTR_EVENTS.tmp" && cat "$OTR_EVENTS.tmp" > "$OTR_EVENTS"; } 9>>"$OTR_EVENTS"
  rm -f "$OTR_EVENTS.tmp"
fi

if [ -z "$RS" ]; then echo "$(date '+%F %T') no management folder: status only in $OUT" > "$LOG"
elif [ ! -f "$CRED" ]; then echo "$(date '+%F %T') no credentials in $CRED: status only in $OUT" > "$LOG"
else
  # root only: the folder holds the Wi-Fi key and the passwords of the site, and the files of every other device
  mkdir -p "$MNT"; mountpoint -q "$MNT" || chmod 700 "$MNT"
  mnt(){ cifs_mount "$SHARE" "$MNT" "$CRED" 2>>"$LOG"; }
  mountpoint -q "$MNT" || mnt
  # Right after boot (the first event starts this) the network may be up before names resolve: wait for the name of
  # the server up to 30 s and try once more, instead of reading the central settings only 5 minutes later
  if ! mountpoint -q "$MNT" && [ "$(cut -d. -f1 /proc/uptime)" -lt 180 ]; then
    sh=${SHARE#//}; sh=${sh%%/*}
    for _ in $(seq 15); do getent hosts "$sh" >/dev/null && break; sleep 2; done
    mnt
  fi
  if mountpoint -q "$MNT"; then
    report_send
    report_trust
    report_lang
    report_settings
    report_ca
    report_keys
    # the pictures: as the files of config\ (nothing new while no valid manifest holds, the ones in use stay)
    [ "$MODE" = hold ] || OTR_CENTRAL_MODE=$MODE OTR_MANIFEST=$PRIV/manifest.tab OTR_SIGN_KEY=$SK "$OTR/branding.sh" sync "$MNT"
    report_summary
    # signed updates in updates\ (copied now, while the folder is mounted; the install runs in the background)
    [ "$(cfg UPDATE_FROM)" = share ] && "$OTR/auto-update.sh" check "$MNT"
    # the signed security notice, copied into updates\notice\ by the manager (a device with a folder never asks GitHub)
    [ "$(cfg UPDATE_FROM)" = off ] || "$OTR/auto-update.sh" check-notice "$MNT"
    umount "$MNT"
  else
    echo "$(date '+%F %T') ERROR: management folder $SHARE not reachable" >> "$LOG"
  fi
fi
# software updates from GitHub (asked at most every 3 hours), or none
case "$(cfg UPDATE_FROM)" in
  github) "$OTR/auto-update.sh" check-github ;;
  # (and no band of a newer version or of a security notice stays on the sign-in screen)
  off)    mkdir -p "$OTR_LIB/update"; echo "software updates off (UPDATE_FROM=off)" > "$OTR_LIB/update/status"; rm -f /run/openthinrdp-newer /run/openthinrdp-notice ;;
esac
# the signed security notice of the project (lib/notice.sh): from GitHub on a device without a management folder (which
# only publishes again the notice it has when it has one), not where the updates are off. The folder's own is read above.
[ "$(cfg UPDATE_FROM)" = off ] || "$OTR/auto-update.sh" check-notice
# The anonymous counts in a unit of their own: this script runs as a oneshot service, and when it ends systemd stops
# every process it started (KillMode=control-group), so counts started in the background would never get out.
# Without systemd (tests, a container) they run in the background. $1: the setting decided now
stats_start(){
  if [ -d /run/systemd/system ] && command -v systemd-run >/dev/null 2>&1 &&
     systemd-run --no-block --quiet --collect --unit="openthinrdp-stats-$$-$RANDOM" ${1:+--setenv=OTR_STATS_ANON=$1} "$OTR/stats.sh" >/dev/null 2>&1; then
    return 0
  fi
  OTR_STATS_ANON=$1 setsid "$OTR/stats.sh" < /dev/null > /dev/null 2>&1 8>&- &
}
# a new device (it never sent its counts and never took the central settings): its first anonymous counts with its own
# settings, before those of the site arrive; a device that already has the central settings follows them, also after
# an update (docs/privacy.md says so)
[ -f "$OTR_LIB/stats-sent" ] || [ -f "$OTR_LIB/central-common.conf" ] || stats_start "$(cfg ANON_STATS)"
# apply the central settings (also when the folder does not answer: the last good copy is used). Not while an
# update is installing: with half the files new and half old, a valid setting could be rejected; the next run, at
# most 5 minutes later, applies it.
updating || "$OTR/central-apply.sh"
# boot splash: always the image's own
"$OTR/branding.sh" splash
# anonymous data for the project (ANON_STATS full or errors; stats.sh decides what is due): apart, a slow internet never holds the report
stats_start ""
exit 0
