#!/bin/bash
# Automatic updates: Debian SECURITY updates only, FreeRDP excluded (it is updated by hand, after testing). Never during
# boot (20-30 minutes later, then every 12 hours, lowest priority), never an automatic reboot. On/off: SECURITY_UPDATES
# in the settings, applied by apply.sh (20auto-upgrades and the timers). The rest is in files of the system, copied by
# the image and by every update (0.4.5; before, this script wrote them): /etc/apt/apt.conf.d/52openthinrdp-security
# (the origins, FreeRDP left out, the downloads emptied) and the drop-ins of apt-daily and apt-daily-upgrade in
# /etc/systemd/system (the timing, the priority, the check below, then Broadcom's Wi-Fi driver for a new
# kernel: wl-build.sh new). No "apt-mark hold" on FreeRDP: a manual
# "apt full-upgrade" must still be able to update it.
#   security-updates.sh room   before each run of Debian's updates (ExecCondition of apt-daily-upgrade.service): is
#                              there room on the disk for them? unattended-upgrades checks nothing, and a disk that
#                              fills up in the middle of dpkg leaves half-installed packages (#271)
[ "${1:-}" = room ] || { echo "usage: security-updates.sh room" >&2; exit 2; }
. /opt/openthinrdp/lib/common.sh; . "$OTR/lib/apt.sh"
# what a full upgrade would take (more than the security part alone: on the safe side); apt not answering: go on
KB=$(apt_need_kb upgrade); [ -n "$KB" ] || exit 0
disk_room "$KB" && exit 0
M="Debian security updates wait: $(disk_short "$KB")"
# once per start in the events (the check runs every 12 hours: the same event again would say nothing new)
grep -qxF "$M" /run/openthinrdp-security-room 2>/dev/null || { echo "$M" > /run/openthinrdp-security-room; ev "$M"; }
exit 1
