#!/bin/bash
# An update cut off (power, a reset) before it was done: openthinrdp-update-resume.service runs this at the next start,
# before the screen of the kiosk. What runs is the copy the update made in /var/lib/openthinrdp/update (lib/resume.sh),
# and it uses nothing of /opt/openthinrdp, which may be half old and half new: the package, complete on the disk, is
# installed again, and the device restarts. At most 5 starts; after that the updater of the device takes it up.
LIB=/var/lib/openthinrdp
LOG=/var/log/openthinrdp
U=$LIB/update
M=$U/unfinished
[ -f "$M" ] || exit 0
# under the lock of the log, as every line of it (lib/common.sh)
say() {
  {
    flock -w 5 9
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&9
  } 9>>"$LOG/events.log"
}
P=""
# not read is not "its package is gone": the mark stays
{ read -r P <"$M"; } 2>/dev/null || {
  say "software update: cut off, its mark cannot be read: tried again at the next start"
  exit 1
}
[ -n "$P" ] && [ -f "$P/install.sh" ] || {
  say "software update: cut off, its package is gone: left to the updater"
  rm -f "$M" "$M.tries"
  exit 0
}
N=$(cat "$M.tries" 2>/dev/null)
[[ $N =~ ^[0-9]{1,3}$ ]] || N=0
if [ "$N" -ge 5 ]; then
  say "software update: cut off and not finished in 5 starts, left to the updater"
  rm -f "$M" "$M.tries"
  exit 0
fi
echo $((N + 1)) >"$M.tries"
sync
V=""
{ read -r V <"$P/VERSION"; } 2>/dev/null
say "software update ${V:-unknown}: it was cut off, finishing it now"
# (an install.sh of another release knows nothing of this start: nothing it starts is waited for, which would wait
# for this very unit)
systemctl() { command systemctl --no-block "$@"; }
export -f systemctl
(cd "$P" && OTR_RESUME=1 timeout 1500 bash ./install.sh) >>"$LOG/update-resume.log" 2>&1
rc=$?
[ $rc = 0 ] || {
  say "software update ${V:-unknown}: finishing it failed (code $rc), tried again at the next start"
  exit 1
}
if [ -n "$V" ] && [ -d "$P/rootfs/opt/openthinrdp/otr" ]; then
  # the same end as any install, by the code just installed, whole now (otr/updates/install.py)
  /opt/openthinrdp/run updates.main installed "$V" "$P" >>"$LOG/update-resume.log" 2>&1
elif [ -n "$V" ]; then
  # a release before 0.5.0 (also the step through 0.4.4): what its own updater wrote
  echo "$V" >"$LIB/update-version"
  echo "up to date: $V ($(date '+%d/%m %H:%M'))" >"$U/status"
  rm -rf "$U"/pkg-* "$U"/attempts-* "$U"/*.tar.gz
fi
# the step through 0.4.4: what it unpacked, not needed once installed
rm -rf "$U"/bridge
rm -f "$M" "$M.tries"
sync
say "software update ${V:-unknown}: finished, restarting"
systemctl reboot
