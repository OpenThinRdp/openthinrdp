#!/bin/bash
# The stick of a site written on a USB stick plugged into this device (manager > Devices > the device > OpenThinRDP
# stick on its USB), run as root over SSH by an administrator (otradmin). The manager makes the bytes of the stick (the
# ISO, the settings of the site, the table) as for a stick in its own PC and sends them here: nothing is kept on this
# device, nothing is installed for it.
#   list             the USB disks this device may write, one per line: DEVICE<tab>BYTES<tab>MODEL. Never a disk with
#                    something mounted outside /media (the one this device starts from, its settings), nor a disk passed
#                    whole to Windows (then it is no disk here)
#   write DEV BYTES  DEV made empty for Linux (what of it is mounted unmounted, its first MiB zeroed), then BYTES
#                    bytes of the standard input from its second sector on, then 512 more as its first sector, last:
#                    until then it has no table and nothing of a stick half written is mounted. OK at the end
#   sum DEV BYTES    the SHA-256 of its first BYTES bytes as the stick holds them (not the cache)
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/usb.sh

# the disks that hold something mounted outside /media (the system, the live medium, its settings, the swap): the device
# itself and every ancestor of it (a partition under LVM or LUKS: the mapper device, the partition, the disk)
busy() {
  local l n p
  local -A par=() mnt=()
  while IFS= read -r l; do
    [[ $l =~ ^([^ ]*)\ ([^ ]*)\ (.*)$ ]] || continue
    n=${BASH_REMATCH[1]}
    par[$n]=${BASH_REMATCH[2]}
    [ -n "${BASH_REMATCH[3]}" ] && [[ ${BASH_REMATCH[3]} != /media/* ]] && mnt[$n]=1
  done < <(lsblk -nrpo NAME,PKNAME,MOUNTPOINT 2>/dev/null)
  for n in "${!mnt[@]}"; do
    p=$n
    while [ -n "$p" ]; do
      echo "$p"
      p=${par[$p]-}
      [ "$p" != "$n" ] || break
    done
  done | sort -u
}

# a disk the kiosk passes whole to Windows (USB_REDIRECT, unless USB_LOCAL keeps it here, as usb_opt does): Windows uses
# it, it is not a disk to write here
whole() {
  local id
  id=$(usb_dev_id "$1")
  [ -n "$id" ] || return 1
  case " $(cfg USB_LOCAL | tr 'A-F' 'a-f') " in *" $id "*) return 1 ;; esac
  usb_redirected "$id"
}

list() {
  local l n tp ty sz mo b
  b=$(busy)
  while IFS= read -r l; do
    [[ $l =~ NAME=\"([^\"]*)\" ]] && n=${BASH_REMATCH[1]} || continue
    [[ $l =~ TRAN=\"([^\"]*)\" ]] && tp=${BASH_REMATCH[1]} || tp=""
    [[ $l =~ TYPE=\"([^\"]*)\" ]] && ty=${BASH_REMATCH[1]} || ty=""
    [[ $l =~ SIZE=\"([0-9]+)\" ]] && sz=${BASH_REMATCH[1]} || sz=0
    [[ $l =~ MODEL=\"([^\"]*)\" ]] && mo=${BASH_REMATCH[1]} || mo=""
    [ "$tp" = usb ] && [ "$ty" = disk ] && ((sz > 0)) || continue
    grep -qxF -- "$n" <<<"$b" && continue
    whole "$n" && continue
    printf '%s\t%s\t%s\n' "$n" "$sz" "$(tr -cd '[:print:]' <<<"$mo" | sed 's/ *$//')"
  done < <(lsblk -dnbpPo NAME,TRAN,TYPE,SIZE,MODEL 2>/dev/null)
}

# a disk of the list, or the reason it is not
allowed() { list | cut -f1 | grep -qxF -- "$1" || {
  echo "ERROR=$1 is not a USB disk this device may write"
  exit 3
}; }
# sectors BYTES: a whole number of 512 byte sectors, else the reason and the end
sectors() {
  [[ $1 =~ ^[0-9]+$ ]] && (($1 > 0 && $1 % 512 == 0)) || {
    echo "ERROR=a size in sectors"
    exit 2
  }
}
# unmount DISK: what of it is mounted unmounted; 1 when something of it is still mounted
unmount() {
  local p r=0
  for p in $(lsblk -nrpo NAME "$1" 2>/dev/null); do
    findmnt -rno TARGET -S "$p" >/dev/null 2>&1 && umount "$p" 2>/dev/null
    # looked at again: only a partition that is really gone lets the write go on
    findmnt -rno TARGET -S "$p" >/dev/null 2>&1 && r=1
  done
  return $r
}

case "$1" in
  list) list ;;
  write)
    DEV=$2
    N=$3
    sectors "$N"
    allowed "$DEV"
    SZ=$(list | awk -F'\t' -v d="$DEV" '$1 == d {print $2}')
    ((N + 512 <= SZ)) || {
      echo "ERROR=the stick is too small"
      exit 4
    }
    ev "OpenThinRDP stick: $DEV ($SZ bytes) written by the manager"
    unmount "$DEV" || {
      echo "ERROR=$DEV is in use and cannot be unmounted"
      exit 6
    }
    dd if=/dev/zero of="$DEV" bs=1M count=1 conv=fsync status=none 2>/dev/null
    blockdev --rereadpt "$DEV" 2>/dev/null
    # straight to the stick (oflag=direct): the bytes the manager has sent are the ones written, its progress true.
    # dd's own count is read: a standard input that stops early gives less than BYTES and no table is written
    DS=$(mktemp)
    head -c "$N" |
      LC_ALL=C dd of="$DEV" bs=4M iflag=fullblock seek=512 oflag=seek_bytes,direct conv=notrunc 2>"$DS" || {
        rm -f "$DS"
        echo "ERROR=writing $DEV failed"
        exit 5
      }
    GOT=$(awk '/ bytes/ {print $1; exit}' "$DS")
    rm -f "$DS"
    [ "$GOT" = "$N" ] || {
      echo "ERROR=only ${GOT:-0} of $N bytes arrived for $DEV"
      exit 5
    }
    head -c 512 | dd of="$DEV" bs=512 count=1 conv=notrunc,fsync status=none || {
      echo "ERROR=writing the table of $DEV failed"
      exit 5
    }
    # what a mount of the whole disk may have caught while it was written goes, then its partitions appear
    udevadm settle 2>/dev/null
    unmount "$DEV"
    blockdev --rereadpt "$DEV" 2>/dev/null
    echo OK
    ;;
  sum)
    DEV=$2
    N=$3
    sectors "$N"
    allowed "$DEV"
    blockdev --flushbufs "$DEV" 2>/dev/null
    dd if="$DEV" bs=1M iflag=direct,count_bytes count="$N" status=none 2>/dev/null | sha256sum | cut -d' ' -f1
    ;;
  *)
    echo "usage: $0 list | write DEV BYTES | sum DEV BYTES"
    exit 2
    ;;
esac
