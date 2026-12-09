# Debian packages and room on the disk, for everything that installs on the device (0.4.3, #271): the software
# updates (auto-update.sh, install.sh of a package), the firmware of the hardware (firmware.sh) and Debian's own
# security updates (security-updates.sh room). Sourced after lib/common.sh.
#
# Why: an IGEL with a 4 GB flash disk filled it up (#271). apt checks the room for what it downloads, never for what
# dpkg then unpacks, and unattended-upgrades checks nothing: a disk full in the middle of dpkg leaves half-installed
# packages, and the session of the kiosk could not even write its key any more (a black screen). So every install
# asks first how much it needs and goes ahead only when that fits with a reserve left over.

# what always stays free on / after an install: room for the logs, the settings and a session (MB)
OTR_DISK_RESERVE_MB=${OTR_DISK_RESERVE_MB:-150}

# disk_free_kb [PATH]: the kB free on the file system of PATH (/ by default): df's "available", without the blocks
# kept for root (a full disk is full for the kiosk account first)
disk_free_kb(){ df -Pk "${1:-/}" 2>/dev/null | awk 'NR==2 {print $4 + 0}'; }

# disk_room KB [PATH]: KB more fit on the file system of PATH (/ by default) with the reserve left free
disk_room(){ local f; f=$(disk_free_kb "${2:-/}"); [ -n "$f" ] && [ "$f" -ge $(( $1 + OTR_DISK_RESERVE_MB * 1024 )) ]; }

# disk_short KB [PATH]: the message for an install that does not fit, the same words everywhere
disk_short(){ echo "not enough room on the disk: $(( $(disk_free_kb "${2:-/}") / 1024 )) MB free, $(( $1 / 1024 + OTR_DISK_RESERVE_MB )) MB needed"; }

# apt_need_kb ARGS...: the kB that "apt-get ARGS" (install ..., upgrade) would download plus what it would add on the
# disk. 0 when apt has nothing to do; empty when apt refuses (an unknown package, a conflict): the caller then
# installs nothing. Only apt's simulation (-s) runs: "--assume-no" is no simulation, apt asks nothing when it installs
# just the packages named, and installs them (found by the tests). The simulation names the packages and versions
# ("Inst name [old version] (new version ...)"), the index gives their sizes: Size in bytes for the download,
# Installed-Size in KiB on the disk, less what the version replaced takes now. A .deb file named as an argument
# (an update package) is measured from the file itself.
apt_need_kb(){
  local sim a i=0 d=0 n
  sim=$(LC_ALL=C apt-get -s -o DPkg::Lock::Timeout=300 "$@" 2>&1) || return 0
  grep -q '^E: ' <<< "$sim" && return 0
  for a in "$@"; do
    [[ $a == *.deb && -f $a ]] || continue
    n=$(dpkg-deb -f "$a" Installed-Size 2>/dev/null); i=$(( i + ${n:-0} )); d=$(( d + $(stat -c %s "$a") / 1024 ))
  done
  # name=version of what it installs, and the name of what it replaces (an upgrade)
  local new=() old=() l re='^Inst ([^ ]+) (\[([^]]*)\] )?\(([^ ]+) '
  while read -r l; do
    [[ $l =~ $re ]] || continue
    new+=("${BASH_REMATCH[1]}=${BASH_REMATCH[4]}"); [ -n "${BASH_REMATCH[3]}" ] && old+=("${BASH_REMATCH[1]}")
  done <<< "$sim"
  if [ ${#new[@]} -gt 0 ]; then
    # (a .deb file is not in the index: apt-cache says nothing of it, measured above)
    read -r n l < <(apt-cache show --no-all-versions "${new[@]}" 2>/dev/null | awk '/^Size:/ {s += $2} /^Installed-Size:/ {k += $2} END {print int(s / 1024), k + 0}')
    d=$(( d + ${n:-0} )); i=$(( i + ${l:-0} ))
  fi
  [ ${#old[@]} -gt 0 ] && i=$(( i - $(dpkg-query -W -f '${Installed-Size}\n' "${old[@]}" 2>/dev/null | awk '{k += $1} END {print k + 0}') ))
  [ $i -lt 0 ] && i=0
  echo $(( d + i ))
}

# apt_install ARGS...: apt-get install as every script of the device does it: no question, no recommended packages
# (as the image is built: wireguard-tools recommends wireguard-modules, which on a device without a Debian kernel
# package would bring a second kernel), waiting up to 5 minutes for an apt already running (the security updates).
# The downloaded packages are deleted afterwards: on a small disk they are what fills it.
apt_install(){
  local rc
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 install -y -q --no-install-recommends "$@"; rc=$?
  apt-get -o DPkg::Lock::Timeout=300 clean >/dev/null 2>&1
  return $rc
}

# apt_update: the package lists of the Debian mirror, fresh: at most 6 hours old (after an update of ours, or of
# Debian's daily job), so the devices of a fleet that all update within minutes do not each ask the mirror again.
# Not the age of the list files: apt gives them the date of the mirror's file, not of the download. Fails without
# a mirror.
apt_update(){
  [ -n "$(find "$OTR_LIB/.apt-updated" /var/lib/apt/periodic/update-success-stamp -mmin -360 2>/dev/null)" ] && return 0
  apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null 2>&1 && touch "$OTR_LIB/.apt-updated"
}
