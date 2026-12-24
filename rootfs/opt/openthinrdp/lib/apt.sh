# Debian packages and room on the disk for the installer of an update package (install.sh), in shell because it runs on
# a device that may be old or half updated (otr/apt.py and otr/disk.py are what the device itself uses); the package
# lists for the builders of the images too. Sourced, after lib/common.sh where it installs.
#
# Why: an IGEL with a 4 GB flash disk filled it up. apt checks the room for what it downloads, never for what
# dpkg then unpacks, and unattended-upgrades checks nothing: a disk full in the middle of dpkg leaves half-installed
# packages, and the session of the kiosk cannot even write its key any more (a black screen). So every install
# asks first how much it needs and goes ahead only when that fits with a reserve left over.

# what always stays free on / after an install: room for the logs, the settings and a session (MB)
OTR_DISK_RESERVE_MB=${OTR_DISK_RESERVE_MB:-150}

# architecture of this device: amd64 on a PC, arm64 on a Raspberry Pi (OTR_ARCH: the tests)
otr_arch() { echo "${OTR_ARCH:-$(dpkg --print-architecture 2>/dev/null)}"; }
# pkg_list ARCH FILE: the packages of a package list (image/packages.list) for one architecture: what is between
# "#if ARCHITECTURES <arch>..." (or "#nif") and "#endif" only when it applies, no comments, no empty lines
pkg_list() {
  awk -v a="$1" '
    /^#if ARCHITECTURES / { s = 1; for (i = 3; i <= NF; i++) if ($i == a) s = 0; next }
    /^#nif ARCHITECTURES / { s = 0; for (i = 3; i <= NF; i++) if ($i == a) s = 1; next }
    /^#endif/ { s = 0; next }
    /^[[:space:]]*(#|$)/ { next }
    !s { print $1 }
  ' "$2"
}
# pkg_debs DIR: the .deb files of an unpacked update package for this device: debs/*.deb and debs/<architecture>/*.deb,
# and of those only the ones built for its architecture or for all: an arm64 device never gets the amd64 FreeRDP
pkg_debs() {
  local a d x
  a=$(otr_arch)
  for d in "$1"/debs/*.deb "$1/debs/$a"/*.deb; do
    [ -f "$d" ] || continue
    x=$(dpkg-deb -f "$d" Architecture 2>/dev/null)
    if [ "$x" = all ] || [ "$x" = "$a" ]; then echo "$d"; fi
  done
}

# apt_has PACKAGE: installed. Not one removed whose settings stayed, which "dpkg -s" still answers for
apt_has() { [ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" = installed ]; }
# apt_missing PACKAGES...: those not installed, one a line
apt_missing() {
  local p
  for p; do apt_has "$p" || echo "$p"; done
}
# apt_present PACKAGES...: those installed, one a line
apt_present() {
  local p
  for p; do
    if apt_has "$p"; then echo "$p"; fi
  done
}

# disk_free_kb [PATH]: the kB free on the file system of PATH (/ by default): df's "available", without the blocks
# kept for root (a full disk is full for the kiosk account first)
disk_free_kb() { df -Pk "${1:-/}" 2>/dev/null | awk 'NR==2 {print $4 + 0}'; }

# disk_room KB [PATH]: KB more fit on the file system of PATH (/ by default) with the reserve left free
disk_room() {
  local f
  f=$(disk_free_kb "${2:-/}")
  [ -n "$f" ] && [ "$f" -ge $(($1 + OTR_DISK_RESERVE_MB * 1024)) ]
}

# disk_short KB [PATH]: the message for an install that does not fit, the same words everywhere
disk_short() {
  local free needed
  free=$(($(disk_free_kb "${2:-/}") / 1024))
  needed=$(($1 / 1024 + OTR_DISK_RESERVE_MB))
  echo "not enough room on the disk: $free MB free, $needed MB needed"
}

# apt_need_kb ARGS...: the kB that "apt-get ARGS" (install ..., upgrade) would download plus what it would add on the
# disk. 0 when apt has nothing to do; empty when apt refuses (an unknown package, a conflict): the caller then
# installs nothing. Only apt's simulation (-s) runs: "--assume-no" is no simulation, apt asks nothing when it installs
# just the packages named, and installs them (found by the tests). The simulation names the packages and versions
# ("Inst name [old version] (new version ...)"), the index gives their sizes: Size in bytes for the download,
# Installed-Size in KiB on the disk, less what the version replaced takes now. A .deb file named as an argument
# (an update package) is measured from the file itself.
apt_need_kb() {
  local sim a i=0 d=0 n
  sim=$(LC_ALL=C apt-get -s -o DPkg::Lock::Timeout=300 "$@" 2>&1) || return 0
  grep -q '^E: ' <<<"$sim" && return 0
  for a in "$@"; do
    [[ $a == *.deb && -f $a ]] || continue
    n=$(dpkg-deb -f "$a" Installed-Size 2>/dev/null)
    i=$((i + ${n:-0}))
    d=$((d + $(stat -c %s "$a") / 1024))
  done
  # name=version of what it installs, and the name of what it replaces (an upgrade)
  local new=() old=() l re='^Inst ([^ ]+) (\[([^]]*)\] )?\(([^ ]+) '
  while read -r l; do
    [[ $l =~ $re ]] || continue
    new+=("${BASH_REMATCH[1]}=${BASH_REMATCH[4]}")
    [ -n "${BASH_REMATCH[3]}" ] && old+=("${BASH_REMATCH[1]}")
  done <<<"$sim"
  if [ ${#new[@]} -gt 0 ]; then
    # (a .deb file is not in the index: apt-cache says nothing of it, measured above)
    read -r n l < <(apt-cache show --no-all-versions "${new[@]}" 2>/dev/null |
      awk '/^Size:/ {s += $2} /^Installed-Size:/ {k += $2} END {print int(s / 1024), k + 0}')
    d=$((d + ${n:-0}))
    i=$((i + ${l:-0}))
  fi
  [ ${#old[@]} -gt 0 ] &&
    i=$((i - $(dpkg-query -W -f '${Installed-Size}\n' "${old[@]}" 2>/dev/null | awk '{k += $1} END {print k + 0}')))
  [ $i -lt 0 ] && i=0
  echo $((d + i))
}

# apt_install ARGS...: apt-get install as every script of the device does it: no question, no recommended packages
# (as the image is built: wireguard-tools recommends wireguard-modules, which on a device without a Debian kernel
# package would bring a second kernel), waiting up to 5 minutes for an apt already running (the security updates).
# The downloaded packages are deleted afterwards: on a small disk they are what fills it.
apt_install() {
  local rc
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 install -y -q --no-install-recommends "$@"
  rc=$?
  apt-get -o DPkg::Lock::Timeout=300 clean >/dev/null 2>&1
  return $rc
}

# apt_update [now]: the package lists of the Debian mirror, fresh: at most 6 hours old (after an update of ours, or of
# Debian's daily job), so the devices of a fleet that all update within minutes do not each ask the mirror again.
# Not the age of the list files: apt gives them the date of the mirror's file, not of the download. "now": fetched
# whatever their age (a repository just added has no list yet). Fails without a mirror.
apt_update() {
  [ "${1:-}" != now ] &&
    [ -n "$(find "$OTR_LIB/.apt-updated" /var/lib/apt/periodic/update-success-stamp -mmin -360 2>/dev/null)" ] &&
    return 0
  apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null 2>&1 && touch "$OTR_LIB/.apt-updated"
}

# apt_fits ARGS...: "apt-get install ARGS" measured before it runs: nothing on the output when it fits on the disk,
# otherwise why not (apt refuses it: an unknown package, no package lists; or the disk is too full), the same words
# for every part that installs
apt_fits() {
  local kb
  kb=$(apt_need_kb install --no-install-recommends "$@")
  if [ -z "$kb" ]; then
    echo "apt refuses to install it (no Internet, or no such package)"
  elif ! disk_room "$kb"; then
    disk_short "$kb"
  fi
}

# apt_purge PACKAGES...: removed with their settings, waiting for an apt already running, as apt_install does
apt_purge() { DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 purge -y -q "$@"; }

# apt_purge_only ALLOW PACKAGES...: those of PACKAGES installed, removed with their settings, and never anything else
# apt would take with them (what depends on them) unless its name matches the extended regular expression ALLOW ('':
# nothing else at all), checked first in apt's simulation. Nothing on the output when done (or nothing to do);
# otherwise why not, and then nothing is removed.
apt_purge_only() {
  local allow=$1 p=() other sim
  shift
  mapfile -t p < <(apt_present "$@")
  [ ${#p[@]} -gt 0 ] || return 0
  sim=$(LC_ALL=C apt-get -s purge "${p[@]}" 2>&1) || {
    echo "apt simulation failed: $sim"
    return 1
  }
  other=$(awk '/^Purg /{print $2}' <<<"$sim" | grep -vxF -f <(printf '%s\n' "${p[@]}"))
  [ -n "$allow" ] && other=$(grep -vE "$allow" <<<"$other")
  [ -z "$other" ] || {
    echo "apt would take $(echo $other) with them"
    return 1
  }
  apt_purge "${p[@]}" >/dev/null 2>&1 || {
    echo "the removal of ${p[*]} failed"
    return 1
  }
}
# the packages apt would remove as no longer needed (installed only for another package, which is gone), sorted
apt_orphans() { LC_ALL=C apt-get -s autoremove 2>/dev/null | awk '/^Remv /{print $2}' | sort; }
# apt_drop PACKAGES...: packages the image no longer has, off the device (install.sh of an update): as apt_purge_only
# with nothing else allowed, then what only they had brought with them, left needed by nothing now. An orphan of
# before (something a site may still use by hand) stays. Output as apt_purge_only.
apt_drop() {
  local before
  # none installed: nothing to simulate
  [ -n "$(apt_present "$@")" ] || return 0
  before=$(apt_orphans)
  apt_purge_only '' "$@" || return 1
  apt_drop_orphans "$before"
}
# apt_drop_orphans BEFORE: the orphans that are not in BEFORE (apt_orphans of before), removed as apt_drop does: what a
# change of packages left needed by nothing (install.sh of an update: x11-xserver-utils replaced, the C preprocessor
# it brought). Output as apt_purge_only.
apt_drop_orphans() {
  local new
  new=$(apt_orphans | grep -vxF -f <(printf '%s\n' "$1"))
  [ -z "$new" ] || apt_purge_only '' $new
}
