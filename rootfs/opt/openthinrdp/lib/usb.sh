# USB devices by what they are made of (their interfaces in sysfs). Source it: . /opt/openthinrdp/lib/usb.sh
# Used by USB_MODE=auto: a device that is only storage (a stick, a card reader, a disk) stays on the thin client
# and appears in Windows as a drive; a device that has storage AND something else (an instrument with a serial
# port, a signature key with its own driver...) goes to Windows whole, because only its Windows driver can use it.
# USB_SYS = where the USB devices are (the tests use a tree of their own).
USB_SYS=${USB_SYS:-/sys/bus/usb/devices}

# interface classes of a device (its sysfs folder): sorted, once each, space separated ("08 ", "02 0a 08 ")
usb_classes(){
  local i
  for i in "$1"/*:*; do [ -f "$i/bInterfaceClass" ] && cat "$i/bInterfaceClass"; done | sort -u | tr '\n' ' '
}
# only storage: every interface is mass storage (class 08)
usb_storage_only(){ [ "$(usb_classes "$1")" = "08 " ]; }
# the USB device a block device (sda, sda1) belongs to: its sysfs folder, or nothing
usb_of_block(){
  local d
  d=$(readlink -f "/sys/class/block/$1" 2>/dev/null) || return 1
  while [ -n "$d" ] && [ "$d" != / ]; do
    [ -f "$d/idVendor" ] && { echo "$d"; return 0; }
    d=$(dirname "$d")
  done
  return 1
}
# VID:PID of the USB devices that hold the running system (root, boot partition, the live medium): never passed to
# Windows nor switched off, whatever USB_MODE and USB_REDIRECT say (a Raspberry Pi that boots from a USB disk, the
# live system on a stick). From the mounts outside /media, by device number. USB_DEVBLOCK/USB_MOUNTINFO: the tests.
usb_system_ids(){
  local mm mp d
  while read -r _ _ mm _ mp _; do
    case "$mp" in /media/*) continue ;; esac
    d=$(readlink -f "${USB_DEVBLOCK:-/sys/dev/block}/$mm" 2>/dev/null) || continue
    while [ -n "$d" ] && [ "$d" != / ]; do
      [ -f "$d/idVendor" ] && { echo "$(cat "$d/idVendor"):$(cat "$d/idProduct" 2>/dev/null)"; break; }
      d=$(dirname "$d")
    done
  done < "${USB_MOUNTINFO:-/proc/self/mountinfo}" | sort -u
}
# storage of this USB device stays on the thin client and is mounted as a drive: always with USB_MODE=disks, never
# with all (Windows gets the whole device), with auto when the device is only storage or never goes whole anyway
# (a smart card reader with storage: the reader goes through /smartcard, its storage as a drive)
usb_mount_here(){
  # kept here by USB_LOCAL (VID:PID of the device): mounted in every mode
  if [ -n "$1" ] && [ -f "$1/idVendor" ]; then case " $(cfg USB_LOCAL | tr 'A-F' 'a-f') " in *" $(cat "$1/idVendor"):$(cat "$1/idProduct") "*) return 0 ;; esac; fi
  case "$(cfg USB_MODE)" in
    disks) return 0 ;;
    auto) [ -n "$1" ] || return 1; usb_storage_only "$1" && return 0; case " $(usb_classes "$1")" in *" 0b "*) return 0 ;; esac; return 1 ;;
    *) return 1 ;;
  esac
}

# --- the USB devices of a session (the files of sysfs read by the shell itself: cat, readlink and dirname
# for every value would be a few hundred programs at each connection) ------------------------
# usb_idv VAR DIR: VID:PID of the USB device in DIR into VAR (":" when DIR is no USB device)
usb_idv(){ local _uiv="" _uip=""; { read -r _uiv < "$2/idVendor"; read -r _uip < "$2/idProduct"; } 2>/dev/null; printf -v "$1" '%s:%s' "$_uiv" "$_uip"; }
# The helpers that write into a variable named by the caller (printf -v) keep their own variables under names no caller
# uses (_<function>...): bash scopes are dynamic, and "usb_up d", with a local d inside, wrote into that local and the
# caller never got the folder (the touch screens and the network adapters on USB were not found)
# usb_up VAR PATH: the USB device PATH belongs to (PATH itself or a folder above it), into VAR; 1 = none. Up through
# "/..": the kernel resolves it from the real folder, so a link (/sys/class/...) leads to where the device sits
usb_up(){ local _uud=$2 _uun
  for ((_uun = 0; _uun < 16; _uun++)); do [ -f "$_uud/idVendor" ] && { printf -v "$1" '%s' "$_uud"; return 0; }; [ -d "$_uud/.." ] || break; _uud+=/..; done
  return 1; }
# Touch screens (VID:PID) stay on the thin client and the touches go to Windows through the RDP touch channel
# (+multitouch). Passed whole over USB a touch screen reaches the VM as a raw device that is not tied to the
# session screen and does not work. Sources: $OTR_LIB/touch-usb (written by udev when the touch screen
# appears, so it counts even while unplugged) + the input devices the kernel marks as direct (INPUT_PROP_DIRECT).
# One per line, sorted. USB_INPUT: another /sys/class/input, for the tests.
touch_ids(){ local i p d id; local -A s=()
  if [ -f "$OTR_LIB/touch-usb" ]; then while read -r id; do s[${id,,}]=1; done < "$OTR_LIB/touch-usb"; fi
  for i in "${USB_INPUT:-/sys/class/input}"/input*; do
    p=""; { read -r p < "$i/properties"; } 2>/dev/null
    [[ $p =~ ^[0-9a-fA-F]+$ ]] && (( 0x$p & 2 )) || continue
    usb_up d "$i/device" && usb_idv id "$d" && s[${id,,}]=1
  done
  for id in "${!s[@]}"; do [[ $id =~ ^[0-9a-f]{4}:[0-9a-f]{4}$ ]] && echo "$id"; done | sort; }
# usb_dev_id NODE: VID:PID, lower case, of the USB device a device node is on (/dev/sdb1, /dev/video0: the first
# webcam), or nothing
usb_dev_id(){ udevadm info -q property -n "$1" 2>/dev/null | awk -F= '$1 == "ID_VENDOR_ID" {v = $2} $1 == "ID_MODEL_ID" {m = $2}
    END {if (v != "" && m != "") print tolower(v) ":" tolower(m)}'; }
# usb_redirected VID:PID: the device goes whole to Windows (USB_REDIRECT, stored in lower case): nothing of it is
# mounted here
usb_redirected(){ local u; local -a l; [ -n "$1" ] || return 1; read -ra l <<< "$(cfg USB_REDIRECT)"
  for u in "${l[@]}"; do [ "$u" = "$1" ] && return 0; done; return 1; }
