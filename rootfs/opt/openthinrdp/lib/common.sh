# OpenThinRDP: paths, settings and event log shared by every script. Source it: . /opt/openthinrdp/lib/common.sh
OTR=/opt/openthinrdp
OTR_ETC=/etc/openthinrdp
OTR_CONF=$OTR_ETC/openthinrdp.conf
OTR_SITE=$OTR_ETC/site.conf
OTR_DEFAULTS=$OTR/defaults.conf
OTR_LIB=/var/lib/openthinrdp
OTR_LOG=/var/log/openthinrdp
OTR_EVENTS=$OTR_LOG/events.log
# the account that runs the X session and the kiosk (no password, no shell login over the network)
OTR_KIOSK_USER=kiosk
# the files the kiosk writes for root (otr/device.py kiosk_file reads them)
OTR_KRUN=/run/openthinrdp/kiosk
# the hash of the PIN of the settings the image or a package brought, in a file of root (otr/settings/pin.py)
OTR_PIN_SITE=$OTR_ETC/settings-pin-site

# cfg KEY: value of a setting. The first file that defines the key wins (device, then site, then defaults),
# so an empty value in the device file deliberately clears a site default. The spaces around the value are dropped,
# as save-config.sh does: a site.conf edited on Windows ("WIFI=on ") otherwise made [ "$(cfg WIFI)" = on ] false,
# and the setting looked saved while nothing used it.
# Bash alone: grep, sed, head, tr and sed again would be five programs for every value, and the kiosk reads
# dozens before its sign-in screen. The value is the first line of the key, every CR out, the spaces around it
# dropped (LC_ALL=C: a value that is not valid UTF-8 is read byte by byte).
cfg() {
  local f c re=$'(^|\n)'"$1"$'=([^\n]*)(\n?)' LC_ALL=C
  [[ $1 =~ ^[A-Za-z0-9_]+$ ]] || return 0
  for f in "$OTR_CONF" "$OTR_SITE" "$OTR_DEFAULTS"; do
    c=""
    [ ! -f "$f" ] || IFS= read -r -d '' c 2>/dev/null <"$f"
    [[ $c =~ $re ]] || continue
    c=${BASH_REMATCH[2]//$'\r'/}
    c=${c#"${c%%[! ]*}"}
    # (with the newline after the value, when the file has one)
    printf '%s%s' "${c%"${c##*[! ]}"}" "${BASH_REMATCH[3]}"
    return 0
  done
}
# kv KEY FILE...: the value of the first KEY= line in the first FILE that has the key, every CR out (a file edited on
# Windows); nothing, and 1, when none has it. KEY is a name (letters, digits, _), anything else is refused, never taken
# as a pattern. For the files of KEY=value lines that are not the settings of the device (cfg reads those): an update's
# LATEST.txt, the account of the folder, the status files
kv() {
  local k=$1 f
  shift
  [[ $k =~ ^[A-Za-z0-9_]+$ ]] || return 1
  for f; do [ -f "$f" ] && grep -q "^$k=" "$f" && {
    sed -n "s/^$k=//p" "$f" | head -1 | tr -d '\r'
    return 0
  }; done
  return 1
}
# event log: one line per event, English, sent to the management folder by report.sh. Written under a lock of the file
# (flock), which report.sh takes too when it cuts the log: a line written meanwhile is never lost
ev() {
  local t
  printf -v t '%(%Y-%m-%d %H:%M:%S)T' -1
  {
    flock -w 5 9
    printf '%s %s\n' "$t" "$*" >&9
  } 9>>"$OTR_EVENTS" 2>/dev/null
}
# an installed system that boots its own initramfs (not the live system of the ISO): GRUB on a PC, the firmware
# partition of the Raspberry Pi image (raspi-firmware copies every new initramfs there)
otr_installed() { { [ -f /etc/default/grub ] && [ -d /boot/grub ]; } || [ -f /boot/firmware/config.txt ]; }
# architecture of this device: amd64 on a PC, arm64 on a Raspberry Pi (OTR_ARCH: the tests)
otr_arch() { echo "${OTR_ARCH:-$(dpkg --print-architecture 2>/dev/null)}"; }
# the packages of a package list (image/packages.list) for one architecture: what is between "#if ARCHITECTURES
# <arch>..." (or "#nif") and "#endif" only when it applies (the images' lists), no comments, no empty lines
pkg_list() { awk -v a="$1" '/^#if ARCHITECTURES /{s=1; for(i=3;i<=NF;i++) if($i==a) s=0; next}
  /^#nif ARCHITECTURES /{s=0; for(i=3;i<=NF;i++) if($i==a) s=1; next} /^#endif/{s=0; next}
  /^[[:space:]]*(#|$)/{next} !s{print $1}' "$2"; }
# the .deb files of an unpacked update package ($1) for this device: debs/*.deb and debs/<architecture>/*.deb, and of
# those only the ones built for its architecture or for all: an arm64 device never gets the amd64 FreeRDP
pkg_debs() {
  local a d x
  a=$(otr_arch)
  for d in "$1"/debs/*.deb "$1/debs/$a"/*.deb; do
    [ -f "$d" ] || continue
    x=$(dpkg-deb -f "$d" Architecture 2>/dev/null)
    if [ "$x" = all ] || [ "$x" = "$a" ]; then echo "$d"; fi
  done
}
