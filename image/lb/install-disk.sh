#!/bin/sh
# Which disk is which, for install-early.sh and install-late.sh (both on the medium, both sourced it; the installer
# has only busybox). OTR_SYS, OTR_PROC: other places, for the tests.
SYS=${OTR_SYS:-/sys}; PROC=${OTR_PROC:-/proc}

# otr_mounted DIR: the device mounted on DIR, the last one when there are several; nothing when not mounted
otr_mounted(){ awk -v d="$1" '$2 == d {s = $1} END {print s}' "$PROC/mounts"; }

# otr_disks DEVICE: the whole disks behind a block device, one per line: itself, the disk of a partition, or the
# disks under LVM, software RAID or encryption. Nothing for what is not a block device of /sys.
otr_disks(){
  local d n s p
  [ -n "${1:-}" ] || return 0
  d=$(readlink -f "$1" 2>/dev/null); n=${d:-$1}; n=${n##*/}
  case $1 in
    /dev/mapper/*) for s in "$SYS"/class/block/dm-*; do
                     [ "$(cat "$s/dm/name" 2>/dev/null)" = "${1##*/}" ] && { n=${s##*/}; break; }
                   done ;;
  esac
  [ -e "$SYS/class/block/$n" ] || return 0
  if [ -e "$SYS/class/block/$n/partition" ]; then
    p=$(readlink -f "$SYS/class/block/$n"); p=${p%/*}; echo "/dev/${p##*/}"
    return 0
  fi
  p=
  for s in "$SYS/class/block/$n/slaves"/*; do [ -e "$s" ] && { p=1; otr_disks "/dev/${s##*/}"; }; done
  [ -n "$p" ] || echo "/dev/$n"
}
