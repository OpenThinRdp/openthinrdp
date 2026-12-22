#!/bin/bash
# An update cut off (power, a reset) before it was done: openthinrdp-update-resume.service runs this at the next start,
# before the screen of the kiosk. What runs is the copy the update made in /var/lib/openthinrdp/update (lib/resume.sh),
# and it uses nothing of /opt/openthinrdp, which may be half old and half new: the package, complete on the disk, is
# installed again, and the device restarts. At most 5 starts; after that the updater of the device takes it up.
U=${OTR_LIB:-/var/lib/openthinrdp}/update
M=$U/unfinished
[ -f "$M" ] || exit 0
say(){ printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "${OTR_LOG:-/var/log/openthinrdp}/events.log"; }
P=""; { read -r P < "$M"; } 2>/dev/null
[ -n "$P" ] && [ -f "$P/install.sh" ] || { rm -f "$M" "$M.tries"; exit 0; }
N=$(cat "$M.tries" 2>/dev/null); [[ $N =~ ^[0-9]{1,3}$ ]] || N=0
if [ "$N" -ge 5 ]; then say "software update: cut off and not finished in 5 starts, left to the updater"; rm -f "$M" "$M.tries"; exit 0; fi
echo $((N + 1)) > "$M.tries"; sync
V=""; { read -r V < "$P/VERSION"; } 2>/dev/null
say "software update ${V:-unknown}: it was cut off, finishing it now"
# (an install.sh of another release knows nothing of this start: nothing it starts is waited for, which would wait
# for this very unit)
systemctl(){ command systemctl --no-block "$@"; }; export -f systemctl
( cd "$P" && OTR_RESUME=1 timeout 1500 bash ./install.sh ) >> "${OTR_LOG:-/var/log/openthinrdp}/update-resume.log" 2>&1
rc=$?
[ $rc = 0 ] || { say "software update ${V:-unknown}: finishing it failed (code $rc), tried again at the next start"; exit 1; }
if [ -n "$V" ]; then
  echo "$V" > "${OTR_LIB:-/var/lib/openthinrdp}/update-version"
  echo "up to date: $V ($(date '+%d/%m %H:%M'))" > "$U/status"
  rm -rf "$U"/pkg-* "$U"/attempts-* "$U"/*.tar.gz
fi
rm -f "$M" "$M.tries"; sync
say "software update ${V:-unknown}: finished, restarting"
systemctl reboot
