#!/bin/bash
# Safe removal of the USB sticks mounted here (usb-mount.sh), from the button above the session: every write finished,
# unmounted, the stick switched off. FreeRDP takes the drive away from Windows when its folder goes. One that Windows
# still has a file open on is left as it is. Prints, one per line: OK <name> for each stick removed, BUSY <name> for
# each still in use. Run by otrd for the kiosk, no arguments.
. /opt/openthinrdp/lib/common.sh
declare -A disk=() busy=()
while read -r dev mp _; do
  case $dev in /dev/sd[a-z]*) ;; *) continue ;; esac
  case $mp in /media/*) ;; *) continue ;; esac
  d=${dev#/dev/}
  d=${d%%[0-9]*}
  sync -f "$mp" 2>/dev/null
  if umount "$mp" 2>/dev/null; then
    rmdir "$mp" 2>/dev/null
    echo "OK ${mp#/media/}"
    ev "USB storage ${dev#/dev/} removed safely (${mp#/media/})"
    disk[$d]=1
  else
    busy[$d]=1
    echo "BUSY ${mp#/media/}"
    ev "USB storage ${dev#/dev/} still in use (${mp#/media/}): not removed"
  fi
done <"${USB_MOUNTS:-/proc/mounts}"
# a stick whose every part is unmounted is switched off (its light goes out): it comes back only when plugged in again
for d in "${!disk[@]}"; do
  [ -z "${busy[$d]-}" ] || continue
  [ -w "${USB_SYSBLOCK:-/sys/block}/$d/device/delete" ] &&
    echo 1 >"${USB_SYSBLOCK:-/sys/block}/$d/device/delete" 2>/dev/null
done
exit 0
