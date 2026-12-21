# FreeRDP for the kiosk: what the installed build can do, the devices and drives it gets, one connection.
# Part of kiosk.sh (split by what each part does);
# sourced by kiosk.sh only, after its state (the variables at its top) and the other libraries.
# --- FreeRDP: what it can do, the devices it gets -----------------------------------------------------------------
# Webcams and USB sound devices (headsets, speakerphones, the microphone of a webcam). Passed whole over USB they
# reach the VM as devices of the console session, and Windows does not offer their microphone to the apps of the
# remote session: the session sees no microphone and a meeting has picture but no sound. So the thin client keeps
# them: sound goes through the RDP audio channels and, with a FreeRDP that captures through the camera channel
# ([MS-RDPECAM] with Video4Linux, as Debian builds it), the picture through that channel (/dvc:rdpecam). Without it
# a webcam is still passed whole, for the picture. --buildconfig does not list channels: the client library is
# looked at instead.
# What this FreeRDP can do: the camera channel (HASCAM), the USB filter (USBFILTER, below), its version (FRV: the sign-in
# packages, below), UDP (HASUDP, MTUDP). Asked once per FreeRDP build, not at every start of the kiosk: asking is
# xfreerdp3 run four times and its client library searched, most of a second of a thin client before the sign-in screen.
# Kept in ~/.cache/openthinrdp/freerdp with what it was asked of: inode, size and time of xfreerdp3 and of its
# library (dpkg gives a file the time of its build, never an install time: only a new inode tells an update). Nothing
# before the sign-in needs it: a start without a valid file asks in the background, and what uses it calls frdp_caps.
# NTLM only: from FreeRDP 3.17 on "ntlm,!kerberos" does not exclude Kerberos, "none,ntlm" does.
# Kerberos only (RDP_AUTH=kerberos) the same way: the sign-in fails instead of falling back to NTLM.
# FreeRDP 3.34 and later: UDP with Soft-Sync (the dynamic channels move into the UDP tunnel, as before) only with
# /multitransport:udp; without it the client offers the reliable transport alone. An older FreeRDP takes no value there
# and would refuse it, so it is passed only when FreeRDP lists its values (tcp-only|udp|udp-preferred).
frdp_set(){ local ma mi   # HASCAM USB-filter version UDP multitransport-values
  HASCAM=$1 FRV=$3 HASUDP=$4 USBFILTER="" NTLMPKG='ntlm,!kerberos' KRBPKG='kerberos,!ntlm' MTUDP=()
  [ "$2" = 1 ] && { USBFILTER=",filter:03#09#0b#e0#01"; [ "$1" = 1 ] && USBFILTER+="#0e"; }
  if [[ $3 =~ ^([0-9]+)\.([0-9]+)\. ]]; then ma=${BASH_REMATCH[1]} mi=${BASH_REMATCH[2]}
    (( 10#$ma > 3 || (10#$ma == 3 && 10#$mi >= 17) )) && { NTLMPKG='none,ntlm'; KRBPKG='none,kerberos'; }
  fi
  [ "$4" = 1 ] && [ "$5" = 1 ] && MTUDP=(/multitransport:udp)
  FRCAPS=1; }
# VAR FILE... The helpers that write into a variable named by the caller (printf -v) keep their own under names no
# caller uses (_<function>...): bash scopes are dynamic, a local of the same name would take the value (see lib/usb.sh)
frdp_key(){ local _fko; _fko=$(stat -Lc '%i:%s:%Y' -- "${@:2}" 2>/dev/null); printf -v "$1" '%s' "${_fko//$'\n'/ }"; }
frdp_caps_read(){ local b k v cur key="" lib="" cam="" usbf="" frv="" udp="" mt=""
  hash xfreerdp3 2>/dev/null && b=${BASH_CMDS[xfreerdp3]} && [ -f "$FRCAPS_F" ] || return 1
  while IFS='=' read -r k v; do
    case "$k" in KEY) key=$v ;; LIB) lib=$v ;; HASCAM) cam=$v ;; USBF) usbf=$v ;; FRV) frv=$v ;; HASUDP) udp=$v ;; MT) mt=$v ;; esac
  done < "$FRCAPS_F"
  [[ $cam =~ ^[01]$ && $usbf =~ ^[01]$ && $udp =~ ^[01]$ && $mt =~ ^[01]$ && $frv =~ ^([0-9]+\.[0-9]+\.[0-9]+)?$ ]] || return 1
  frdp_key cur "$b" ${lib:+"$lib"}; [ -n "$key" ] && [ "$key" = "$cur" ] || return 1
  frdp_set "$cam" "$usbf" "$frv" "$udp" "$mt"; }
frdp_ask(){ local b lib h cam=0 usbf=0 frv udp=0 mt=0 t k
  hash xfreerdp3 2>/dev/null && b=${BASH_CMDS[xfreerdp3]} || { frdp_set 0 0 "" 0 0; return 0; }
  lib=$(ldd "$b" 2>/dev/null | sed -n 's/.*libfreerdp-client3[^ ]* => \([^ ]*\).*/\1/p' | head -1)
  [ -n "$lib" ] && grep -aq v4l_freerdp_rdpecam_client_subsystem_entry "$lib" && cam=1
  h=$(xfreerdp3 /help 2>/dev/null)
  [[ $h == *'filter:<class>'* ]] && usbf=1
  [[ $h == *'tcp-only|udp|udp-preferred'* ]] && mt=1
  frv=$(xfreerdp3 --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
  xfreerdp3 --buildconfig 2>/dev/null | grep -q 'WITH_RDPEUDP=ON' && udp=1
  frdp_set $cam $usbf "$frv" $udp $mt
  mkdir -p "${FRCAPS_F%/*}" 2>/dev/null && t=$(mktemp "$FRCAPS_F.XXXXXX" 2>/dev/null) || return 0
  frdp_key k "$b" ${lib:+"$lib"}
  printf 'KEY=%s\nLIB=%s\nHASCAM=%s\nUSBF=%s\nFRV=%s\nHASUDP=%s\nMT=%s\n' "$k" "$lib" $cam $usbf "$frv" $udp $mt > "$t" &&
    mv -f "$t" "$FRCAPS_F" || rm -f "$t"
  return 0; }
frdp_caps(){ [ "${FRCAPS:-}" = 1 ] || frdp_caps_read || frdp_ask; }
# The video engine of the processor encodes H.264 (VA-API): asked once per start of the device (vainfo takes a
# fraction of a second, too much at every connection)
va_h264(){ local v=""; { read -r v < "$OTR_KRUN/kiosk.vah264"; } 2>/dev/null
  if [ -z "$v" ]; then
    if vainfo --display drm 2>/dev/null | grep -q 'H264.*EncSlice'; then v=1; else v=0; fi
    echo "$v" > "$OTR_KRUN/kiosk.vah264" 2>/dev/null
  fi
  [ "$v" = 1 ]; }
# The largest resolution of the webcam offered to Windows (CAMERA_MAX): an app picks the largest it is offered, a 2K
# webcam more than a small processor reads and encodes in time. auto = 1080p when the video engine of the processor
# encodes H.264 (VA-API) and CAMERA_HWACCEL is on, else 720p.
cam_maxres(){ local m h; cfgv m CAMERA_MAX; cfgv h CAMERA_HWACCEL
  case "$m" in 720p) echo 1280x720 ;; 1080p) echo 1920x1080 ;; max) echo 0 ;;
    *) if [ "$h" = on ] && va_h264; then echo 1920x1080; else echo 1280x720; fi ;;
  esac; }
# the webcam passed whole over USB (a FreeRDP without the camera channel): its VID:PID, looked at when connecting
# (connect sets CAMID; it was read once at the start of the kiosk, and a webcam plugged in later was never passed)
cam_id(){ frdp_caps; [ "$HASCAM" = 0 ] || return 0; usb_dev_id /dev/video0; }
# Every connected USB device except keyboards and mice (HID boot protocol 1/2), hubs, Bluetooth, smart card
# readers, touch screens, network adapters, sound devices and, with the camera channel, webcams (see HASCAM).
# With USB_MODE=auto also the devices that are only storage: they stay here as drives (lib/usb.sh)
usb_all_ids(){
  local d i c p n m id prod loc skip audio video auto=0 touch; local -a nic=()
  touch=" $(touch_ids | tr '\n' ' ') "
  cfgv loc USB_LOCAL; loc=" ${loc,,} "; cfgv m USB_MODE; [ "$m" = auto ] && auto=1
  # the USB devices a network adapter of the device belongs to: given to Windows, the thin client would lose its
  # network and the session
  for n in /sys/class/net/*/device; do usb_up d "$n" && nic+=("$d"); done
  usb_devices
  for d in "${UD_DIR[@]}"; do
    [ -f "$d/idVendor" ] || continue
    skip=0; audio=0; video=0
    for i in "$d"/*:*; do
      c=""; { read -r c < "$i/bInterfaceClass"; } 2>/dev/null || continue
      case "$c" in
        09|e0|0b) skip=1 ;;     # hub, Bluetooth, smart card reader (goes with /smartcard through pcscd)
        03) p=""; { read -r p < "$i/bInterfaceProtocol"; } 2>/dev/null; case "$p" in 01|02) skip=1 ;; esac ;;
        01) audio=1 ;;
        0e) video=1 ;;
      esac
    done
    [ $video = 1 ] && [ "$HASCAM" = 1 ] && skip=1
    [ $audio = 1 ] && [ $video = 0 ] && skip=1
    for n in "${nic[@]}"; do [ "$n" -ef "$d" ] && skip=1; done
    usb_idv id "$d"
    case "$touch" in *" ${id,,} "*) skip=1 ;; esac
    # service controller of the hubs built into some monitors (Microchip USB27xx): useless to Windows,
    # it stays with a driver error in Device Manager
    prod=""; { read -r prod < "$d/product"; } 2>/dev/null; [ "$prod" = "Hub Controller" ] && skip=1
    [ $auto = 1 ] && usb_storage_only "$d" && skip=1
    # kept here by USB_LOCAL: a stick seen as a drive also in the "all" mode
    case "$loc" in *" ${id,,} "*) skip=1 ;; esac
    [ $skip = 0 ] && echo "$id"
  done | sort -u | tr '\n' ' '
}
# FreeRDP with the filter: option (upstream since 3.33, USBFILTER of frdp_set): devices plugged in during the session
# follow the same rules, HID, hubs, smart card readers, Bluetooth and sound devices stay here (with the camera channel
# webcams too), storage goes to Windows. A class matches the device or any of its interfaces.
usb_opt(){
  local m r loc ids l="" i s f; local -a a
  cfgv m USB_MODE; cfgv r USB_REDIRECT; cfgv loc USB_LOCAL; loc=" ${loc,,} "
  ids="${CAMID-} $r"
  case "$m" in disks|list) ;; *) ids+=" $(usb_all_ids)" ;; esac
  # smart card readers never go as whole devices, even when listed in USB_REDIRECT (pcscd owns them); nor the disk
  # the system runs from (a Raspberry Pi booting from USB, the live system on a stick)
  s=" $(usb_scard_ids) $(usb_system_ids | tr '\n' ' ') "
  # the words of the lists as they are, no file name expansion (an unquoted $ids would expand a * in USB_REDIRECT)
  read -ra a <<< "${ids,,}"
  if [ ${#a[@]} -gt 0 ]; then
    while read -r i; do
      [[ $i =~ ^[0-9a-f]{4}:[0-9a-f]{4}$ ]] && [[ $s != *" $i "* ]] && [[ $loc != *" $i "* ]] && l+="${l:+#}$i"
    done < <(printf '%s\n' "${a[@]}" | sort -u)
  fi
  # auto = a device that disconnects and comes back (keys that restart in another mode once they see a PC) is
  # passed again instead of being lost. The channel is always open, also without devices at login.
  # USB_MODE=disks: storage (class 08) stays here too, also when plugged in during the session: usb-mount.sh
  # mounts it and /drive:hotplug shows it in Windows. Without it FreeRDP takes the stick whole.
  # USB_MODE=auto: the same for devices plugged in during the session. FreeRDP's filter matches a class on any
  # interface, so a device with storage and something else plugged in then stays here too, its storage as a drive;
  # connected at sign-in it goes whole (usb_all_ids)
  # USB_MODE=list: only the devices of USB_REDIRECT, at sign-in and when plugged in during the session (FreeRDP
  # registers the listed ids for hotplug too), nothing else: no "auto", no stick as a drive (see DRIVES). Nothing
  # listed = no USB channel at all
  if [ "$m" = list ]; then [ -n "$l" ] && echo "/usb:id:$l"; return 0; fi
  f=${USBFILTER-}; [ -n "$f" ] && case "$m" in disks|auto) f+="#08" ;; esac
  echo "/usb:auto${l:+,id:$l}$f"
}

# --- a connection ---------------------------------------------------------------------------------------------------
# Stopped before FreeRDP started: the Cancel button, or the time limit of the attempt (session). connect looks between
# The steps of connect (one job each, they share its variables: the arguments o, the settings read). 130 = stopped, as
# connect says it.
# Webcams and sound devices given back, the camera reset: before anything is built
connect_prepare(){
  # webcams and sound devices back to their drivers, never while a FreeRDP of this kiosk holds them
  pgrep -u "$UID" -x xfreerdp3 >/dev/null || usb_reclaim "$RECLAIMED" "$HASCAM"
  # USB reset of the webcam before connecting: some webcams are not re-enumerated reliably otherwise. A second for it
  # to come back, only after a reset (not at every connection)
  [ -n "$CAMID" ] && usb_reset_id "$CAMID" && sleep 1
  conn_stopped && return 130
  return 0
}
# Who and where: the broker named for Kerberos, the user, the domain, the authentication and the certificate
connect_target(){
  # Kerberos (negotiate) needs the server's own name, not a shared alias or an address: see krb_host. A broker that
  # answered in a previous attempt of this sign-in while the VM was not ready (kiosk.brpin, written by session) is
  # taken again: the alias would pick one of the brokers at random, and the log would read as a fault of the broker
  # that answered first, with the VM still starting
  cfgv auth RDP_AUTH
  # a sign-in with a certificate (kiosk-signin.sh) is Kerberos only, whatever RDP_AUTH says
  [ "${SIGNIN_KIND-}" = cert ] && auth=kerberos
  if [ "$auth" != ntlm ]; then
    { read -r pin pinsrv < "$OTR_KRUN/kiosk.brpin"; } 2>/dev/null
    if [ "$pin" = "$3" ] && [ -n "$pinsrv" ]; then srv=$pinsrv; else srv=$(krb_host "$3"); fi
    [ "$srv" != "$3" ] && ev "broker $3: connecting to $srv (Kerberos$([ "$srv" = "$pinsrv" ] && echo ', the broker that answered before'))"
  fi
  conn_stopped && return 130
  echo "$3 $srv" > "$OTR_KRUN/kiosk.srv"
  o=(/v:"$srv" /u:"$1" /p:"$2")
  cfgv v DOMAIN; [ -n "$v" ] && o+=(/d:"$v")
  cfgv v LOAD_BALANCE_INFO; [ -n "$v" ] && o+=(/load-balance-info:"$v")
  if [ "${SIGNIN_KIND-}" = cert ]; then signin_options
  else case "$auth" in ntlm) o+=(/auth-pkg-list:"$NTLMPKG") ;; kerberos) o+=(/auth-pkg-list:"$KRBPKG") ;; esac; fi
  cfgv v RDP_CERT; case "$v" in ignore) o+=(/cert:ignore) ;; verify) o+=(/cert:deny) ;; *) o+=(/cert:tofu) ;; esac
  cfgv v RDP_GFX; [ -n "$v" ] && o+=(/gfx:"$v")
  return 0
}
# The network: the transport, the time limit, the RD Gateway
# shellcheck disable=SC2128,SC2178  # a and b are plain variables of connect (other functions of this file use the same names for arrays)
connect_network(){
  # auto and udp: the server measures the line (/network:auto) and lowers frame rate and quality when the
  # network or the server itself struggle. When UDP is blocked or fails FreeRDP goes on over TCP; with udp the
  # kiosk does not accept that (see session). No /auto-reconnect: when FreeRDP's own reconnection fails it
  # exits with code 1, the same code as an administrator disconnect, and the kiosk would stop. The kiosk
  # reopens the session instead, and every new connection tries UDP again.
  # tcp with a UDP-capable FreeRDP needs -multitransport.
  # /timeout: FreeRDP's TcpAckTimeout, 9 s by default, bounds two things: how long the connection may take to
  # become active (a broker preparing a virtual machine took 15 s, and the client gave up at 9 s) and how long the
  # TCP connection beside the UDP tunnel may go unacknowledged (on a line losing 60-70% of the packets the TCP
  # connection was given up at 9 s while the UDP tunnel still carried the session). 20 s and no more: a broker
  # that accepts the connection and then hangs costs this much on every attempt before the next one.
  o+=(/timeout:20000)
  # RD Gateway: the broker and the VM through it, over HTTPS, with the credentials of the session (FreeRDP's
  # default). FreeRDP carries no UDP through a gateway: with always no UDP is offered at all (-multitransport); with
  # detect FreeRDP declines it by itself when the connection goes through the gateway, and keeps it when the server
  # is reached straight (FreeRDP dda5414 and later; older builds decline it as soon as a gateway is set).
  # /network:auto stays: the server adapts frame rate and quality to the line, which matters most from outside.
  cfgv v RDP_GATEWAY; cfgv a RDP_GATEWAY_USE; cfgv b TRANSPORT
  # shellcheck disable=SC2054  # the commas are part of the FreeRDP option (/gateway:g:host,type:auto,...), not array separators
  if [ -n "$v" ]; then
    if [ "$a" = detect ]; then o+=(/gateway:g:"$v",type:auto,usage-method:detect)
    else o+=(/gateway:g:"$v",type:auto,usage-method:direct /network:auto -multitransport); fi
  fi
  if [ -n "$v" ] && [ "$a" != detect ]; then :
  # auto after the UDP transport stalled in this run (watchdog 3, $OTR_KRUN/kiosk.udpstall): TCP until the device restarts
  elif [ "$HASUDP" = 1 ] && [ "$b" != tcp ] && { [ "$b" = udp ] || [ ! -f "$OTR_KRUN/kiosk.udpstall" ]; }; then o+=(/network:auto "${MTUDP[@]}")
  elif [ "$HASUDP" = 1 ]; then o+=(/network:lan -multitransport)
  else o+=(/network:lan); fi
  return 0
}
# The screen and the keyboard: the layout, the bar and key that close the session, the monitors, the scale
# shellcheck disable=SC2128,SC2178  # a and b are plain variables of connect (other functions of this file use the same names for arrays)
connect_display(){
  cfgv v RDP_KEYBOARD; [ -n "$v" ] && o+=(/kbd:layout:"$v")
  # ways to close the session from the device (both off by default: in an office people leave from Windows):
  # FreeRDP's bar at the top of the screen (SESSION_BAR) with its close button, and a key combination of the site's
  # choice (SESSION_CLOSE_KEY, rdp-action.sh). Either ends like a disconnect from Windows (see the end of session())
  cfgv v SESSION_BAR
  # shellcheck disable=SC2054  # the comma is part of the FreeRDP option (sticky:off,default:visible), not an array separator
  [ "$v" = on ] && o+=(/floatbar:sticky:off,default:visible,show:fullscreen)
  cfgv v SESSION_CLOSE_KEY; [ -n "$v" ] && o+=(/action-script:"$OTR/rdp-action.sh")
  # every monitor when more than one shows its own picture (with /f the session is full screen on all of them). Not
  # on monitors that show the same picture (X started them as a clone: xr_scan): FreeRDP would give Windows one
  # desktop per monitor, drawn on top of each other (whatever two monitors are connected)
  cfgv v MULTIMON
  if [ "$v" != off ]; then
    local XRCSET=1 XRC; XRC=$(xrandr --current 2>/dev/null); xr_scan
    if [ ${#XR_OUT[@]} -gt 1 ]; then
      if [ "$XR_APART" = 1 ]; then o+=(/multimon)
      else ev "screen: ${#XR_OUT[@]} monitors show the same picture (X started them as a clone): the session on one screen"; fi
    fi
  fi
  # the scale of the screens as the display scale of Windows: the desktop as chosen, the device scale (store
  # apps) the nearest of 100, 140, 180. A /scale option in RDP_EXTRA wins.
  cfgv v RDP_EXTRA; read -ra extra <<< "$v"
  if [ "${SCALE:-100}" != 100 ] && [[ $v != */scale* ]]; then
    if [ "$SCALE" -ge 180 ]; then a=180; elif [ "$SCALE" -ge 140 ]; then a=140; else a=100; fi
    o+=(/scale-desktop:"$SCALE" /scale-device:"$a")
  fi
  return 0
}
# The devices: serial ports, USB, drives, touch, sound, the camera; what waits for the desktop
# shellcheck disable=SC2128,SC2178  # a and b are plain variables of connect (other functions of this file use the same names for arrays)
connect_devices(){
  for dev in /dev/ttyUSB* /dev/ttyACM* /dev/ttyS0; do [ -e "$dev" ] && { o+=(/serial:"COM$i,$dev"); i=$((i+1)); }; done
  usb=$(usb_opt); [ -n "$usb" ] && o+=("$usb")
  # the drives of the sticks mounted here (usb-mount.sh); with USB_MODE=list only those of USB_LOCAL, so none
  # without it: no USB storage reaches the session
  cfgv m USB_MODE; cfgv loc USB_LOCAL
  # shellcheck disable=SC2054  # the comma is part of the FreeRDP option (/drive:name,path), not an array separator
  DRIVES=(/drive:hotplug,'*'); [ "$m" = list ] && [ -z "$loc" ] && DRIVES=()
  [ -n "$(touch_ids)" ] && o+=(+multitouch)
  # microphone and speaker: the default of ALSA, which is PipeWire (pipewire-alsa). WirePlumber makes a USB
  # headset, speakerphone or webcam microphone the default as soon as it is plugged in and the built-in ones again when
  # it is unplugged (/etc/wireplumber/wireplumber.conf.d/91-openthinrdp-usb-first.conf), and the sound of the session
  # follows without reconnecting; Bluetooth headsets the same way. Choosing the USB card when
  # connecting would leave one plugged in later out of Windows until the next connection. The devices in use, in the events
  o+=(/microphone:sys:alsa); ev "sound: $(audio_defaults)"
  # the camera channel with its options (CAMERA_H264, CAMERA_HWACCEL, CAMERA_MAX): a FreeRDP without them ignores them
  if [ "$HASCAM" = 1 ]; then cfgv a CAMERA_H264; cfgv b CAMERA_HWACCEL; o+=("/dvc:rdpecam,h264:$a,hwaccel:$b,maxres:$(cam_maxres)"); fi
  # the USB devices passed whole wait for the desktop (usb-hold.sh): a device that hangs while Windows starts it
  # must not hold up the session's display. The watch of the session releases them 15 s after the window is up.
  read -ra held <<< "$(usb_opt_ids "$usb")"
  [ ${#held[@]} -gt 0 ] && sudo -n "$OTR/usb-hold.sh" hold "${held[@]}" >/dev/null 2>&1
  return 0
}
# FreeRDP started with the arguments through a pipe (its exit code is the result; 134 = a value it cannot be given)
connect_run(){
  # -toggle-fullscreen: Ctrl+Alt+Enter does not take the session out of full screen. Out of it the
  # window has a title bar: its X closes the session and the device switches off, its minimize hides the session.
  # RDP_EXTRA=+toggle-fullscreen gives it back
  all=("${o[@]}" /gdi:hw /bpp:32 /dynamic-resolution /f -toggle-fullscreen /smartcard "${DRIVES[@]}" "$snd" /clipboard "${extra[@]}")
  # The arguments reach FreeRDP through a pipe, one per line (/args-from:fd:3, FreeRDP 3.0.0 and later, 9b67ef1a8), not
  # on its command line: there the password sits in /proc/<pid>/cmdline, which every account of the device can read,
  # until FreeRDP blanks it after it parsed it. In that form an argument is one line, and an empty line ends them all
  # (cmdline.c, args_from_fp; the line breaks at its end are taken off): an empty one or one with a line break inside
  # cannot be passed as it is, and the attempt ends as a password refused (the only value that could have one).
  for v in "${all[@]}"; do
    if [ -z "$v" ] || [[ $v == *[$'\n\r']* ]]; then
      ev "connection of $1: a value with a line break cannot be given to FreeRDP (the password?): not connected"; return 134
    fi
  done
  printf -v v '%s\n' "${all[@]}"
  # setsid, input from /dev/null: no console for FreeRDP. Missing a user or a password it would ask for them on tty1,
  # where nobody can answer: stopped by the kernel (SIGTTOU), the screen stuck on "connecting" until switched off.
  # Without a console the question fails at once and the attempt ends with its error.
  # WLOG_FILTER: the dynamic channels the server opens go to the log (a few dozen lines per session, their data is not
  # logged): Windows opens TextInput_ServerToClientDVC when the user's shell is up, which tells the desktop from the
  # welcome or update screen in the same window (see shell_check)
  # stdbuf -oL: FreeRDP writes its INFO and DEBUG lines to stdout, which into a file is written in blocks of 4 KB, so
  # those lines reached kiosk.log only at the end of the session (or never, when FreeRDP is stopped at power off):
  # line by line they are there while the session runs (shell_check, diag-bundle.sh, keep-session-log.sh). The
  # channel opens on the desktop and without it the line reaches the log minutes later.
  # The list goes through a pipe of its own whatever its length (printf is the shell's own: no command line). Not a
  # here-string: bash makes one a pipe only while it fits in the pipe's buffer, a longer one (a long RDP_EXTRA, many
  # USB devices) a file in /tmp with the password in it.
  # kiosk.user: who the session is for, now that the user is not on the command line either (the report, the power off
  # hours and the jobs read it: lib/common.sh otr_session). Only the user, never the password.
  printf '%s\n' "$1" > "$OTR_KRUN/kiosk.user"
  WLOG_FILTER=com.freerdp.channels.drdynvc.client:DEBUG setsid -w stdbuf -oL xfreerdp3 /args-from:fd:3 3< <(printf '%s' "$v") \
    < /dev/null > "$OTR_KRUN/kiosk.log" 2>&1
  # (not the last command of the function: the shell stays FreeRDP's parent, the watch of the session looks for it there)
  rc=$?; rm -f "$OTR_KRUN/kiosk.user"; return $rc
}
# its steps and gives up with 130, so a Cancel pressed while it prepares does not wait for all of it, DNS included.
conn_stopped(){ [ -f "$OTR_KRUN/kiosk.cancel" ] || [ -f "$OTR_KRUN/kiosk.timeout" ]; }
# connect USER PASSWORD BROKER: one xfreerdp3 run; its exit code is the result. 130 = stopped before it started;
# 134 = a value FreeRDP cannot be given (a line break in the password), as a password refused.
connect(){
  frdp_caps; local CAMID=${CAMID-$(cam_id)}
  local srv=$3 v a b auth m loc pin="" pinsrv="" usb snd=/sound:sys:alsa dev i=1 rc
  local -a o extra held DRIVES all
  connect_prepare || return $?
  connect_target "$@" || return $?
  connect_network
  connect_display
  connect_devices
  connect_run "$@"; return $?
}
