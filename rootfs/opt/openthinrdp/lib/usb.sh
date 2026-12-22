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
# usb_devices: UD_DIR = the folders (in $USB_SYS) of the USB devices plugged in now, without the hubs and the interfaces
# of a device; what each of them is (a name, an id, the filters) is for the caller
usb_devices(){ local _udd _udc; UD_DIR=()
  for _udd in "$USB_SYS"/[0-9]*-*; do
    [ -e "$_udd" ] || continue; [[ ${_udd##*/} == *:* ]] && continue
    _udc=""; { read -r _udc < "$_udd/bDeviceClass"; } 2>/dev/null; [ "$_udc" = 09 ] && continue
    UD_DIR+=("$_udd")
  done; }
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
# the VID:PID of the smart card readers (an interface of class 0b), space separated: they go through /smartcard
# (pcscd owns them), never as whole devices
usb_scard_ids(){ local x c id; local -A s=()
  for x in "$USB_SYS"/*:*; do c=""; { read -r c < "$x/bInterfaceClass"; } 2>/dev/null
    [ "$c" = 0b ] && usb_idv id "${x%:*}" && s[$id]=1; done
  [ ${#s[@]} = 0 ] || printf '%s ' "${!s[@]}"; }
# the ids of a /usb option of FreeRDP ("/usb:auto,id:a#b,filter:..." or "/usb:id:a#b"): "a b". Both forms are read (with
# USB_MODE=list the id comes without ",id:" and those devices must still be held back for the desktop and
# kept out of the choice of the USB sound card)
usb_opt_ids(){ [[ $1 =~ [:,]id:([^,]*) ]] && printf '%s' "${BASH_REMATCH[1]//#/ }"; return 0; }
# The webcams the camera channel can give the session now, into VAR: the USB devices with a video interface
# held by the Linux driver (uvcvideo), "port VID:PID" in the order of the ports. A webcam passed whole over USB is not
# among them (FreeRDP holds it, its hotplug brings it to Windows).
usb_cam_sigv(){ local _ucx _ucd _uci _ucs=""; local -A _ucseen=()
  for _ucx in "$USB_SYS"/*:*; do
    _ucd=${_ucx%:*}; [ -z "${_ucseen[$_ucd]-}" ] || continue
    _uci=""; { read -r _uci < "$_ucx/bInterfaceClass"; } 2>/dev/null
    [ "$_uci" = 0e ] && [ "$_ucx/driver" -ef "${USB_DRIVERS:-/sys/bus/usb/drivers}/uvcvideo" ] || continue
    _ucseen[$_ucd]=1; usb_idv _uci "$_ucd"; _ucs+="${_ucs:+ }${_ucd##*/} $_uci"
  done
  printf -v "$1" '%s' "$_ucs"; }
# The speaker and the microphone the session uses now: the defaults of PipeWire, by the names it gives them
# ("speaker Jabra SPEAK 510 USB, microphone Jabra SPEAK 510 USB"); none when PipeWire does not answer
audio_defaults(){ local k d res=""
  for k in SINK SOURCE; do
    d=$(timeout 3 wpctl inspect "@DEFAULT_AUDIO_$k@" 2>/dev/null | sed -n 's/^[ *]*node.description = "\(.*\)"$/\1/p' | head -1)
    res+="${res:+, }$([ $k = SINK ] && echo speaker || echo microphone) ${d:-none}"
  done
  printf '%s' "$res"; }
# the device node of a USB device (its sysfs folder) into VAR: /dev/bus/usb/BBB/DDD
usb_node(){ local _unb="" _unn=""; { read -r _unb < "$2/busnum"; read -r _unn < "$2/devnum"; } 2>/dev/null
  [[ $_unb =~ ^[0-9]+$ && $_unn =~ ^[0-9]+$ ]] || return 1; printf -v "$1" '/dev/bus/usb/%03d/%03d' "$((10#$_unb))" "$((10#$_unn))"; }
# Webcams and USB sound devices kept on the thin client but left without their Linux driver: taken whole by a previous
# session, they come back unbound and the session would have no camera
# and no USB microphone. The kernel is asked to attach its driver to those interfaces again (USBDEVFS_CONNECT, what
# libusb_attach_kernel_driver does; a USB reset does not, it only re-attaches the drivers an interface had). An
# interface already taken by the driver of another one answers "busy". Once per device: the ones done are kept in FILE.
#   usb_reclaim FILE WEBCAMS   WEBCAMS = 1: webcams too (a FreeRDP with the camera channel keeps them here)
usb_reclaim(){ local f=$1 cam=$2 d i c ifs id n p r done=0; local -a seen=()
  [ -f "$f" ] && mapfile -t seen < "$f"
  for d in "$USB_SYS"/[0-9]*-[0-9]*; do
    [ -f "$d/busnum" ] || continue
    ifs=""
    for i in "$d"/*:*; do
      c=""; { read -r c < "$i/bInterfaceClass"; } 2>/dev/null || continue
      case "$c" in 01) ;; 0e) [ "$cam" = 1 ] || continue ;; *) continue ;; esac
      if [ ! -e "$i/driver" ] || [ "$i/driver" -ef "${USB_DRIVERS:-/sys/bus/usb/drivers}/usbfs" ]; then n=""; { read -r n < "$i/bInterfaceNumber"; } 2>/dev/null; ifs+=" $n"; fi
    done
    [ -n "$ifs" ] || continue
    usb_idv id "$d"; [[ " ${seen[*]} " == *" $id "* ]] && continue
    seen+=("$id"); echo "$id" >> "$f"
    usb_node n "$d" || continue
    p=""; { read -r p < "$d/product"; } 2>/dev/null
    # struct usbdevfs_ioctl { int ifno; int ioctl_code; void *data; } with USBDEVFS_CONNECT, through USBDEVFS_IOCTL;
    # on failure the script says the interface and the error (EBUSY: a driver already has it, no failure)
    # shellcheck disable=SC2086
    if r=$(python3 - "$n" $ifs 2>&1 <<'PY'
import errno, fcntl, struct, sys
try:
    f = open(sys.argv[1], 'wb')
except OSError as e:
    sys.exit('open: ' + errno.errorcode.get(e.errno, str(e.errno)))
# the request number from the size of the structure (int, int, pointer): the same on a 32-bit and a 64-bit user space
sz = struct.calcsize('iiP'); req = (3 << 30) | (sz << 16) | (0x55 << 8) | 0x12
for n in sys.argv[2:]:
    try: fcntl.ioctl(f, req, struct.pack('iiP', int(n, 16), 0x5517, 0))
    except OSError as e:
        if e.errno != errno.EBUSY: sys.exit('interface %s: %s' % (n, errno.errorcode.get(e.errno, str(e.errno))))
    except ValueError: sys.exit('interface %r: not a number' % n)
PY
    ); then ev "USB: $p ($id) given back to the thin client"; done=1
    else ev "USB: $p ($id) not given back: ${r:-failed}"; fi
  done
  # the drivers take a moment to bind and to make their devices (the sound card, /dev/video)
  [ $done = 1 ] && sleep 2
  return 0
}
# usb_reset_id VID:PID: a USB reset of that device (USBDEVFS_RESET); 1 = not there or not reset
usb_reset_id(){ local d id n
  for d in "$USB_SYS"/[0-9]*-[0-9]*; do
    usb_idv id "$d"; [ "$id" = "${1,,}" ] || continue
    usb_node n "$d" || return 1
    python3 -c "import fcntl,sys;fcntl.ioctl(open(sys.argv[1],'wb'),0x5514,0)" "$n" 2>/dev/null; return
  done
  return 1; }
# usb_dev_id NODE: VID:PID, lower case, of the USB device a device node is on (/dev/sdb1, /dev/video0: the first
# webcam), or nothing
usb_dev_id(){ udevadm info -q property -n "$1" 2>/dev/null | awk -F= '$1 == "ID_VENDOR_ID" {v = $2} $1 == "ID_MODEL_ID" {m = $2}
    END {if (v != "" && m != "") print tolower(v) ":" tolower(m)}'; }
# usb_redirected VID:PID: the device goes whole to Windows (USB_REDIRECT, stored in lower case): nothing of it is
# mounted here
usb_redirected(){ local u; local -a l; [ -n "$1" ] || return 1; read -ra l <<< "$(cfg USB_REDIRECT)"
  for u in "${l[@]}"; do [ "$u" = "$1" ] && return 0; done; return 1; }
