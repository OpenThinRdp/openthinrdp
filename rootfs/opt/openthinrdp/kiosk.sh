#!/bin/bash
# OpenThinRDP kiosk: login form, RDP session through the broker, reconnection, settings dialog.
# openthinrdp-session.service runs this file, and this file starts the X server: systemd -> kiosk.sh -> Xorg (0.4.3;
# before, xinit, Openbox and on older versions startx and the shells of Debian came first). Openbox, the window manager,
# starts beside the kiosk once X is there, and nothing waits for it. The screen and the keyboard are set here.
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/usb.sh
export DISPLAY=:0 PYTHONNOUSERSITE=1 XAUTHORITY=${XDG_RUNTIME_DIR:-/run/user/$UID}/Xauthority

# --- the X server, started as xinit started it (its source, xinit.c, read line by line for this) -------------------
# - The key of X first: an MIT-MAGIC-COOKIE-1 of 16 random bytes for any name of the device (FamilyWild: X tied to the
#   name refused every new window after a rename), in the private folder of the session. Xorg reads it (-auth), the
#   kiosk's programs too (XAUTHORITY), ~/.Xauthority points to it for what root starts as the kiosk (schedule.sh).
# - Xorg started with SIGUSR1 ignored sends SIGUSR1 to its parent when it takes connections. The parent is a branch of
#   this script (a fork, no program of its own) with its trap set before Xorg starts, so the signal is never lost
#   (xinit blocks it before its fork); the branch tells the kiosk through a pipe. SIGTTIN and SIGTTOU ignored in Xorg,
#   as xinit does. The branch sees Xorg end and ends the kiosk, systemd the rest, and starts it all again. A stop of
#   the service ends every process of it: TERM, KILL after 10 s (TimeoutStopSec, xinit's 10 s).
# - -noreset: xinit keeps a connection to X open to the end, so that X never resets when its last window closes (black
#   screen and the keyboard layout lost between the sign-in form and the session). Xorg's own option does it.
# - The wait: the signal, 15 s at most; without it a try to connect every second while Xorg lives, 120 at most
#   (xinit's waitforserver). After the signal X takes connections at once: nothing more is tried.
( umask 077; { printf '\xff\xff\x00\x00\x00\x01\x30\x00\x12MIT-MAGIC-COOKIE-1\x00\x10'; head -c 16 /dev/urandom; } > "$XAUTHORITY.new" &&
  mv -f "$XAUTHORITY.new" "$XAUTHORITY" ) || { echo "the key of X could not be written: ${XAUTHORITY%/*}" >&2; exit 1; }
[ "$HOME/.Xauthority" -ef "$XAUTHORITY" ] || ln -sfn "$XAUTHORITY" "$HOME/.Xauthority" 2>/dev/null
exec {XFD}< <(
  trap 'echo up' USR1
  ( trap '' USR1 TTIN TTOU
    exec /usr/lib/xorg/Xorg :0 vt1 -keeptty -background none -nolisten tcp -noreset -auth "$XAUTHORITY" >&2 ) &
  x=$!
  while wait $x; s=$?; [ $s -gt 128 ] && kill -0 $x 2>/dev/null; do :; done
  echo "the X server ended (code $s): the kiosk ends with it, and systemd starts both again" >&2
  kill -TERM $$ 2>/dev/null )
otr_lang     # the texts, while Xorg starts
if ! read -r -t 15 -u $XFD _; then
  for i in $(seq 1 120); do xset q >/dev/null 2>&1 && break; sleep 1; done
  xset q >/dev/null 2>&1 || { echo "no X server after 2 minutes" >&2; exit 1; }
fi
# Beside the kiosk, nothing waits for them: Openbox (full screen, the keyboard to the window in front, notices above;
# it takes the windows already open when it comes; started again if it ever ends); the keyboard layout of the settings
# at once (#270) and the one X really has then, for the status (report.sh KEYBOARD_X; kbd_set when it changes); no
# screen saver or power saving of X; NumLock on (FreeRDP sends its state to Windows when connecting); and the kiosk's
# own account allowed whatever key it has (a program root starts for it with an old ~/.Xauthority)
hash openbox 2>/dev/null && { while :; do openbox --config-file "$OTR/openbox-rc.xml" >/dev/null 2>&1; sleep 1; done & }
KBSET=$(otr_keyboard)
{ setxkbmap "$KBSET"; setxkbmap -query | sed -n 's/^layout: *//p' > $OTR_KRUN/kiosk.kbd
  xset s off -dpms s noblank; numlockx on; xhost +si:localuser:"$(id -un)"; } >/dev/null 2>&1 &
# The sign-in screen and the other screens of ui.py (GTK); without the Python GTK bindings (a device updated without
# the Debian mirror) the yad dialogs of the earlier versions. Their files are looked at: it was Python started only to
# import GTK, a tenth of a second of a server before anything else (0.4.3). A sign-in screen that fails all the same
# turns this off (main loop).
GREETER=0
[ -f /usr/lib/python3/dist-packages/gi/__init__.py ] && compgen -G '/usr/lib/*/girepository-1.0/Gtk-3.0.typelib' >/dev/null && GREETER=1

# --- screen (#183) -------------------------------------------------------------------------------------------------
# DISPLAY_RESOLUTION on every monitor that offers it (native = its own); DISPLAY_SCALE for the screens of the device
# (ui.py: OTR_UI_SCALE; yad and the other GTK windows: GDK_DPI_SCALE), the web page (browser.sh) and the remote
# desktop (connect). Applied at the start and before every sign-in form when the settings or the monitors changed.
SCALE=100; DISP=""; DRES=""
# What X says of the monitors (xrandr --current): asked once per look and kept in XRC while it lasts (look sets it,
# display_modes asks again after changing a mode); elsewhere asked every time. It was asked up to eight times before
# the first sign-in form (0.4.3).
xr(){ if [ -n "${XRCSET:-}" ]; then printf '%s\n' "$XRC"; else xrandr --current 2>/dev/null; fi; }
# the connected monitors from left to right, and the modes one of them offers (WIDTHxHEIGHT, one per line)
outputs(){ xr | awk '/ connected/{x = 0; if (match($0, /[0-9]+x[0-9]+\+[0-9]+/)) { g = substr($0, RSTART, RLENGTH); sub(/.*\+/, "", g); x = g }; print x, $1}' | sort -n | awk '{print $2}'; }
out_modes(){ xr | awk -v o="$1" '$1 == o {f = 1; next} /^[^ ]/ {f = 0} f {print $1}'; }
# monitors side by side stay side by side, in the same order; one without the mode keeps its own resolution
display_modes(){ local res o prev="" side=0
  res=$(cfg DISPLAY_RESOLUTION); [ -n "$res" ] || res=native
  [ "$(xr | awk '/ connected/ && match($0, /[0-9]+x[0-9]+\+[0-9]+/) {g = substr($0, RSTART, RLENGTH); sub(/.*\+/, "", g); s[g] = 1} END {n = 0; for (k in s) n++; print n}')" -gt 1 ] && side=1
  for o in $(outputs); do
    if [ "$res" != native ] && out_modes "$o" | grep -qx "$res"; then xrandr --output "$o" --mode "$res" 2>/dev/null
    else
      [ "$res" != native ] && ev "screen $o has no $res mode: its own resolution kept"
      xrandr --output "$o" --auto 2>/dev/null
    fi
    [ $side = 1 ] && [ -n "$prev" ] && xrandr --output "$o" --right-of "$prev" 2>/dev/null
    prev=$o
  done
  [ -z "${XRCSET:-}" ] || XRC=$(xrandr --current 2>/dev/null); }
# the width of the widest monitor as it shows now
max_width(){ xr | awk '/ connected/ && match($0, /[0-9]+x[0-9]+\+/) {w = substr($0, RSTART, RLENGTH) + 0; if (w > m) m = w} END {if (m) print m}'; }
display_scale(){ local s; s=$(cfg DISPLAY_SCALE)
  case "$s" in 100|125|150|175|200) echo "$s" ;; *) [ "$(max_width)" -ge 3200 ] 2>/dev/null && echo 200 || echo 100 ;; esac; }
display_apply(){ local res sig
  res=$(cfg DISPLAY_RESOLUTION); [ -n "$res" ] || res=native
  sig="$res|$(cfg DISPLAY_SCALE)|$(outputs | tr '\n' ' ')|$(max_width)"
  [ "$sig" = "$DISP" ] && [ "${1:-}" != force ] && return 0
  DISP=$sig
  # the native resolution is what X starts with: nothing to change until another one is chosen
  if [ "$res" != native ] || [ "$DRES" != native ]; then display_modes; DRES=$res; fi
  SCALE=$(display_scale)
  export OTR_UI_SCALE=$SCALE GDK_DPI_SCALE=$((SCALE / 100)).$(printf '%02d' $((SCALE % 100)))
  { [ "$res" != native ] || [ "$SCALE" != 100 ]; } && ev "screen: resolution $res, scale $SCALE% ($(max_width) pixels wide)"
  return 0; }
# a size in pixels for a window of yad at the scale of the screens
pxs(){ echo $(( $1 * SCALE / 100 )); }

# Background: the boot splash is always the image's own; from here on the background picture of the site
# (management folder, otherwise the image's). Plymouth quits leaving its picture until X draws: no black gap.
# On a scaled screen the picture grows with it (a copy made once per picture and scale).
background(){ local s=$SPLASH
  command -v hsetroot >/dev/null || return 0
  if [ "$SCALE" != 100 ] && [ -f "$SPLASH" ]; then
    s=/tmp/otr-splash-$SCALE-$(echo "$SPLASH" | md5sum | cut -c1-8).png
    [ -s "$s" ] && [ "$s" -nt "$SPLASH" ] || python3 - "$SPLASH" "$s" "$SCALE" <<'PY' 2>/dev/null || s=$SPLASH
import sys, gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); k = int(sys.argv[3]) / 100
p.scale_simple(int(p.get_width() * k), int(p.get_height() * k), GdkPixbuf.InterpType.HYPER).savev(sys.argv[2], 'png', [], [])
PY
  fi
  hsetroot -add "$(cfg BG_TOP)" -add "$(cfg BG_BOTTOM)" -gradient 0 -center "$s" 2>/dev/null; }
# title, logo and background, read again before every form: a logo or background picture of the management folder
# (branding.sh) and new colors show up without restarting the kiosk; the screen settings too
LOOK=""
look(){
  local now XRCSET=1 XRC
  XRC=$(xrandr --current 2>/dev/null)
  # the first time, what the monitors show: X starts each on its preferred mode (+ in the list), a mode in use (*) that
  # is not the preferred one was set before (a kiosk started again in the same X session) and is put back when native
  # is chosen
  [ -n "$DRES" ] || DRES=$(xr | awk '/ connected/ {c = 1; next} /^[^ ]/ {c = 0} c && /\*/ && !/\+/ {n = 1} END {print (n ? "other" : "native")}')
  display_apply
  TITLE=$(cfg TITLE); LOGO=$(otr_logo); IMG=""; [ -f "$LOGO" ] && IMG="--image=$LOGO"
  SPLASH=$(otr_splash)
  now="$SPLASH $(stat -c %Y "$SPLASH" 2>/dev/null) $(cfg BG_TOP) $(cfg BG_BOTTOM) $SCALE $(max_width)"
  # the background drawn beside the kiosk: nothing waits for hsetroot
  [ "$now" = "$LOOK" ] || { LOOK=$now; background & }
}
look
ev "kiosk started"

# Screen always on. A monitor that powers on or wakes up AFTER X (slow HDMI, monitor off at boot) leaves X
# without outputs and the screen black for good: every 2 s check that each connected monitor has a picture,
# otherwise enable it and redraw background and login form.
monitor_watch(){
  while sleep 2; do
    # --current does not probe the monitor (no flicker); "connected (" = connected but no picture
    if xrandr --current 2>/dev/null | grep -qE ' connected (primary )?\('; then
      ev "monitor connected without picture: enabled"
      xrandr --auto 2>/dev/null; [ "$(cfg DISPLAY_RESOLUTION)" = native ] || display_modes; sleep 1
      xset s off -dpms s noblank 2>/dev/null
      SPLASH=$(otr_splash); background
      # the form was drawn for the wrong resolution: close it, the main loop draws it again
      pgrep -x xfreerdp3 >/dev/null || pkill -f -- '--class=OtrLogin' 2>/dev/null
    fi
  done
}
monitor_watch &

# Software update installing: a small notice in the top right corner while it lasts, so nobody switches the device
# off in the middle (the Shut down button waits for it anyway). Not during a remote session: it would cover it.
update_watch(){
  local y="" w bsig nsig
  bsig=$(stat -c %Y "$OTR_LIB"/branding/*.png 2>/dev/null | tr '\n' ' ')
  while sleep 5; do
    # a new logo or background picture of the management folder, new settings (central-apply.sh writes them only
    # when something changes: a default user that came after the form was drawn), or a new version offered to a
    # device without a management folder (update_question asks before the form): the sign-in screen again (not in a
    # session)
    # Never under somebody typing (#199): the form is closed only after 10 s without input, else again in 5 s
    nsig=$(stat -c %Y "$OTR_LIB"/branding/*.png "$OTR_CONF" /run/openthinrdp-update-offer 2>/dev/null | tr '\n' ' ')
    if [ "$nsig" != "$bsig" ]; then
      if pgrep -x xfreerdp3 >/dev/null; then bsig=$nsig
      elif [ "$(xprintidle 2>/dev/null || echo 60000)" -ge 10000 ]; then bsig=$nsig; pkill -f -- "--class=OtrLogin" 2>/dev/null; fi
    fi
    # not while the full screen power-off notice shows the same progress
    if updating && ! pgrep -x xfreerdp3 >/dev/null && [ ! -f $OTR_KRUN/openthinrdp-poweroff-pending ]; then
      if [ -z "$y" ] || ! kill -0 "$y" 2>/dev/null; then
        if [ $GREETER = 1 ]; then python3 "$OTR/ui.py" toast --text="$L_UPDATE_RUNNING (%p%)" 2>/dev/null & y=$!
        else
          w=$(xrandr --current 2>/dev/null | sed -n 's/.*current \([0-9]*\) x.*/\1/p' | head -1)
          yad --undecorated --skip-taskbar --on-top --no-focus --no-buttons --borders=10 --width=$(pxs 360) \
              --posx=$(( ${w:-1024} - $(pxs 380) )) --posy=20 --text="⟳  $L_UPDATE_RUNNING" 2>/dev/null & y=$!
        fi
      fi
    elif [ -n "$y" ]; then kill "$y" 2>/dev/null; y=""; fi
  done
}
update_watch &

# Pointer on the kiosk screens: hidden while the mouse is still, back as soon as it moves (unclutter-xfixes). Not in
# the remote desktop, where Windows draws its own pointer: stopped as soon as the desktop window is on screen.
pointer_idle_hide(){
  command -v unclutter >/dev/null || return 0
  pgrep -u "$(id -u)" -x unclutter >/dev/null || { unclutter --timeout 2 --jitter 3 --start-hidden --hide-on-touch >/dev/null 2>&1 & }
}
pointer_show(){ pkill -u "$(id -u)" -x unclutter 2>/dev/null; return 0; }
pointer_idle_hide

DEF=$(cfg DEFAULT_USER)

# Webcams and USB sound devices (headsets, speakerphones, the microphone of a webcam). Passed whole over USB they
# reach the VM as devices of the console session, and Windows does not offer their microphone to the apps of the
# remote session: the session sees no microphone and a meeting has picture but no sound. So the thin client keeps
# them: sound goes through the RDP audio channels and, with a FreeRDP that captures through the camera channel
# ([MS-RDPECAM] with Video4Linux, as Debian builds it), the picture through that channel (/dvc:rdpecam). Without it
# a webcam is still passed whole, for the picture. --buildconfig does not list channels: the client library is
# looked at instead.
# What this FreeRDP can do: the camera channel (HASCAM), the USB filter (USBFILTER, below), its version (FRV: the sign-in
# packages, below), UDP (HASUDP, MTUDP). Asked once per FreeRDP build, no longer at every start of the kiosk: that was
# xfreerdp3 run four times and its client library searched, most of a second of a thin client before the sign-in screen
# (0.4.3). Kept in ~/.cache/openthinrdp/freerdp with what it was asked of: inode, size and time of xfreerdp3 and of its
# library (dpkg gives a file the time of its build, never an install time: only a new inode tells an update). Nothing
# before the sign-in needs it: a start without a valid file asks in the background, and what uses it calls frdp_caps.
FRCAPS_F=$HOME/.cache/openthinrdp/freerdp
frdp_set(){ local ma mi   # HASCAM USB-filter version UDP multitransport-values
  HASCAM=$1 FRV=$3 HASUDP=$4 USBFILTER="" NTLMPKG='ntlm,!kerberos' KRBPKG='kerberos,!ntlm' MTUDP=()
  [ "$2" = 1 ] && { USBFILTER=",filter:03#09#0b#e0#01"; [ "$1" = 1 ] && USBFILTER+="#0e"; }
  if [[ $3 =~ ^([0-9]+)\.([0-9]+)\. ]]; then ma=${BASH_REMATCH[1]} mi=${BASH_REMATCH[2]}
    (( 10#$ma > 3 || (10#$ma == 3 && 10#$mi >= 17) )) && { NTLMPKG='none,ntlm'; KRBPKG='none,kerberos'; }
  fi
  [ "$4" = 1 ] && [ "$5" = 1 ] && MTUDP=(/multitransport:udp)
  FRCAPS=1; }
frdp_key(){ local o; o=$(stat -Lc '%i:%s:%Y' -- "${@:2}" 2>/dev/null); printf -v "$1" '%s' "${o//$'\n'/ }"; }   # VAR FILE...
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
frdp_caps_read || { frdp_ask >/dev/null 2>&1 & }
# The largest resolution of the webcam offered to Windows (CAMERA_MAX): an app picks the largest it is offered, a 2K
# webcam more than a small processor reads and encodes in time. auto = 1080p when the video engine of the processor
# encodes H.264 (VA-API) and CAMERA_HWACCEL is on, else 720p.
cam_maxres(){
  case "$(cfg CAMERA_MAX)" in 720p) echo 1280x720 ;; 1080p) echo 1920x1080 ;; max) echo 0 ;;
    *) if [ "$(cfg CAMERA_HWACCEL)" = on ] && vainfo --display drm 2>/dev/null | grep -q 'H264.*EncSlice'; then echo 1920x1080; else echo 1280x720; fi ;;
  esac
}
# the webcam passed whole over USB (a FreeRDP without the camera channel): its VID:PID, looked at when connecting
# (connect sets CAMID; it was read once at the start of the kiosk, and a webcam plugged in later was never passed)
cam_id(){ frdp_caps; [ "$HASCAM" = 0 ] || return 0
  udevadm info -q property -n /dev/video0 2>/dev/null | awk -F= '$1 == "ID_VENDOR_ID" {v = $2} $1 == "ID_MODEL_ID" {m = $2}
    END {if (v != "" && m != "") print v ":" m}'; }

# Touch screens (VID:PID) stay on the thin client and the touches go to Windows through the RDP touch channel
# (+multitouch). Passed whole over USB a touch screen reaches the VM as a raw device that is not tied to the
# session screen and does not work. Sources: $OTR_LIB/touch-usb (written by udev when the touch screen
# appears, so it counts even while unplugged) + the input devices the kernel marks as direct (INPUT_PROP_DIRECT).
touch_ids(){
  local i p d
  { cat "$OTR_LIB/touch-usb" 2>/dev/null
    for i in /sys/class/input/input*; do
      p=$(cat "$i/properties" 2>/dev/null); [ -n "$p" ] && (( 0x$p & 2 )) || continue
      d=$(readlink -f "$i/device"); while [ -n "$d" ] && [ "$d" != / ]; do
        [ -f "$d/idVendor" ] && { echo "$(cat "$d/idVendor"):$(cat "$d/idProduct")"; break; }; d=$(dirname "$d"); done
    done; } | tr 'A-F' 'a-f' | grep -E '^[0-9a-f]{4}:[0-9a-f]{4}$' | sort -u
}
# Every connected USB device except keyboards and mice (HID boot protocol 1/2), hubs, Bluetooth, smart card
# readers, touch screens, network adapters, sound devices and, with the camera channel, webcams (see HASCAM).
# With USB_MODE=auto also the devices that are only storage: they stay here as drives (lib/usb.sh)
usb_all_ids(){
  local d i skip dp n audio video touch=" $(touch_ids | tr '\n' ' ') " auto=0
  local loc=" $(cfg USB_LOCAL | tr 'A-F' 'a-f') "
  [ "$(cfg USB_MODE)" = auto ] && auto=1
  for d in "$USB_SYS"/[0-9]*-[0-9]*; do
    [ -f "$d/idVendor" ] || continue
    [ "$(cat "$d/bDeviceClass" 2>/dev/null)" = 09 ] && continue
    skip=0; audio=0; video=0
    for i in "$d"/*:*; do
      [ -f "$i/bInterfaceClass" ] || continue
      case "$(cat "$i/bInterfaceClass")" in
        09|e0|0b) skip=1 ;;     # hub, Bluetooth, smart card reader (goes with /smartcard through pcscd)
        03) case "$(cat "$i/bInterfaceProtocol")" in 01|02) skip=1 ;; esac ;;
        01) audio=1 ;;
        0e) video=1 ;;
      esac
    done
    [ $video = 1 ] && [ $HASCAM = 1 ] && skip=1
    [ $audio = 1 ] && [ $video = 0 ] && skip=1
    # USB network adapter: given to Windows, the thin client would lose its network and the session
    dp=$(readlink -f "$d")
    for n in /sys/class/net/*/device; do case "$(readlink -f "$n")" in "$dp"/*) skip=1 ;; esac; done
    case "$touch" in *" $(cat "$d/idVendor"):$(cat "$d/idProduct") "*) skip=1 ;; esac
    # service controller of the hubs built into some monitors (Microchip USB27xx): useless to Windows,
    # it stays with a driver error in Device Manager
    [ "$(cat "$d/product" 2>/dev/null)" = "Hub Controller" ] && skip=1
    [ $auto = 1 ] && usb_storage_only "$d" && skip=1
    # kept here by USB_LOCAL: a stick seen as a drive also in the "all" mode
    case "$loc" in *" $(cat "$d/idVendor"):$(cat "$d/idProduct") "*) skip=1 ;; esac
    [ $skip = 0 ] && echo "$(cat "$d/idVendor"):$(cat "$d/idProduct")"
  done | sort -u | tr '\n' ' '
}
# FreeRDP with the filter: option (upstream since 3.33, USBFILTER of frdp_set): devices plugged in during the session
# follow the same rules, HID, hubs, smart card readers, Bluetooth and sound devices stay here (with the camera channel
# webcams too), storage goes to Windows. A class matches the device or any of its interfaces.
usb_opt(){
  local ids="$CAMID $(cfg USB_REDIRECT)" l="" i x scard loc=" $(cfg USB_LOCAL | tr 'A-F' 'a-f') "
  case "$(cfg USB_MODE)" in disks|list) ;; *) ids="$ids $(usb_all_ids)" ;; esac
  # smart card readers never go as whole devices, even when listed in USB_REDIRECT (pcscd owns them); nor the disk
  # the system runs from (a Raspberry Pi booting from USB, the live system on a stick)
  scard=" $(for x in /sys/bus/usb/devices/*:*; do [ "$(cat "$x/bInterfaceClass" 2>/dev/null)" = 0b ] && echo "$(cat "${x%:*}/idVendor"):$(cat "${x%:*}/idProduct")"; done | sort -u | tr '\n' ' ') $(usb_system_ids | tr '\n' ' ') "
  for i in $(echo $ids | tr ' ' '\n' | tr 'A-F' 'a-f' | sort -u); do
    [[ $i =~ ^[0-9a-f]{4}:[0-9a-f]{4}$ ]] && [[ "$scard" != *" $i "* ]] && [[ "$loc" != *" $i "* ]] && l="$l${l:+#}$i"
  done
  # auto = a device that disconnects and comes back (keys that restart in another mode once they see a PC) is
  # passed again instead of being lost. The channel is always open, also without devices at login.
  # USB_MODE=disks: storage (class 08) stays here too, also when plugged in during the session: usb-mount.sh
  # mounts it and /drive:hotplug shows it in Windows. Without it FreeRDP took the stick whole (measured 13/10/2026).
  # USB_MODE=auto: the same for devices plugged in during the session. FreeRDP's filter matches a class on any
  # interface, so a device with storage and something else plugged in then stays here too, its storage as a drive;
  # connected at sign-in it goes whole (usb_all_ids)
  # USB_MODE=list (#245): only the devices of USB_REDIRECT, at sign-in and when plugged in during the session (FreeRDP
  # registers the listed ids for hotplug too), nothing else: no "auto", no stick as a drive (see DRIVES). Nothing
  # listed = no USB channel at all
  if [ "$(cfg USB_MODE)" = list ]; then [ -n "$l" ] && echo "/usb:id:$l"; return 0; fi
  local f=$USBFILTER; [ -n "$f" ] && case "$(cfg USB_MODE)" in disks|auto) f="$f#08" ;; esac
  echo "/usb:auto${l:+,id:$l}$f"
}
# ALSA card of a USB sound device kept on the thin client (see HASCAM): $1 = c for a microphone, p for a speaker,
# $2 = the /usb option (a device listed there is passed whole and FreeRDP holds it). Prints the card id.
usb_sound_card(){
  local ids=" $(echo "$2" | sed -n 's/.*,id:\([^,]*\).*/\1/p' | tr '#' ' ') " c u
  for c in /proc/asound/card[0-9]*; do
    u=$(cat "$c/usbid" 2>/dev/null); [ -n "$u" ] || continue
    case "$ids" in *" $u "*) continue ;; esac
    compgen -G "$c/pcm*$1" >/dev/null && { cat "$c/id"; return 0; }
  done
  return 1
}
# Webcams and USB sound devices kept on the thin client (see HASCAM) but left without their Linux driver: taken
# whole by an earlier session, or by an older kiosk that passed them over USB, they come back unbound and the
# session would have no camera and no USB microphone. The kernel is asked to attach its driver to those interfaces
# again (USBDEVFS_CONNECT, what libusb_attach_kernel_driver does; a USB reset does not, it only re-attaches the
# drivers an interface had). An interface already taken by the driver of another one answers "busy". Never during
# a session, once per device while the kiosk runs (connect runs in a subshell: the devices done are kept in a file).
RECLAIMED=$OTR_KRUN/kiosk.reclaimed; : > "$RECLAIMED"
usb_reclaim(){
  pgrep -x xfreerdp3 >/dev/null && return 0
  local d i c drv ifs id n done=0
  for d in /sys/bus/usb/devices/[0-9]*-[0-9]*; do
    [ -f "$d/busnum" ] || continue
    ifs=""
    for i in "$d"/*:*; do
      c=$(cat "$i/bInterfaceClass" 2>/dev/null) || continue
      case "$c" in 01) ;; 0e) [ $HASCAM = 1 ] || continue ;; *) continue ;; esac
      drv=$(basename "$(readlink "$i/driver" 2>/dev/null)" 2>/dev/null)
      { [ -z "$drv" ] || [ "$drv" = usbfs ]; } && ifs="$ifs $(cat "$i/bInterfaceNumber")"
    done
    id="$(cat "$d/idVendor"):$(cat "$d/idProduct")"
    [ -n "$ifs" ] && ! grep -qx "$id" "$RECLAIMED" 2>/dev/null || continue
    echo "$id" >> "$RECLAIMED"
    n=$(printf '/dev/bus/usb/%03d/%03d' "$(cat "$d/busnum")" "$(cat "$d/devnum")")
    # struct usbdevfs_ioctl { int ifno; int ioctl_code; void *data; } with USBDEVFS_CONNECT, through USBDEVFS_IOCTL
    python3 - "$n" $ifs <<'PY' 2>/dev/null && { ev "USB: $(cat "$d/product" 2>/dev/null) ($id) given back to the thin client"; done=1; }
import errno, fcntl, struct, sys
f = open(sys.argv[1], 'wb')
for n in sys.argv[2:]:
    try: fcntl.ioctl(f, 0xC0105512, struct.pack('iiQ', int(n, 16), 0x5517, 0))
    except OSError as e:
        if e.errno != errno.EBUSY: raise
PY
  done
  [ $done = 1 ] && sleep 2
  return 0
}
# USB reset of the webcam before connecting: some webcams are not re-enumerated reliably otherwise
reset_cam(){
  [ -z "$CAMID" ] && return
  local n pr
  for n in /dev/bus/usb/*/*; do
    pr=$(udevadm info -q property -n "$n" 2>/dev/null)
    if echo "$pr" | grep -qi "ID_VENDOR_ID=${CAMID%:*}" && echo "$pr" | grep -qi "ID_MODEL_ID=${CAMID#*:}"; then
      python3 -c "import fcntl,sys;fcntl.ioctl(open(sys.argv[1],'wb'),0x5514,0)" "$n" 2>/dev/null
      break
    fi
  done
}

# (frdp_set) NTLM only: since FreeRDP 3.17 "ntlm,!kerberos" no longer excludes Kerberos, "none,ntlm" does (FreeRDP
# #11818). Kerberos only (RDP_AUTH=kerberos) the same way: the sign-in fails instead of falling back to NTLM.
# FreeRDP 3.34 and later: UDP with Soft-Sync (the dynamic channels move into the UDP tunnel, as before) only with
# /multitransport:udp; without it the client offers the reliable transport alone. An older FreeRDP takes no value there
# and would refuse it, so it is passed only when FreeRDP lists its values (tcp-only|udp|udp-preferred).

# connect USER PASSWORD BROKER: one xfreerdp3 run; its exit code is the result
connect(){
  frdp_caps; local CAMID=${CAMID-$(cam_id)}
  usb_reclaim; reset_cam; sleep 1
  local srv=$3
  # Kerberos (negotiate) needs the server's own name, not a shared alias or an address: see krb_host. A broker that
  # answered in an earlier attempt of this sign-in while the VM was not ready (kiosk.brpin, written by session) is
  # taken again: the alias would pick one of the brokers at random, and the log read as if the first had failed
  # (09/12/2026: attempt 1 on one broker, VM still starting; attempt 2 on the other one, read as a broker fault)
  if [ "$(cfg RDP_AUTH)" != ntlm ]; then
    local pin="" pinsrv=""; { read -r pin pinsrv < $OTR_KRUN/kiosk.brpin; } 2>/dev/null
    if [ "$pin" = "$3" ] && [ -n "$pinsrv" ]; then srv=$pinsrv; else srv=$(krb_host "$3"); fi
    [ "$srv" != "$3" ] && ev "broker $3: connecting to $srv (Kerberos$([ "$srv" = "$pinsrv" ] && echo ', the broker that answered before'))"
  fi
  echo "$3 $srv" > $OTR_KRUN/kiosk.srv
  local -a o=(/v:"$srv" /u:"$1" /p:"$2") extra
  local v i=1 dev usb mic
  v=$(cfg DOMAIN); [ -n "$v" ] && o+=(/d:"$v")
  v=$(cfg LOAD_BALANCE_INFO); [ -n "$v" ] && o+=(/load-balance-info:"$v")
  case "$(cfg RDP_AUTH)" in ntlm) o+=(/auth-pkg-list:"$NTLMPKG") ;; kerberos) o+=(/auth-pkg-list:"$KRBPKG") ;; esac
  case "$(cfg RDP_CERT)" in ignore) o+=(/cert:ignore) ;; verify) o+=(/cert:deny) ;; *) o+=(/cert:tofu) ;; esac
  v=$(cfg RDP_GFX); [ -n "$v" ] && o+=(/gfx:"$v")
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
  # is reached straight (FreeRDP dda5414; the earlier one declined it as soon as a gateway was set).
  # /network:auto stays: the server adapts frame rate and quality to the line, which matters most from outside.
  v=$(cfg RDP_GATEWAY)
  if [ -n "$v" ]; then
    if [ "$(cfg RDP_GATEWAY_USE)" = detect ]; then o+=(/gateway:g:"$v",type:auto,usage-method:detect)
    else o+=(/gateway:g:"$v",type:auto,usage-method:direct /network:auto -multitransport); fi
  fi
  if [ -n "$v" ] && [ "$(cfg RDP_GATEWAY_USE)" != detect ]; then :
  # auto after the UDP transport stalled in this run (watchdog 3, $OTR_KRUN/kiosk.udpstall): TCP until the device restarts
  elif [ $HASUDP = 1 ] && [ "$(cfg TRANSPORT)" != tcp ] && { [ "$(cfg TRANSPORT)" = udp ] || [ ! -f $OTR_KRUN/kiosk.udpstall ]; }; then o+=(/network:auto "${MTUDP[@]}")
  elif [ $HASUDP = 1 ]; then o+=(/network:lan -multitransport)
  else o+=(/network:lan); fi
  v=$(cfg RDP_KEYBOARD); [ -n "$v" ] && o+=(/kbd:layout:"$v")
  # ways to close the session from the device (0.3.6, both off by default: in an office people leave from Windows):
  # FreeRDP's bar at the top of the screen (SESSION_BAR) with its close button, and a key combination of the site's
  # choice (SESSION_CLOSE_KEY, rdp-action.sh). Either ends like a disconnect from Windows (see the end of session())
  [ "$(cfg SESSION_BAR)" = on ] && o+=(/floatbar:sticky:off,default:visible,show:fullscreen)
  [ -n "$(cfg SESSION_CLOSE_KEY)" ] && o+=(/action-script:"$OTR/rdp-action.sh")
  # every monitor when more than one is connected (with /f the session is full screen on all of them)
  [ "$(cfg MULTIMON)" != off ] && [ "$(xrandr --current 2>/dev/null | grep -c ' connected')" -gt 1 ] && o+=(/multimon)
  # the scale of the screens as the display scale of Windows (#183): the desktop as chosen, the device scale (store
  # apps) the nearest of 100, 140, 180. A /scale option in RDP_EXTRA wins.
  if [ "${SCALE:-100}" != 100 ] && [[ $(cfg RDP_EXTRA) != */scale* ]]; then
    o+=(/scale-desktop:"$SCALE" /scale-device:$( [ "$SCALE" -ge 180 ] && echo 180 || { [ "$SCALE" -ge 140 ] && echo 140 || echo 100; } ))
  fi
  for dev in /dev/ttyUSB* /dev/ttyACM* /dev/ttyS0; do [ -e "$dev" ] && { o+=(/serial:"COM$i,$dev"); i=$((i+1)); }; done
  usb=$(usb_opt); [ -n "$usb" ] && o+=("$usb")
  # the drives of the sticks mounted here (usb-mount.sh); with USB_MODE=list only those of USB_LOCAL, so none
  # without it: no USB storage reaches the session (#245)
  local -a DRIVES=(/drive:hotplug,'*'); [ "$(cfg USB_MODE)" = list ] && [ -z "$(cfg USB_LOCAL)" ] && DRIVES=()
  [ -n "$(touch_ids)" ] && o+=(+multitouch)
  # microphone and speaker: those of a USB headset, speakerphone or webcam when there is one, else the built-in
  # ones (see HASCAM); plughw converts to the rate and channels the session asks for. The speaker on otrcard:
  # FreeRDP opens the mixer of the same device name, and with plughw ("Invalid CTL") it gave up the sound entirely:
  # no USB speaker ever played (Jabra SPEAK 510, Discussions #3). otrcard (/etc/alsa/conf.d): plughw with a mixer
  local snd=/sound:sys:alsa card
  if card=$(usb_sound_card c "$usb"); then o+=(/microphone:sys:alsa,dev:plughw:CARD="$card"); ev "microphone: USB ($card)"
  else o+=(/microphone:sys:alsa); fi
  card=$(usb_sound_card p "$usb") && { snd=/sound:sys:alsa,dev:otrcard:CARD="$card"; ev "speaker: USB ($card)"; }
  # the camera channel with its options (CAMERA_H264, CAMERA_HWACCEL, CAMERA_MAX): a FreeRDP without them ignores them
  [ $HASCAM = 1 ] && o+=(/dvc:rdpecam,h264:$(cfg CAMERA_H264),hwaccel:$(cfg CAMERA_HWACCEL),maxres:$(cam_maxres))
  read -ra extra <<< "$(cfg RDP_EXTRA)"
  # the USB devices passed whole wait for the desktop (usb-hold.sh): a device that hangs while Windows starts it
  # must not hold up the session's display. The progress loop releases them 15 s after the window is up.
  local held; held=$(echo "$usb" | sed -n 's/.*,id:\([^,]*\).*/\1/p' | tr '#' ' ')
  [ -n "$held" ] && sudo -n "$OTR/usb-hold.sh" hold $held >/dev/null 2>&1
  # setsid, input from /dev/null: no console for FreeRDP. Missing a user or a password it would ask for them on tty1,
  # where nobody can answer: stopped by the kernel (SIGTTOU), the screen stuck on "connecting" until switched off.
  # Without a console the question fails at once and the attempt ends with its error.
  # -toggle-fullscreen: Ctrl+Alt+Enter no longer takes the session out of full screen (0.3.6, #201). Out of it the
  # window had a title bar: its X closed the session and the device switched off, its minimize hid the session.
  # RDP_EXTRA=+toggle-fullscreen gives it back
  # WLOG_FILTER: the dynamic channels the server opens go to the log (a few dozen lines per session, their data is not
  # logged): Windows opens TextInput_ServerToClientDVC when the user's shell is up, which tells the desktop from the
  # welcome or update screen in the same window (see shell_check)
  # stdbuf -oL: FreeRDP writes its INFO and DEBUG lines to stdout, which into a file is written in blocks of 4 KB, so
  # those lines reached kiosk.log only at the end of the session (or never, when FreeRDP is stopped at power off):
  # line by line they are there while the session runs (shell_check, diag-bundle.sh, keep-session-log.sh). Seen
  # 09/12/2026 on the QEMU bench: the channel opened on the desktop, the line not in the log 2 minutes later.
  WLOG_FILTER=com.freerdp.channels.drdynvc.client:DEBUG setsid -w stdbuf -oL xfreerdp3 "${o[@]}" /gdi:hw /bpp:32 /dynamic-resolution /f -toggle-fullscreen /smartcard "${DRIVES[@]}" \
    "$snd" /clipboard "${extra[@]}" < /dev/null > $OTR_KRUN/kiosk.log 2>&1
}

# --- settings dialog ----------------------------------------------------------------------------
# prefix /23 -> 255.255.254.0
pfx2mask(){ local p=$1 m="" i o; for i in 1 2 3 4; do if [ $p -ge 8 ]; then o=255; p=$((p-8)); else o=$(( 256 - (1 << (8-p)) )); [ $p -eq 0 ] && o=0; p=0; fi; m="$m${m:+.}$o"; done; echo $m; }
# combo VALUE VALUES_ARRAY LABELS_ARRAY: yad list "a!^b!c" with the label of VALUE selected
combo(){ local cur=$1 i out=""; local -n vs=$2 ls=$3; local seen=0
  for i in "${!vs[@]}"; do out+="${out:+!}$([ "${vs[$i]}" = "$cur" ] && echo '^')${ls[$i]}"; [ "${vs[$i]}" = "$cur" ] && seen=1; done
  # a value the list does not know stays in the list as itself: yad would select the first entry and unlabel() would give
  # it back, so a Save wrote a value the device did not have (a language of a newer version, a mode of a newer manager)
  # (#201). An empty value is the first entry, as before
  [ $seen = 1 ] || [ -z "$cur" ] || out+="${out:+!}^${cur}"
  echo "$out"; }
# unlabel LABEL VALUES_ARRAY LABELS_ARRAY: the value behind a label chosen in a combo
unlabel(){ local lab=$1 i; local -n vs=$2 ls=$3
  for i in "${!ls[@]}"; do [ "${ls[$i]}" = "$lab" ] && { echo "${vs[$i]}"; return; }; done
  # a label no entry carries is the value combo() added as itself: given back unchanged, never the first entry (that
  # silently replaced a value this build does not know with another one at the next Save)
  if [ -n "$lab" ]; then echo "$lab"; else echo "${vs[0]}"; fi; }
# the settings can be protected by a PIN (SETTINGS_PIN_SHA256): anyone at the device could change the broker.
# The value is pbkdf2-sha256:<iterations>:<salt>:<key> (salted and slow: a short PIN is not reversed in seconds
# by whoever gets the settings file) or, as set by 0.1.4 and earlier, the plain SHA-256 of the PIN.
pin_match(){ otr_pin_match "$1"; }   # PIN on stdin, stored value in $1 (lib/common.sh)
pin_ok(){
  local h p r=99; h=$(cfg SETTINGS_PIN_SHA256); [ -z "$h" ] && { PIN_TYPED=""; return 0; }
  # typed less than 2 minutes ago (from the settings to the Wi-Fi page and back): not asked again
  [ "${PIN_UNTIL:-0}" -gt "$(date +%s)" ] && return 0; PIN_TYPED=""
  if [ $GREETER = 1 ]; then
    p=$(ui pin --heading="$(plain "$L_PIN_ASK")" --t-save="$L_OK" --t-close="$L_CANCEL"); r=$?
    [ $r = 11 ] && return 1
  fi
  # the yad dialog when the screen of ui.py did not work: the settings must always be reachable.
  # Enter in the entry field presses the LAST button: OK goes last
  if [ $r != 0 ]; then
    p=$(yad --entry --hide-text $IMG --title="$TITLE" --center --text="$L_PIN_ASK" --button="$L_CANCEL:1" --button="$L_OK:0" 2>/dev/null) || return 1
  fi
  # kept in memory for those 2 minutes: the scripts that save (save-config.sh, wifi.sh, through sudo) check it again
  printf "%s" "$p" | pin_match "$h" && { PIN_UNTIL=$(( $(date +%s) + 120 )); PIN_TYPED=$p; return 0; }
  ev "settings: wrong PIN"
  if [ $GREETER = 1 ]; then ui message --icon=error --heading="$(plain "$L_PIN_WRONG")" --timeout=3 >/dev/null
  else yad --error --center --timeout=3 --text="$L_PIN_WRONG" 2>/dev/null; fi
  return 1
}
# the settings screen of ui.py (form): sections, and per field KEY type label value choices hint (tab separated).
# Reads the values of settings_dialog (bash: the caller's locals are visible here)
settings_spec(){
  local t=$'\t'
  sec(){ printf 'S\t%s\n' "$1"; }
  fld(){ printf 'F\t%s\t%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "${4//$t/ }" "$5" "$6"; }
  chs(){ local -n vs=$1 ls=$2; local i o=""; for i in "${!vs[@]}"; do o+="${o:+|}${vs[$i]}=${ls[$i]}"; done; printf '%s' "$o"; }
  # domain or not first: without a domain (one PC or VM) only what that needs is shown, the rest keeps its value hidden
  sec "$L_SEC_REMOTE"
  fld SETUP choice "$L_F_SETUP" "$kind" "$(chs SETV SETL)" "$L_H_SETUP"
  fld HOSTNAME text "$L_F_HOSTNAME" "$h" "" "$L_H_HOSTNAME"
  if [ "$kind" = workgroup ]; then
    fld BROKER combo "$L_F_PC" "$br" "$found" "$L_H_PC"
    fld CONNECTIONS text "$L_F_CONNS" "$conns" "" "$L_H_CONNS"
    fld DEFAULT_USER text "$L_F_USER" "$u" "" "$L_H_USER_WORKGROUP"
    fld REMEMBER_PASSWORD choice "$L_F_REMEMBER" "$rem" "$(chs ONV ONL)" "$L_H_REMEMBER"
    fld WAKE_MAC text "$L_F_WAKEMAC" "$wmac" "" "$L_H_WAKEMAC"
    fld TRANSPORT choice "$L_F_TRANSPORT" "$tr" "$(chs TRV TRL)" "$L_H_TRANSPORT"
  else
    fld DEFAULT_USER text "$L_F_USER" "$u" "" "$L_H_USER"
    fld BROKER text "$L_F_BROKER" "$br" "" "$L_H_BROKER"
    fld BROKER_FALLBACK text "$L_F_FALLBACK" "$brf" "" "$L_H_FALLBACK"
    fld DOMAIN text "$L_F_DOMAIN" "$dom" "" "$L_H_DOMAIN"
    fld LOAD_BALANCE_INFO text "$L_F_COLLECTION" "$lbi" "" "$L_H_COLLECTION"
    fld TRANSPORT choice "$L_F_TRANSPORT" "$tr" "$(chs TRV TRL)" "$L_H_TRANSPORT"
  fi
  fld SHUTDOWN_SECS text "$L_F_SHUTDOWN" "$off" "" "$L_H_SHUTDOWN"
  fld SESSION_BAR choice "$L_F_SESSIONBAR" "$sbar" "$(chs ONV ONL)" "$L_H_SESSIONBAR"
  fld SESSION_CLOSE_KEY text "$L_F_CLOSEKEY" "$ckey" "" "$L_H_CLOSEKEY"
  # the screen (#183): the resolutions the main monitor offers, the scale, every monitor or the main one only
  sec "$L_SEC_SCREEN"
  fld DISPLAY_RESOLUTION choice "$L_F_RESOLUTION" "$dres" "$(chs RESV RESL)" "$L_H_RESOLUTION"
  fld DISPLAY_SCALE choice "$L_F_SCALE" "$dsc" "$(chs SCV SCL)" "$L_H_SCALE"
  fld MULTIMON choice "$L_F_MULTIMON" "$mm" "$(chs MMV MML)" "$L_H_MULTIMON"
  sec "$L_SEC_NETWORK"
  fld NETMODE choice "$L_F_NETWORK" "$nm" "$(chs NETV NETL)" "$L_H_NETWORK"
  fld IPADDR text "$L_F_IP" "$ip" "" "$L_H_IP"
  fld NETMASK text "$L_F_NETMASK" "$mask" "" "$L_H_NETMASK"
  fld GATEWAY text "$L_F_GATEWAY" "$gw" "" "$L_H_GATEWAY"
  fld DNS1 text "$L_F_DNS1" "$d1" "" "$L_H_DNS1"
  fld DNS2 text "$L_F_DNS2" "$d2" "" "$L_H_DNS2"
  fld NTP text "$L_F_NTP" "$ntp" "" "$L_H_NTP"
  fld TIMEZONE tz "$L_F_TZ" "$tz" "" "$L_H_TZ"
  sec "$L_SEC_WIFI"
  fld WIFI choice "$L_F_WIFI" "$wf" "$(chs ONV ONL)" "$L_H_WIFI"
  fld WIFI_SSID text "$L_F_SSID" "$ws" "" "$L_H_SSID"
  fld WIFI_SECURITY choice "$L_F_WIFISEC" "$wsec" "$(chs WSECV WSECL)" "$L_H_WIFISEC"
  fld WIFI_PSK password "$L_F_WIFIPSK" "" "" "$L_H_WIFIPSK"
  if [ "$kind" = workgroup ]; then
    sec "$L_SEC_TAILSCALE"
    fld VPN choice "$L_F_TAILSCALE" "$vpn" "$(chs VPNV VPNL)" "$L_H_TAILSCALE"
    fld TS_STATE ro "$L_F_STATUS" "$tss" "" ""
    sec "$L_SEC_USB"
    fld USB_MODE choice "$L_F_USBMODE" "$um" "$(chs USBV USBL)" "$L_H_USBMODE"
    sec "$L_SEC_POWER"
    fld POWER_ON_TIME text "$L_F_POWERON" "$pon" "" "$L_H_POWERON"
    fld POWER_OFF_TIME text "$L_F_POWEROFF" "$poff" "" "$L_H_POWEROFF"
    fld POWER_ON_DAYS text "$L_F_DAYS" "$pdays" "" "$L_H_DAYS"
    sec "$L_SEC_SYSTEM"
    fld SECURITY_UPDATES choice "$L_F_UPDATES" "$su" "$(chs ONV ONL)" "$L_H_UPDATES"
    fld LANGUAGE choice "$L_F_LANGUAGE" "$ln" "$(chs LNV LNL)" "$L_H_LANGUAGE"
    fld KEYBOARD choice "$L_F_KEYBOARD" "$kb" "$(chs KBV KBL)" "$L_H_KEYBOARD"
    fld ANON_STATS choice "$L_F_ANON" "$an" "$(chs STV STL)" "$L_H_ANON"
    return
  fi
  sec "$L_SEC_DOT1X"
  fld DOT1X_STATE ro "$L_F_STATUS" "$d1xs" "" ""
  fld DOT1X choice "$L_F_DOT1X" "$d1x" "$(chs D1XV D1XL)" "$L_H_DOT1X"
  fld EAP_IDENTITY text "$L_F_EAPID" "$eid" "" "$L_H_EAPID"
  fld EAP_ANONYMOUS text "$L_F_EAPANON" "$ean" "" "$L_H_EAPANON"
  fld EAP_PASSWORD password "$L_F_EAPPW" "" "" "$L_H_EAPPW"
  fld EAP_CA text "$L_F_EAPCA" "$eca" "" "$L_H_EAPCA"
  fld EAP_SERVER_NAME text "$L_F_EAPSERVER" "$esn" "" "$L_H_EAPSERVER"
  sec "$L_SEC_USB"
  fld USB_MODE choice "$L_F_USBMODE" "$um" "$(chs USBV USBL)" "$L_H_USBMODE"
  fld USB_REDIRECT text "$L_F_USBLIST" "$ur" "" "$L_H_USBLIST"
  fld USB_LOCAL text "$L_F_USBLOCAL" "$ul" "" "$L_H_USBLOCAL"
  sec "$L_SEC_WEB"
  fld WEB_BUTTON choice "$L_F_WEB" "$wb" "$(chs WEBV WEBL)" "$L_H_WEB"
  fld BROWSER choice "$L_F_BROWSER" "$bro" "$(chs BROV BROL)" "$L_H_BROWSER"
  fld WEB_URL text "$L_F_WEBURL" "$wu" "" "$L_H_WEBURL"
  fld KIOSK_URL text "$L_F_KIOSKURL" "$ku" "" "$L_H_KIOSKURL"
  fld KIOSK_RELOAD_MIN text "$L_F_RELOAD" "$kr" "" "$L_H_RELOAD"
  sec "$L_SEC_POWER"
  fld POWER_ON_TIME text "$L_F_POWERON" "$pon" "" "$L_H_POWERON"
  fld POWER_OFF_TIME text "$L_F_POWEROFF" "$poff" "" "$L_H_POWEROFF"
  fld POWER_ON_DAYS text "$L_F_DAYS" "$pdays" "" "$L_H_DAYS"
  sec "$L_SEC_MGMT"
  fld MGMT_SHARE text "$L_F_SHARE" "$share" "" "$L_H_SHARE"
  fld MGMT_USER text "$L_F_MGMTUSER" "$mu" "" "$L_H_MGMTUSER"
  fld MGMT_PASSWORD password "$L_F_MGMTPW" "" "" "$L_H_MGMTPW"
  fld SECURITY_UPDATES choice "$L_F_UPDATES" "$su" "$(chs ONV ONL)" "$L_H_UPDATES"
  fld LANGUAGE choice "$L_F_LANGUAGE" "$ln" "$(chs LNV LNL)" "$L_H_LANGUAGE"
  fld KEYBOARD choice "$L_F_KEYBOARD" "$kb" "$(chs KBV KBL)" "$L_H_KEYBOARD"
  fld ANON_STATS choice "$L_F_ANON" "$an" "$(chs STV STL)" "$L_H_ANON"
}
# KEY=value lines of the settings screen into the values of settings_dialog
settings_read(){
  local l v
  while IFS= read -r l; do
    v=${l#*=}
    case ${l%%=*} in
      HOSTNAME) h=$v ;; DEFAULT_USER) u=$v ;; BROKER) br=$v ;; BROKER_FALLBACK) brf=$v ;; DOMAIN) dom=$v ;;
      LOAD_BALANCE_INFO) lbi=$v ;; NETMODE) nm=$v ;; IPADDR) ip=$v ;; NETMASK) mask=$v ;; GATEWAY) gw=$v ;;
      DNS1) d1=$v ;; DNS2) d2=$v ;; NTP) ntp=$v ;; SHUTDOWN_SECS) off=$v ;; SESSION_THRESHOLD) thr=$v ;; SESSION_BAR) sbar=$v ;; SESSION_CLOSE_KEY) ckey=$v ;;
      TRANSPORT) tr=$v ;; LANGUAGE) ln=$v ;; MGMT_SHARE) share=$v ;; MGMT_USER) mu=$v ;; MGMT_PASSWORD) mp=$v ;;
      USB_MODE) um=$v ;; USB_REDIRECT) ur=$v ;; USB_LOCAL) ul=$v ;; SECURITY_UPDATES) su=$v ;; ANON_STATS) an=$v ;; TIMEZONE) tz=$v ;; WEB_BUTTON) wb=$v ;; WEB_URL) wu=$v ;;
      KIOSK_URL) ku=$v ;; KIOSK_RELOAD_MIN) kr=$v ;; POWER_ON_TIME) pon=$v ;; POWER_OFF_TIME) poff=$v ;;
      POWER_ON_DAYS) pdays=$v ;; WIFI) wf=$v ;; WIFI_SSID) ws=$v ;; WIFI_PSK) wp=$v ;;
      WIFI_SECURITY) wsec=$v ;; DOT1X) d1x=$v ;; EAP_IDENTITY) eid=$v ;; EAP_ANONYMOUS) ean=$v ;; EAP_PASSWORD) epw=$v ;;
      EAP_CA) eca=$v ;; EAP_SERVER_NAME) esn=$v ;;
      SETUP) kind=$v ;; REMEMBER_PASSWORD) rem=$v ;; WAKE_MAC) wmac=$v ;; CONNECTIONS) conns=$v ;; VPN) vpn=$v ;; BROWSER) bro=$v ;;
      DISPLAY_RESOLUTION) dres=$v ;; DISPLAY_SCALE) dsc=$v ;; MULTIMON) mm=$v ;; KEYBOARD) kb=$v ;;
    esac
  done <<< "$1"
}
# The Wi-Fi page (ui.py wifi, wifi.sh as root): the networks around, one chosen, its password, the result on the page.
# The network is tried before anything is saved: a wrong password leaves the Wi-Fi of before.
wifi_page(){
  [ $GREETER = 1 ] || return
  . "$OTR/lib/netif.sh"; [ -n "$(wifi_nics | head -1)" ] || { ui message --icon=warn --text="$(plain "$L_WP_NOWIFI")" --timeout=8 --button="$L_OK:0" --primary=0 --default=0; return; }
  printf '%s\t%s\n' heading "$L_WP_HEADING" status_wifi "$L_WP_ST_WIFI" status_wired "$L_WP_ST_WIRED" status_none "$L_WP_ST_NONE" \
    list "$L_WP_LIST" refresh "$L_WP_REFRESH" scanning "$L_WP_SCANNING" nonefound "$L_WP_NONEFOUND" choose "$L_WP_CHOOSE" \
    chosen "$L_WP_CHOSEN" password "$L_PASSWORD" show "$L_WP_SHOW" connect "$L_WP_CONNECT" close "$L_CLOSE" current "$L_WP_CURRENT" \
    sec_psk "$L_WP_SEC_PSK" sec_eap "$L_WP_SEC_EAP" sec_open "$L_WP_SEC_OPEN" sec_wep "$L_WP_SEC_WEP" \
    step_stop "$L_WP_STEP_STOP" step_test "$L_WP_STEP_TEST" step_save "$L_WP_STEP_SAVE" step_dhcp "$L_WP_STEP_DHCP" \
    ok "$L_WP_OK" noip "$L_WP_NOIP" wrongkey "$L_WP_WRONGKEY" notfound "$L_WP_NOTFOUND" timeout "$L_WP_TIMEOUT" \
    invalid "$L_WP_INVALID" nowifi "$L_WP_NOWIFI" busy "$L_WP_BUSY" saveerror "$L_WP_SAVEERROR" central "$L_WP_CENTRAL" \
    added "$L_WP_ADDED" forget "$L_WP_FORGET" forgotten "$L_WP_FORGOTTEN" away "$L_WP_AWAY" \
    known_main "$L_WP_KNOWN_MAIN" known_extra "$L_WP_KNOWN_EXTRA" known_personal "$L_WP_KNOWN_PERSONAL" \
    pin "$L_PIN_WRONG" pinvalue "${PIN_TYPED-}" \
    | ui wifi --heading="$(plain "$L_WP_HEADING")"
}

# The Bluetooth page (ui.py bt, bt.sh as root): headsets, keyboards, mice
bt_page(){
  printf '%s\t%s\n' heading "$L_BT_HEADING" scanning "$L_BT_SCANNING" nonefound "$L_BT_NONEFOUND" paired "$L_BT_PAIRED" \
    pair "$L_BT_PAIR" remove "$L_BT_REMOVE" refresh "$L_WP_REFRESH" close "$L_CLOSE" ok "$L_BT_OK" fail "$L_BT_FAIL" pinvalue "${PIN_TYPED-}" \
    | ui bt --heading="$(plain "$L_BT_HEADING")"
}
# The computers with Remote Desktop (port 3389) on this network (the /24 of the device's address), for the computer
# field: their names when the network's DNS knows them and leads back to them, else the address. 1-2 s.
rdp_scan(){ local me a n
  me=$(ipv4); [ -n "$me" ] || return 0
  seq 1 254 | sed "s/^/${me%.*}./" | grep -vx "$me" |
    xargs -P 64 -I{} timeout 1 bash -c 'exec 3<>/dev/tcp/{}/3389 && echo {}' 2>/dev/null | sort -t. -k4 -n |
    while read -r a; do
      n=$(getent hosts "$a" 2>/dev/null | awk '{print $2}' | cut -d. -f1)
      [ -n "$n" ] && getent ahostsv4 "$n" 2>/dev/null | awk '{print $1}' | grep -qx "$a" && echo "$n" || echo "$a"
    done | paste -sd'|'
}

settings_dialog(){
  pin_ok || return
  local IF IPC PFX GWC mac sync st rep wli wst out r tmp msg
  . "$OTR/lib/netif.sh"; IF=$(main_nic)
  IPC=$(ip -4 -o addr show dev "$IF" 2>/dev/null | awk '{print $4}' | head -1); PFX=${IPC#*/}; IPC=${IPC%/*}
  GWC=$(ip -4 route show default 2>/dev/null | awk '{print $3}' | head -1)
  mac=$(cat "/sys/class/net/$IF/address" 2>/dev/null)
  [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = yes ] && sync=$L_TIME_SYNC || sync=$L_TIME_NOSYNC
  wli=$(wifi_nics | head -1)
  if [ -z "$wli" ]; then wst=$L_WIFI_NONE
  # iw is in /usr/sbin, outside the path of the kiosk user: the line said "not connected" on a connected Wi-Fi.
  # One %s in the text (the name): the signal is added after it (#201)
  elif /usr/sbin/iw dev "$wli" link 2>/dev/null | grep -q Connected; then
    wst=$(printf "$L_WIFI_CONNECTED" "$(/usr/sbin/iw dev "$wli" link | sed -n 's/^[[:space:]]*SSID: //p')")
    wst="$wst · $(/usr/sbin/iw dev "$wli" link | sed -n 's/^[[:space:]]*signal: //p')"
  else wst=$L_WIFI_DISCONNECTED; fi
  rep=$(tail -1 "$OTR_LOG/report.log" 2>/dev/null | cut -c1-60)
  [ -z "$IPC" ] && [ "$(net_state)" != none ] && IPC=$L_NO_ADDR
  st=$(printf "$L_STATUS_LINE" "${IPC:-$L_NO_NETWORK}" "$mac" "$(date +%H:%M)" "$sync" "$wst" "${rep:-$L_NEVER}")

  local -a NETV=(dhcp static) NETL=("DHCP" "$L_STATIC") USBV=(auto all disks list) USBL=("$L_USB_AUTO" "$L_USB_ALL" "$L_USB_DISKS" "$L_USB_LIST")
  local -a ONV=(on off) ONL=("$L_ON" "$L_OFF") TRV=(auto udp tcp) TRL=("$L_TR_AUTO" "$L_TR_UDP" "$L_TR_TCP")
  local -a STV=(full errors off) STL=("$L_STATS_FULL" "$L_STATS_ERRORS" "$L_STATS_OFF")
  local -a WEBV=(none app browser kiosk) WEBL=("$L_WEB_NONE" "$L_WEB_APP" "$L_WEB_BROWSER" "$L_WEB_KIOSK")
  # every language that has a file, of the image or of the management folder (0.4.0, #258), by the name it gives
  # itself; one that is not the image's says it is not signed. Built from the files: a value the list does not know
  # fell back to the first (en), so a language missing from a fixed list was turned into English at the first Save.
  local -a LNV=() LNL=(); local lc lnm
  while read -r lc; do lnm=$(otr_lang_name "$lc"); lnm=${lnm//\!/}; lnm=${lnm//|/}; lnm=${lnm//=/}
    otr_lang_signed "$lc" || lnm=$(printf "$L_LANG_UNSIGNED" "$lnm"); LNV+=("$lc"); LNL+=("$lnm"); done < <(otr_langs)
  # the keyboard (#269): the layouts by the name they have in their own language; the one in use selected, kept in
  # the list when it is another one (set centrally). Saved only when changed here: a keyboard that follows the
  # language (KEYBOARD empty) or the site keeps doing so after a Save
  local -a KBV=() KBL=(); local kc kn
  while IFS=$'\t' read -r kc kn; do KBV+=("$kc"); KBL+=("$kn"); done < <(otr_kbds)
  local kb kb0; kb=$(otr_keyboard); kb0=$kb
  printf '%s\n' "${KBV[@]}" | grep -qx "$kb" || { KBV+=("$kb"); KBL+=("$kb"); }
  local -a WSECV=(psk peap tls) WSECL=("$L_WSEC_PSK" "$L_WSEC_PEAP" "$L_WSEC_TLS") D1XV=(off peap tls) D1XL=("$L_OFF" "$L_D1X_PEAP" "$L_D1X_TLS")
  local h u br brf dom lbi nm ip mask gw d1 d2 ntp off thr share mu mp um ur su an tz tr wb wu ku kr pon poff pdays wf ws wp ln
  local wsec d1x d1xs eid ean epw eca esn kind kind0 rem wmac conns vpn tss found="" bro br0 chk
  local -a BROV=(chromium firefox brave chrome edge) BROL=(Chromium "Firefox ESR" Brave "Google Chrome" "Microsoft Edge")
  [ "$(otr_arch)" = amd64 ] || { BROV=(chromium firefox brave); BROL=(Chromium "Firefox ESR" Brave); }
  bro=$(cfg BROWSER)
  local -a SETV=(domain workgroup) SETL=("$L_SETUP_DOMAIN" "$L_SETUP_WORKGROUP") VPNV=(off tailscale) VPNL=("$L_OFF" "$L_ON")
  kind=$(setup_kind); [ -z "$kind" ] && kind=workgroup; kind0=$kind; rem=$(cfg REMEMBER_PASSWORD); wmac=$(cfg WAKE_MAC)
  conns=$(cfg CONNECTIONS); vpn=$(cfg VPN); tss=$(cat /run/openthinrdp-tailscale 2>/dev/null)
  # a VPN of the office (WireGuard, OpenVPN) set from the manager stays selectable as it is
  case "$vpn" in off|tailscale) ;; *) VPNV+=("$vpn"); VPNL+=("$vpn") ;; esac
  # in a workgroup the computers with Remote Desktop on this network, offered in the computer field
  [ "$kind" = workgroup ] && [ $GREETER = 1 ] && found=$(rdp_scan)
  wsec=$(cfg WIFI_SECURITY); d1x=$(cfg DOT1X); eid=$(cfg EAP_IDENTITY); ean=$(cfg EAP_ANONYMOUS); eca=$(cfg EAP_CA); esn=$(cfg EAP_SERVER_NAME)
  d1xs=$("$OTR/dot1x.sh" status 2>/dev/null)
  h=$(hostname); u=$(cfg DEFAULT_USER); br=$(cfg BROKER); br0=$br; brf=$(cfg BROKER_FALLBACK); dom=$(cfg DOMAIN); mu=$(cfg MGMT_USER)
  lbi=$(cfg LOAD_BALANCE_INFO); nm=$(cfg NETMODE)
  if [ "$nm" = static ]; then ip=$(cfg IPADDR); mask=$(cfg NETMASK); gw=$(cfg GATEWAY)
  else ip=$IPC; mask=$([ -n "$IPC" ] && pfx2mask "$PFX" || cfg NETMASK); gw=${GWC:-$(cfg GATEWAY)}; fi
  d1=$(cfg DNS1); d2=$(cfg DNS2); ntp=$(cfg NTP); off=$(cfg_num SHUTDOWN_SECS 10); thr=$(cfg_num SESSION_THRESHOLD 10)
  sbar=$(cfg SESSION_BAR); ckey=$(cfg SESSION_CLOSE_KEY)
  share=$(cfg MGMT_SHARE); um=$(cfg USB_MODE); ur=$(cfg USB_REDIRECT); ul=$(cfg USB_LOCAL); su=$(cfg SECURITY_UPDATES); an=$(anon_level); tz=$(cfg TIMEZONE); tr=$(cfg TRANSPORT)
  wb=$(cfg WEB_BUTTON); wu=$(cfg WEB_URL); ku=$(cfg KIOSK_URL); kr=$(cfg_num KIOSK_RELOAD_MIN 10)
  pon=$(cfg POWER_ON_TIME); poff=$(cfg POWER_OFF_TIME); pdays=$(cfg POWER_ON_DAYS); wf=$(cfg WIFI); ws=$(cfg WIFI_SSID); ln=$(cfg LANGUAGE)
  # the screen: native and the modes of the main monitor (once each, 1024 pixels wide and more), the value set centrally
  # even when this monitor lacks it; the scale with what auto means here now
  local dres dsc mm o0 o pm; local -a RESV=(native) RESL=() SCV=(auto 100 125 150 175 200) SCL=() MMV=(auto off) MML=("$L_MM_ALL" "$L_MM_MAIN")
  dres=$(cfg DISPLAY_RESOLUTION); dsc=$(cfg DISPLAY_SCALE); mm=$(cfg MULTIMON)
  o0=$(outputs | head -1)
  # the preferred mode of the monitor (+ in the list of xrandr) is its native resolution
  pm=$(xrandr --current 2>/dev/null | awk -v o="$o0" '$1 == o {f = 1; next} /^[^ ]/ {f = 0} f && /\+/ {print $1; exit}')
  if [ -n "$pm" ]; then RESL=("$(printf "$L_RES_NATIVE" "$pm")"); else RESL=("$L_RES_NATIVE_PLAIN"); fi
  for o in $(out_modes "$o0" | awk -Fx '/^[0-9]+x[0-9]+$/ && $1 >= 1024 && !s[$0]++'); do RESV+=("$o"); RESL+=("$o"); done
  [ "$dres" = native ] || printf '%s\n' "${RESV[@]}" | grep -qx "$dres" || { RESV+=("$dres"); RESL+=("$dres"); }
  SCL=("$(printf "$L_SCALE_AUTO" "$( [ "$(max_width)" -ge 3200 ] 2>/dev/null && echo 200 || echo 100)")" "100%" "125%" "150%" "175%" "200%")
  # two columns: on one column the dialog does not fit a 1440x900 screen and Save disappears. Below 900 px
  # (1366x768, 1280x1024 is fine but 1024x768 is not) even two columns are taller than the screen: the form
  # scrolls inside a window as high as the screen, so the buttons stay visible
  # (sizes at 100%, pxs: at the scale of the screens)
  local sw sh; local -a geo=(--width=$(pxs 1150))
  read -r sw sh < <(xdpyinfo 2>/dev/null | awk '/dimensions:/{split($2, a, "x"); print a[1], a[2]; exit}')
  if [ -n "$sh" ] && { [ "$sh" -lt "$(pxs 900)" ] || [ "$sw" -lt "$(pxs 1170)" ]; }; then
    geo=(--scroll --width=$(( sw < $(pxs 1170) ? sw - 20 : $(pxs 1150) )) --height=$(( sh - 40 )))
  fi
  # fields separated by a character nobody can type (unit separator): passwords may contain anything else
  local FS=$'\x1f'
  while true; do
    r=99
    if [ $GREETER = 1 ]; then
      # a device with a Wi-Fi adapter: the Wi-Fi page from here (13), the settings again after it with what it saved
      local -a wbt=(); [ -n "$wli" ] && wbt=(--button="$L_WIFI_PAGE:13")
      ls /sys/class/bluetooth/hci* >/dev/null 2>&1 && wbt+=(--button="$L_BT_PAGE:14")
      out=$(settings_spec | ui form --heading="$(plain "$L_SETTINGS")" --small="$(plain "$st")" \
              --t-save="$L_SAVE" --t-close="$L_CLOSE" --t-terminal="$L_TERMINAL" "${wbt[@]}"); r=$?
      case $r in
        0) wp=""; mp=""; epw=""; settings_read "$out" ;;
        11) break ;;
        13) wifi_page; first_update; settings_dialog; return ;;
        14) bt_page; settings_dialog; return ;;
        12) xterm -fa Monospace -fs 11 2>/dev/null; break ;;
        *) ev "settings: the settings screen failed (exit $r), the earlier dialog instead" ;;
      esac
    fi
    if [ $r != 0 ]; then
    # the earlier yad dialog, when the screen of ui.py cannot open (the settings must always be reachable).
    # 34 fields, 17 per column: left the connection, the network and the session; right the management folder,
    # USB, web button, power schedule and Wi-Fi
    out=$(yad --form --title="$L_SETTINGS" --columns=2 "${geo[@]}" --center --separator="$FS" \
          --text="<b>$L_SETTINGS</b>\n<small>$L_SETTINGS_HELP</small>" \
          --field="$L_F_HOSTNAME" --field="$L_F_USER" --field="$L_F_BROKER" --field="$L_F_FALLBACK" \
          --field="$L_F_DOMAIN" --field="$L_F_COLLECTION" --field="$L_F_NETWORK:CB" --field="$L_F_IP" \
          --field="$L_F_NETMASK" --field="$L_F_GATEWAY" --field="$L_F_DNS1" --field="$L_F_DNS2" \
          --field="$L_F_NTP" --field="$L_F_SHUTDOWN" --field="$L_F_THRESHOLD" --field="$L_F_TRANSPORT:CB" \
          --field="$L_F_LANGUAGE:CB" \
          --field="$L_F_SHARE" --field="$L_F_MGMTUSER" --field="$L_F_MGMTPW:H" \
          --field="$L_F_USBMODE:CB" --field="$L_F_USBLIST" --field="$L_F_UPDATES:CB" \
          --field="$L_F_WEB:CB" --field="$L_F_WEBURL" --field="$L_F_KIOSKURL" --field="$L_F_RELOAD" \
          --field="$L_F_POWERON" --field="$L_F_POWEROFF" --field="$L_F_DAYS" \
          --field="$L_F_STATUS:RO" --field="$L_F_WIFI:CB" --field="$L_F_SSID" --field="$L_F_WIFIPSK:H" \
          --button="$L_TERMINAL:2" --button="$L_CLOSE:1" --button="$L_SAVE:0" \
          "$h" "$u" "$br" "$brf" "$dom" "$lbi" "$(combo "$nm" NETV NETL)" "$ip" "$mask" "$gw" "$d1" "$d2" \
          "$ntp" "$off" "$thr" "$(combo "$tr" TRV TRL)" "$(combo "$ln" LNV LNL)" \
          "$share" "$mu" "" "$(combo "$um" USBV USBL)" "$ur" "$(combo "$su" ONV ONL)" \
          "$(combo "$wb" WEBV WEBL)" "$wu" "$ku" "$kr" "$pon" "$poff" "$pdays" \
          "$st" "$(combo "$wf" ONV ONL)" "$ws" "" 2>/dev/null)
    r=$?
    [ $r -eq 2 ] && { xterm -fa Monospace -fs 11 2>/dev/null; return; }
    [ $r -ne 0 ] && return
    IFS=$FS read -r h u br brf dom lbi nm ip mask gw d1 d2 ntp off thr tr ln share mu mp um ur su wb wu ku kr pon poff pdays _ wf ws wp <<< "$out"
    # the last field keeps the separator yad writes after it
    wp=${wp%"$FS"}
    nm=$(unlabel "$nm" NETV NETL); um=$(unlabel "$um" USBV USBL); su=$(unlabel "$su" ONV ONL); tr=$(unlabel "$tr" TRV TRL)
    wb=$(unlabel "$wb" WEBV WEBL); ln=$(unlabel "$ln" LNV LNL); wf=$(unlabel "$wf" ONV ONL)
    fi
    tmp=$(mktemp)
    printf '%s\n' "HOSTNAME=$h" "DEFAULT_USER=$u" "BROKER=$br" "BROKER_FALLBACK=$brf" "DOMAIN=$dom" \
      "LOAD_BALANCE_INFO=$lbi" "NETMODE=$nm" "IPADDR=$ip" "NETMASK=$mask" "GATEWAY=$gw" "DNS1=$d1" "DNS2=$d2" \
      "NTP=$ntp" "SHUTDOWN_SECS=$off" "SESSION_THRESHOLD=$thr" "SESSION_BAR=$sbar" "SESSION_CLOSE_KEY=$ckey" "MGMT_SHARE=$share" "MGMT_USER=$mu" "USB_MODE=$um" \
      "USB_REDIRECT=$ur" "USB_LOCAL=$ul" "SECURITY_UPDATES=$su" "ANON_STATS=$an" "TIMEZONE=$tz" "TRANSPORT=$tr" "WEB_BUTTON=$wb" "WEB_URL=$wu" "KIOSK_URL=$ku" \
      "KIOSK_RELOAD_MIN=$kr" "POWER_ON_TIME=$pon" "POWER_OFF_TIME=$poff" "POWER_ON_DAYS=$pdays" "LANGUAGE=$ln" \
      "WIFI=$wf" "WIFI_SSID=$ws" "WIFI_SECURITY=$wsec" "DOT1X=$d1x" "EAP_IDENTITY=$eid" "EAP_ANONYMOUS=$ean" \
      "EAP_CA=$eca" "EAP_SERVER_NAME=$esn" "SETUP=$kind" "REMEMBER_PASSWORD=$rem" "WAKE_MAC=$wmac" \
      "CONNECTIONS=$conns" "VPN=$vpn" "BROWSER=$bro" "DISPLAY_RESOLUTION=$dres" "DISPLAY_SCALE=$dsc" "MULTIMON=$mm" \
      "KEYBOARD=$(kbd_saved "$kb" "$kb0" "$ln")" > "$tmp"
    [ -n "$wp" ] && printf 'WIFI_PSK=%s\n' "$wp" >> "$tmp"
    [ -n "$mp" ] && printf 'MGMT_PASSWORD=%s\n' "$mp" >> "$tmp"
    [ -n "$epw" ] && printf 'EAP_PASSWORD=%s\n' "$epw" >> "$tmp"
    # the PIN typed (pin_ok), checked again by save-config.sh: never stored
    [ -n "${PIN_TYPED-}" ] && printf 'SETTINGS_PIN=%s\n' "$PIN_TYPED" >> "$tmp"
    msg=$(sudo -n "$OTR/save-config.sh" "$tmp" --heal 2>&1); r=$?
    rm -f "$tmp"
    if [ $r -eq 0 ]; then
      ev "settings saved from the dialog: hostname=$h user=$u network=$nm ip=$ip broker=$br"
      otr_lang     # the language may have changed
      # the keyboard at once, for what is typed next (#269): it may have changed, or follow the language
      kbd_set
      if [ $GREETER = 1 ]; then ui message --icon=ok --heading="$(plain "$L_SAVED")" --timeout=2 >/dev/null
      else yad --center --undecorated --skip-taskbar --no-buttons --timeout=2 --width=$(pxs 300) --text="<b>$L_SAVED</b>" 2>/dev/null; fi
      # saved, with something to know: saved values back to their default, the Wi-Fi key no longer readable (#201)
      note=$(printf '%s\n' "$msg" | sed -n 's/^NOTE: //p')
      if [ -n "$note" ]; then
        if [ $GREETER = 1 ]; then ui message --icon=warn --heading="$(plain "$L_SAVED")" --text="$(plain "$note")" --button="$L_OK:0" --primary=0 --default=0 >/dev/null
        else yad --center --width=$(pxs 480) --title="$L_SAVED" --text="$note" --button="$L_OK:0" 2>/dev/null; fi
      fi
      # another kind of setup: the settings again at once, with the fields of that kind
      [ "$kind" != "$kind0" ] && [ $GREETER = 1 ] && { ev "kind of setup: $kind0 -> $kind"; settings_dialog; return; }
      # the password remembered no more: forgotten now
      [ "$rem" = off ] && sudo -n "$OTR/remember.sh" forget >/dev/null 2>&1
      # one PC (0.3.7, #222): a new address is checked at once, so a wrong one or Remote Desktop off is said now and not
      # at the first sign-in. Check again (10) after fixing the PC; back to the settings (11) to change it
      if [ $GREETER = 1 ] && [ "$kind" = workgroup ] && [ -n "$br" ] && [ "$br" != "$br0" ]; then
        while true; do
          DIAG=$(diag_screen "$br"); ev "connection check after saving: $DIAG"
          if [ "$DIAG" = rdp-answers ]; then
            ui message --icon=ok --heading="$(plain "$L_HX_OK_T")" --text="$(plain "$(printf "$L_HX_OK" "$br")")" \
               --timeout=5 --button="$L_OK:0" --primary=0 --default=0 >/dev/null; chk=0; break
          fi
          help_screen "$DIAG" "$br" setup >/dev/null; chk=$?
          [ $chk -eq 10 ] || break
        done
        DIAG=""
        [ $chk -eq 11 ] && continue
      fi
      break
    fi
    ev "settings rejected: $(echo "$msg" | tr '\n' ' ')"
    if [ $GREETER = 1 ]; then ui message --icon=error --heading="$(plain "$L_INVALID")" --text="$(plain "$msg")" --button="$L_FIX:0" --primary=0 >/dev/null
    else yad --error --center --width=$(pxs 420) --title="$L_INVALID" --text="$msg" --button="$L_FIX:0" 2>/dev/null; fi
  done
  look; DEF=$(cfg DEFAULT_USER)
}

# --- diagnostics (no PIN: nothing can be changed here) ------------------------------------------
# What the IT desk asks first on the phone: address, gateway, DNS, can the broker or PC be reached, time, the
# management folder, the last events. Read only, a few seconds at most (3 s per remote desktop host).
diag_port(){ timeout 3 bash -c "</dev/tcp/$1/$2" 2>/dev/null && echo "$L_DIAG_OK" || echo "$L_DIAG_FAIL"; }
diag_dialog(){
  local r=99
  if [ $GREETER = 1 ]; then
    diag_text | ui text --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_TEXT")" --t-close="$L_CLOSE" --button="$L_TEST:20" --button="$L_DIAG_SEND:22"; r=${PIPESTATUS[1]}
    [ "$r" = 20 ] && { selftest_dialog; return; }
    [ "$r" = 22 ] && { diag_send; return; }
  fi
  # the earlier yad window when the screen of ui.py cannot open
  [ "$r" = 0 ] || diag_text | yad --text-info --wrap $IMG --title="$L_DIAG" --width=$(pxs 780) --height=$(pxs 540) --center --fontname="Monospace 10" \
          --text="$L_DIAG_TEXT" --button="$L_CLOSE:0" 2>/dev/null
}
# The whole diagnostics (diag-bundle.sh) for the administrator: in diag\ of the management folder at once (its event
# starts report.sh), or kept on the device when it has none
diag_send(){
  { echo 30; echo "# $L_DIAG_COLLECT"; sudo -n "$OTR/diag-bundle.sh" device >/dev/null 2>&1; echo 100; } \
    | ui message --progress --icon=busy --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_COLLECT")"
  if [ -n "$(cfg MGMT_SHARE)" ] || [ -s "$OTR_LIB/share-from-domain" ]; then
    ui message --icon=info --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_SENT")" --button="$L_CLOSE:0" --primary=0 >/dev/null
  else ui message --icon=info --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_LOCAL")" --button="$L_CLOSE:0" --primary=0 >/dev/null; fi
}
# Hardware test (selftest.sh, as root): the report, and on request a hardware report on GitHub, filled in and
# opened in the browser; the person sends it with their own GitHub account, nothing leaves the device by itself.
selftest_dialog(){
  local f=/run/openthinrdp-selftest.md rc
  { echo 20; echo "# $L_TEST_RUN"; sudo -n "$OTR/selftest.sh" --save >/dev/null 2>&1; echo 100; } \
    | ui message --progress --icon=busy --heading="$(plain "$L_TEST")" --text="$(plain "$L_TEST_RUN")"
  [ -s $f ] || return 0
  ui text --heading="$(plain "$L_TEST")" --text="$(plain "$L_TEST_TEXT")" --t-close="$L_CLOSE" --button="$L_TEST_SEND:21" < $f; rc=$?
  [ "$rc" = 21 ] || return 0
  local t b
  t=$(printf 'Hardware report: %s %s' "$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null)" "$(cat /sys/class/dmi/id/product_name 2>/dev/null)" \
      | python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.stdin.read().strip()))')
  b=$(head -c 6000 $f | python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.stdin.read()))')
  # something to fix (a problem, firmware missing): an issue; all well: a new post in Show and tell of the
  # Discussions, so the issues keep the faults
  if grep -qE '^- `FAIL`|^- `WARN` \*\*Missing firmware\*\*' $f; then
    ev "hardware report opened on GitHub to be sent (issue)"
    "$OTR/browser.sh" kiosk "https://github.com/OpenThinRdp/openthinrdp/issues/new?labels=hardware-report&title=$t&body=$b"
  else
    ev "hardware report opened on GitHub to be sent (discussion)"
    "$OTR/browser.sh" kiosk "https://github.com/OpenThinRdp/openthinrdp/discussions/new?category=show-and-tell&title=$t&body=$b"
  fi
}
diag_text(){
  . "$OTR/lib/netif.sh"; frdp_caps
  local IF GW h a s hn hp
  IF=$(main_nic); GW=$(ip -4 route show default 2>/dev/null | awk '{print $3}' | head -1)
  {
    echo "OpenThinRDP $(cat "$OTR/VERSION" 2>/dev/null)   $(hostname)   $(date '+%Y-%m-%d %H:%M')"
    echo
    echo "Network card    ${IF:-none}  $(cat "/sys/class/net/$IF/operstate" 2>/dev/null)  MAC $(cat "/sys/class/net/$IF/address" 2>/dev/null)"
    echo "IP address      $(ip -4 -o addr show dev "$IF" 2>/dev/null | awk '{print $4}' | head -1)"
    # 802.1X on the cable, as the supplicant of each adapter sees it now (dot1x.sh status needs no root)
    [ "$(cfg DOT1X)" != off ] && echo "802.1X          $("$OTR/dot1x.sh" status 2>/dev/null)"
    if [ -n "$GW" ] && command -v ping >/dev/null; then
      echo "Gateway         $GW  ($(ping -c1 -W1 "$GW" >/dev/null 2>&1 && echo "$L_DIAG_OK" || echo "$L_DIAG_FAIL"))"
    else echo "Gateway         ${GW:-none}"; fi
    echo "DNS servers     $(awk '/^nameserver/{printf "%s ", $2}' /etc/resolv.conf)"
    echo "Time            $(date '+%H:%M:%S'), synchronized: $(timedatectl show -p NTPSynchronized --value 2>/dev/null)"
    echo
    [ -z "$(cfg BROKER)" ] && echo "Remote desktop  no broker or PC set"
    # through an RD Gateway the brokers are not reached straight: the gateway on its HTTPS port is what counts
    s=$(cfg RDP_GATEWAY)
    if [ -n "$s" ]; then
      gp=${s##*:}; gh=${s%:*}; [ "$gh" = "$s" ] && gp=443
      a=$(getent ahostsv4 "$gh" 2>/dev/null | awk 'NR==1{print $1}')
      if [ -z "$a" ]; then echo "RD Gateway      $gh: name $L_DIAG_NOTFOUND (DNS)"
      else echo "RD Gateway      $gh ($a): port $gp $(diag_port "$a" "$gp")   use: $(cfg RDP_GATEWAY_USE)"; fi
    fi
    # each on its own port (name:port, 3389 by default); without a domain the other computers of the sign-in screen too
    s="$(cfg BROKER) $(cfg BROKER_FALLBACK)"; [ "$(setup_kind)" = workgroup ] && s="$(cfg BROKER) $(cfg CONNECTIONS)"
    for h in $s; do
      read -r hn hp <<< "$(host_port "$h")"
      a=$(getent ahostsv4 "$hn" 2>/dev/null | awk 'NR==1{print $1}')
      if [ -z "$a" ]; then echo "Remote desktop  $hn: name $L_DIAG_NOTFOUND (DNS)"
      else echo "Remote desktop  $hn ($a): port $hp $(diag_port "$a" "$hp")"; fi
    done
    echo "Transport       $(cfg TRANSPORT), FreeRDP ${FRV:-?}$([ "$HASUDP" = 1 ] && echo ' with UDP')"
    # the state of the tunnel as the last report saw it (vpn.sh runs as root)
    [ "$(cfg VPN)" != off ] && echo "VPN             $(sed -n 's/^VPN=//p' /run/openthinrdp-status.txt 2>/dev/null | head -1)"
    s=$(cfg MGMT_SHARE); [ -z "$s" ] && s=$(cat "$OTR_LIB/share-from-domain" 2>/dev/null) && [ -n "$s" ] && s="$s (from the domain)"
    echo "Management      ${s:-none}${s:+   last report: $(tail -1 "$OTR_LOG/report.log" 2>/dev/null | cut -c1-90)}"
    echo
    echo "Last events:"
    tail -n 10 "$OTR_EVENTS" 2>/dev/null
  }
}

# --- session ------------------------------------------------------------------------------------
# xfreerdp3 exit codes (measured with FreeRDP 3.31-3.33): 12 = Disconnect or Sign out from the Start menu,
# 1 = VM shut down or restarted, disconnected by an administrator, or (Windows 11) session taken over from another
# device: vm_alive tells them apart, 147 = network lost, 5 = session taken
# over from another device (inside a session the exit code is the ERRINFO code).
# Only DELIBERATE endings lead to the shutdown page; everything else reconnects on its own.
reason(){ case "$1" in
  0) echo "closed" ;; 1) echo "VM shut down or disconnected by an administrator" ;; 2) echo "disconnected by an administrator" ;;
  3) echo "idle timeout" ;; 5) echo "session opened from another device" ;;
  11|12) echo "user disconnect or sign out" ;; 137) echo "killed (watchdog or kill -9)" ;; 147) echo "network lost" ;; *) echo "error $1" ;; esac; }
deliberate(){ case "$1" in 0|1|2|3|11|12) return 0 ;; *) return 1 ;; esac; }
# Why FreeRDP ended this session, for the event of a drop (" - text", or nothing): its last connection error
# (ERRCONNECT_/ERRINFO_), else its last error that is not the noise of the channels closing behind it. Plain "last
# ERROR" named a smart card channel failing after the UDP tunnel broke down (measured 13/10/2026).
last_error(){ local l
  l=$(grep -a '\[ERROR\]' $OTR_KRUN/kiosk.log 2>/dev/null | grep -a -E 'ERRCONNECT_|ERRINFO_' | tail -1)
  [ -n "$l" ] || l=$(grep -a '\[ERROR\]' $OTR_KRUN/kiosk.log 2>/dev/null | grep -a -v -E 'CHANNEL_RC_BAD|VirtualChannelWriteEx|LIBUSB_ERROR|QueryContextAttributes' | tail -1)
  l=$(echo "$l" | sed 's/.*\] - //' | tr -d '\r' | cut -c1-160); [ -n "$l" ] && echo " - $l"; }
# The event of a failed attempt (uses the locals of session). Up to the closing parenthesis the manager reads it
# (user, broker, code, where): keep it as it is. After it, for vm, in words that the broker did answer, and the
# error last_error picks. Before, the text was the first error line, the Kerberos notice FreeRDP logs at every
# sign-in, and "attempt 1 on one broker failed, attempt 2 on the other one opened" read as a broker fault while
# the VM was still starting (09/12/2026).
attempt_failed(){ local a="" srv="" e; { read -r a srv < $OTR_KRUN/kiosk.srv; } 2>/dev/null
  [ "$srv" = "$B" ] && srv=""
  e=$(last_error); e=${e# - }; e=${e#\[*\]: }
  if [ "$LAST_ERR" = vm ]; then e="the broker${srv:+ $srv} answered, the virtual machine was not ready${e:+ - $e}"; fi
  echo "attempt $att for $U on $B failed after ${d}s (code $ec, $LAST_ERR): ${e:-no error logged}"; }
# The VM of the session (the watchdog writes its address:port while connected: a PC behind port forwarding answers
# on another port than 3389) still accepts RDP, twice 5 s apart: it is not shutting down or restarting.
# Through an RD Gateway the connection is to the gateway, and the VM cannot be reached to ask: code 1 then counts
# as an ending, as with a VM that does not answer.
vm_alive(){ local a p; [ -n "$(cfg RDP_GATEWAY)" ] && return 1
  a=$(cat $OTR_KRUN/kiosk.vm 2>/dev/null); [ -n "$a" ] || return 1
  read -r a p <<< "$(host_port "$a")"
  sleep 3; timeout 3 bash -c "exec 3<>/dev/tcp/$a/$p" 2>/dev/null || return 1
  sleep 5; timeout 3 bash -c "exec 3<>/dev/tcp/$a/$p" 2>/dev/null; }
# The desktop of the user really on the screen, not only the window: Windows opens its text input channel
# (TextInput_ServerToClientDVC) when the user's shell starts, 1-2 s after the desktop shows; at once when the
# session was already open. The window itself opens with the welcome screen, or the screen of an update that
# Windows finishes before the desktop. Measured 09/12/2026 on Windows 11: after a start, a sign-in, a sign-in
# cut by a restart (never opened) and a return into an open session.
# shell_check: the channel was opened in this session ($OTR_KRUN/kiosk.shell).
# shell_learn, when the session ends: its VM (address:port of kiosk.vm, written by the watchdog) goes to the
# list of the VMs that open it (SHELLSEEN, kept across restarts: the first session of the day matters most).
# shell_known: the VM of this session is on that list. Only there does a missing channel mean that the desktop
# was not ready; a server that never opens it keeps the earlier rules. Not through an RD Gateway: the address
# is the gateway's, the same for every VM behind it.
SHELLSEEN=$HOME/.openthinrdp-shell-seen
shell_vm(){ [ -z "$(cfg RDP_GATEWAY)" ] || return 1; local a; a=$(cat $OTR_KRUN/kiosk.vm 2>/dev/null); [ -n "$a" ] && echo "$a"; }
shell_check(){
  [ -f $OTR_KRUN/kiosk.shell ] && return 0
  grep -a -q 'TextInput_ServerToClientDVC' $OTR_KRUN/kiosk.log 2>/dev/null || return 1
  : > $OTR_KRUN/kiosk.shell; }
shell_learn(){ local v; shell_check && v=$(shell_vm) || return 0
  grep -qxF "$v" "$SHELLSEEN" 2>/dev/null || echo "$v" >> "$SHELLSEEN"; }
shell_known(){ local v; v=$(shell_vm) && grep -qxF "$v" "$SHELLSEEN" 2>/dev/null; }
# Is the user already connected from ANOTHER thin client? Based on the thin clients' own reports
# (report.sh writes $OTR_LIB/sessions-elsewhere: user|hostname|IP, only reports sent in the last 10 minutes),
# NOT on the Windows sessions: a disconnected session stays on the VM and would warn at every return.
# A list older than 15 minutes (management folder unreachable) is ignored. Prints "hostname (IP)" or nothing.
session_elsewhere(){ local f=$OTR_LIB/sessions-elsewhere u
  [ -f "$f" ] && [ $(( $(date +%s) - $(stat -c %Y "$f") )) -le 900 ] || return 0
  u=$(echo "$1" | tr 'A-Z' 'a-z' | sed 's/^.*\\//; s/@.*//')
  awk -F'|' -v u="$u" '$1==u{print $2 ($3 != "" ? " (" $3 ")" : ""); exit}' "$f"; }
# Why an attempt failed, to tell the user. Broker down or port closed = 141, broker name not resolved = 140,
# and in both cases the log has NO authentication line; if it has one, the broker answered and the VM is missing.
#   net = no address or gateway   dns = broker name not found   broker = no broker answers   vm = broker ok, no desktop
# IPv4 address only: "hostname -I" may list an IPv6 one first, which is not what users or support look for
ipv4(){ ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1; }
# a default route on an adapter whose link is down (dhcpcd keeps it with "persistent", marked linkdown) is no network
net_ok(){ ip -4 route show default 2>/dev/null | grep -v linkdown | grep -q . && [ -n "$(ipv4)" ]; }
. "$OTR/lib/netif.sh"     # net_state: cable, wifi or none below a missing address
err_class(){
  case "$1" in 139|140) echo dns; return ;; esac
  if grep -qiE 'credssp|nla|license|ntlm|messageChannel|activation|redirect' $OTR_KRUN/kiosk.log 2>/dev/null; then echo vm; return; fi
  case "$1" in 131|133|141|142|143|147|150) echo broker ;; *) echo other ;; esac; }
# Why a computer cannot be reached (0.3.7, #222), in a few seconds, from what this device sees itself. One word:
#   name         its name is not found (at home the names of Windows PCs often are not, their IP address is)
#   off          nothing answers at that address on this network: switched off, asleep, or a wrong address
#   rdp-off      something answers at that address, not on its Remote Desktop port: Remote Desktop off, Windows Home,
#                a firewall
#   far          on another network (through a router) and its port does not answer: off, or not reachable from here
#   rdp-answers  its Remote Desktop port answers: the cause is further on (security, the account, the VM)
# On this network the answer to ARP tells whether a device is there: Windows answers it whatever its firewall does,
# not ping. A connection refused at once (RST) comes from a device that is there too.
connect_diag(){ local h p a e i st
  read -r h p <<< "$(host_port "$1")"
  if [[ $h =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then a=$h
  else a=$(timeout 5 getent ahostsv4 "$h" 2>/dev/null | awk '{print $1; exit}'); [ -n "$a" ] || { echo name; return; }; fi
  e=$(timeout 3 bash -c "exec 3<>/dev/tcp/$a/$p" 2>&1) && { echo rdp-answers; return; }
  case "$e" in *[Rr]efused*) echo rdp-off; return ;; esac
  if ip route get "$a" 2>/dev/null | grep -q ' via '; then
    command -v ping >/dev/null && ping -c1 -W2 "$a" >/dev/null 2>&1 && { echo rdp-off; return; }
    echo far; return
  fi
  # the connection above asked ARP for the address: its answer, within ~8 s (an entry left from earlier is probed
  # again first). REACHABLE = it answered now; FAILED or no entry = nobody answered
  for i in $(seq 1 16); do
    st=$(ip neigh show "$a" 2>/dev/null | awk 'NF {print $NF; exit}')
    case "$st" in
      REACHABLE|PERMANENT) echo rdp-off; return ;;
      FAILED|"") [ "$i" -ge 3 ] && { echo off; return; } ;;
    esac
    timeout 1 bash -c "exec 3<>/dev/tcp/$a/$p" 2>/dev/null
    sleep 0.5
  done
  echo off; }
# the check on a screen that says what is being checked (connect_diag takes up to ~15 s): prints its word
diag_screen(){ local f=$OTR_KRUN/kiosk.diag
  rm -f $f
  if [ $GREETER = 1 ]; then
    { trap '' PIPE; echo 15; connect_diag "$1" > $f; echo 100; } 2>/dev/null | ui message --progress --icon=busy \
       --heading="$(plain "$L_HX_CHECK_T")" --text="$(plain "$(printf "$L_HX_CHECKING" "$1")")" >/dev/null
  else connect_diag "$1" > $f; fi
  head -1 $f 2>/dev/null | grep -E '^[a-z-]+$' || echo rdp-answers; }
# The help to connect (0.3.7, #222), with one PC (no domain; the live USB stick too): what the check found, the steps
# for that case, and a QR code to the same help on the site, to read on a phone. help_screen WORD HOST MODE
#   connect   after a failed connection: 10 = try again, 11 = change the address, anything else = back
#   setup     right after the address was saved: 10 = check again, 11 = back to the settings, anything else = go on
#   password  the sign-in refused: OK only
help_screen(){ local d=$1 h=$2 m=$3 p t s; local -a b
  read -r _ p <<< "$(host_port "$h")"
  case "$d" in
    name)     t=$(printf "$L_HX_NAME_T" "$h"); s=$L_HX_NAME ;;
    off)      t=$(printf "$L_HX_OFF_T" "$h"); s=$L_HX_OFF ;;
    rdp-off)  t=$(printf "$L_HX_RDPOFF_T" "$h"); s=$(printf "$L_HX_RDPOFF" "$p") ;;
    far)      t=$(printf "$L_HX_FAR_T" "$h"); s=$(printf "$L_HX_FAR" "$p") ;;
    password) t=$L_C_INVALID; s=$L_HX_PASSWORD ;;
    *)        d=rdp-answers; t=$(printf "$L_HX_OTHER_T" "$h"); s=$(printf "$L_HX_OTHER" "${LAST_EC:-?}") ;;
  esac
  # the easiest way first: the program for the PC (Prepare the PC) checks and fixes it, and says what to type here
  s="$L_HX_TOOL\n\n$s"
  case "$m" in
    setup)    b=(--button="$L_HX_CONTINUE:0" --button="$L_HX_RECHECK:10" --button="$L_HX_CHANGE:11" --primary=11 --default=11) ;;
    password) b=(--button="$L_OK:0" --primary=0 --default=0) ;;
    *)        b=(--button="$L_BACK_LOGIN:0" --button="$L_HX_CHANGE:11" --button="$L_HX_RETRY:10" --primary=10 --default=10) ;;
  esac
  # a connection that works after this help is counted as such (the event at the next desktop)
  [ "$m" = setup ] || echo "$d" > $OTR_KRUN/kiosk.helped
  ev "connection help shown ($m): $d"
  ui message --icon=error --heading="$(plain "$t")" --text="$(plain "$s")" --image="$OTR/help/qr-$d.png" \
     --note="$(plain "$L_HX_QR")" --small="$(hostname)  ·  IP $(ipv4)" "${b[@]}"; }
err_title(){ case "$1" in net|noaddr) echo "$L_E_NET" ;; dns) echo "$L_E_DNS" ;; broker) echo "$L_E_BROKER" ;; vm) echo "$L_E_VM" ;; udp) echo "$L_E_UDP" ;; *) echo "$L_E_OTHER" ;; esac; }
# final message after the last attempt: what happened and what to do. Stays 60 s (or until OK).
show_err(){ local cl=$1 u=$2 before=$3 t sup h p
  # with one PC nobody else is there to call: the help on the site instead (0.3.7)
  sup=$(cfg SUPPORT_TEXT); [ -z "$sup" ] && { [ "$(setup_kind)" = domain ] && sup=$L_CALL_SUPPORT || sup=$L_HX_SITE; }
  h=${CONN:-$(cfg BROKER)}; read -r _ p <<< "$(host_port "$h")"
  # what the check found (connect_diag), said precisely; with a domain: for its IT support
  case "$DIAG" in
    name)    cl=dns ;;
    off)     t=$(printf "$L_DX_OFF" "$h")"\n$sup" ;;
    rdp-off) t=$(printf "$L_DX_RDPOFF" "$h" "$p")"\n$sup" ;;
    far)     t=$(printf "$L_DX_FAR" "$h" "$p")"\n$sup" ;;
  esac
  [ -z "$t" ] && case "$cl" in
    net)    t="$L_T_NET" ;;
    noaddr) t="$L_T_NOADDR\n$sup" ;;
    # the computer of this connection: the one chosen on the sign-in screen (CONN), else the broker or remote computer
    # (the message named BROKER also when another computer of the list was the one not found, 0.3.6)
    dns)    t=$(printf "$L_T_DNS" "${CONN:-$(cfg BROKER)}")"\n$sup" ;;
    broker) t=$(printf "$L_T_BROKER" "${CONN:-$(cfg BROKER) $(cfg BROKER_FALLBACK)}")"\n$sup" ;;
    vm)     t=$(printf "$L_T_VM" "$u")"\n$sup" ;;
    udp)    t="$L_T_UDP\n$sup" ;;
    *)      t=$(printf "$L_T_OTHER" "$LAST_EC")"\n$sup" ;;
  esac
  ui message --icon=error --heading="$(plain "${before:+$before - }$(err_title "$cl")")" --text="$(plain "$t")" \
     --small="$(hostname)  ·  IP $(ipv4)  ·  $(date '+%d/%m %H:%M')" --timeout=60 --button="$L_OK:0" --primary=0 --default=0; }
duration(){ [ "$1" -lt 120 ] && echo "$1 s" || echo "$(( $1 / 60 )) min"; }
# tenths of a second (or of a millisecond) written as 12.3
tenths(){ echo "$(( $1 / 10 )).$(( $1 % 10 ))"; }
# The quality of a session, sampled by the watchdog every ~5 s into $OTR_KRUN/kiosk.quality ("<samples> <latency sum>
# <latency max> <bytes in at the start> <bytes in now> <peak kbit/s> <seconds>", latency in tenths of a ms): one
# event at its end, read by the manager (Experience)
quality_event(){ local q; read -r -a q < $OTR_KRUN/kiosk.quality 2>/dev/null || return 0; rm -f $OTR_KRUN/kiosk.quality
  [ "${q[0]:-0}" -ge 6 ] || return 0
  ev "session quality of $1: latency $(tenths $(( q[1] / q[0] ))) ms (max $(tenths "${q[2]}") ms), $(( (q[4] - q[3]) * 8 / 1000 / (q[6] > 0 ? q[6] : 1) )) kbit/s average (peak ${q[5]} kbit/s), $(duration "${q[6]}"), over $([ "${q[7]:-0}" = 1 ] && echo UDP || echo TCP)"; }
# bytes received by the network adapters (not lo)
rx_bytes(){ awk 'NR > 2 { sub(/^ +/, ""); split($0, a, /[: ]+/); if (a[1] != "lo") s += a[2] } END { print s + 0 }' /proc/net/dev; }
# Broker for attempt n: the first 2 on BROKER, then in turn on BROKER_FALLBACK, so one broken broker
# does not lock anybody out while DNS round robin keeps sending half of the devices to it
pick_broker(){ local n=$1 ha=$2; set -- $(cfg BROKER_FALLBACK)
  if [ $n -le 2 ] || [ $# -eq 0 ]; then echo "$ha"; else local k=$(( (n - 3) % $# + 1 )); echo "${!k}"; fi; }

# The broker answers but the virtual machine refuses the desktop: it is restarting or installing an update. One
# wait of 20 s on a screen with Cancel, then the caller tries again; the attempts do not count meanwhile. Uses the
# locals of session (U, vmwait, vmlog). Returns 1 when the user cancels or after 20 minutes of waiting in total.
vm_wait(){ local now m rc
  now=$(date +%s)
  if [ $vmwait -eq 0 ]; then vmwait=$now; vmlog=$now; txt=$L_P_VMWAIT_T
    ev "desktop of $U not ready: the broker answers, the virtual machine does not (restarting or updating): waiting up to 20 min"; fi
  m=$(( (now - vmwait) / 60 ))
  [ $(( now - vmwait )) -ge 1200 ] && { ev "desktop of $U still not ready after $m min: giving up"; return 1; }
  [ $(( now - vmlog )) -ge 300 ] && { vmlog=$now; ev "desktop of $U: still waiting for the virtual machine ($m min)"; }
  ui message --icon=busy --heading="$(plain "$L_P_VMWAIT_T")" --text="$(plain "$(printf "$L_P_VMWAIT" "$m")")" \
     --timeout=20 --button="$L_CANCEL:1" --primary=1 --default=1
  rc=$?
  [ $rc = 1 ] && { ev "waiting for the desktop of $U cancelled by the user after $m min"; return 1; }
  return 0; }

# The desktop opened: the password is remembered (REMEMBER_PASSWORD=on, the default user only: remember.sh decides),
# and in a workgroup the MAC address of the PC is learnt for Wake-on-LAN, when it is on this network (no gateway)
remember_ok(){ ( printf '%s' "$2" | sudo -n "$OTR/remember.sh" store "$1"
  [ "$(setup_kind)" = workgroup ] && [ -n "$3" ] || exit 0; [ -z "$CONN" ] && [ -n "$(cfg WAKE_MAC)" ] && exit 0
  ip route get "$3" 2>/dev/null | grep -q ' via ' && exit 0
  m=$(ip neigh show "$3" 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="lladdr") print $(i+1)}' | head -1)
  [ -n "$m" ] && sudo -n "$OTR/remember.sh" mac "${CONN:-$(cfg BROKER)}" "$m" ) >/dev/null 2>&1 & }
# MAC address to wake HOST: WAKE_MAC for the main computer, else the one learnt for it
wake_mac(){ local m=""; [ "$1" = "$(cfg BROKER)" ] && m=$(cfg WAKE_MAC); [ -n "$m" ] || m=$(cat "$OTR_LIB/wake/$1" 2>/dev/null); echo "$m"; }
# the computers of the sign-in screen, in a workgroup: the main one and the others (CONNECTIONS), "a|b|c"
conn_hosts(){ [ "$(setup_kind)" = workgroup ] && [ -n "$(cfg CONNECTIONS)" ] || return 0; echo "$(cfg BROKER) $(cfg CONNECTIONS)" | tr -s ' ' '\n' | awk 'NF && !s[$0]++' | paste -sd'|'; }
# Wake-on-LAN, in a workgroup: the PC does not answer on its RDP port -> magic packet, then a wait (WAKE_WAIT, with
# Cancel) until it answers. 1 = cancelled by the user. No MAC, or a domain: nothing to do.
wake_pc(){ local h port=3389 mac w t0 rc
  [ "$(setup_kind)" = workgroup ] || return 0
  h=${CONN:-$(cfg BROKER)}; mac=$(wake_mac "$h"); [ -n "$mac" ] || return 0
  [[ $h == *:* ]] && { port=${h##*:}; h=${h%:*}; }
  timeout 2 bash -c "exec 3<>/dev/tcp/$h/$port" 2>/dev/null && return 0
  w=$(cfg_num WAKE_WAIT 120); t0=$(date +%s)
  ev "$h does not answer on port $port: Wake-on-LAN to $mac, waiting up to $w s"
  while [ $(( $(date +%s) - t0 )) -lt "$w" ]; do
    python3 - "$mac" <<'WOL' 2>/dev/null
import socket, sys
m = bytes.fromhex(sys.argv[1].replace(':', ''))
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for p in (9, 7): s.sendto(b'\xff' * 6 + m * 16, ('255.255.255.255', p))
WOL
    ui message --icon=busy --heading="$(plain "$L_P_WAKE_T")" --text="$(plain "$(printf "$L_P_WAKE" "$h")")" \
       --timeout=10 --button="$L_CANCEL:1" --primary=1 --default=1
    rc=$?
    [ $rc = 1 ] && { ev "Wake-on-LAN wait cancelled by the user"; return 1; }
    timeout 2 bash -c "exec 3<>/dev/tcp/$h/$port" 2>/dev/null && { ev "$h woke up after $(( $(date +%s) - t0 )) s"; sleep 5; return 0; }
  done
  ev "$h still not answering after $w s: connecting anyway"; return 0; }

# session USER PASSWORD [reconnect]. Returns 0 = ended deliberately, 1 = credentials refused,
# 2 = desktop not available after the attempts, 3 = session DROPPED (the caller reconnects without asking),
# 4 = session taken over from another device (warn, never reconnect: the two devices would fight)
session(){
  local U="$1" P="$2" att=0 max=8 txt="$L_P_CONNECTING" B BRHA st d ec xp udponly=0 noudp=0 vmfails=0 vmwait=0 vmlog=0 ctmo=150 ns nw netw0=0 netok=0 msg noshell=0
  BRHA=${CONN:-$(cfg BROKER)}; frdp_caps
  rm -f $OTR_KRUN/kiosk.cancel $OTR_KRUN/kiosk.stopped $OTR_KRUN/kiosk.timeout $OTR_KRUN/kiosk.disconnect $OTR_KRUN/kiosk.userclose $OTR_KRUN/kiosk.brpin
  [ "$3" = reconnect ] && { max=40; txt="$L_P_RECONNECTING"; }
  LAST_ERR=""; LAST_EC=""; DIAG=""
  if [ "$(cfg TRANSPORT)" = udp ]; then
    if [ -n "$(cfg RDP_GATEWAY)" ]; then ev "TRANSPORT=udp with an RD Gateway: TCP used (FreeRDP carries no UDP through a gateway)"
    elif [ $HASUDP = 1 ]; then udponly=1; else ev "TRANSPORT=udp but this FreeRDP has no UDP transport: TCP used"; fi
  fi
  while [ $att -lt $max ]; do
    att=$((att+1))
    rm -f $OTR_KRUN/kiosk.noudp
    # without a network calling the broker is pointless. Cable in or Wi-Fi on (#197): the address is on its way (DHCP,
    # a switch port that waits ~30 s after the link before it passes traffic): wait for it up to 2 minutes on a screen
    # with Cancel, the attempts do not count. No cable and no Wi-Fi: say so and retry in 5 s.
    if ! net_ok; then
      ns=$(net_state); LAST_EC=""
      if [ "$ns" != none ]; then
        [ $netw0 -eq 0 ] && { netw0=$(date +%s); ev "attempt $att for $U: $([ "$ns" = wifi ] && echo "Wi-Fi on, not connected yet" || echo "cable connected, no address yet"): waiting for the network up to 2 min"; }
        nw=$(( $(date +%s) - netw0 ))
        if [ $nw -lt 120 ]; then
          # one screen that counts the seconds and closes by itself when the address comes (or after 2 minutes)
          msg=$([ "$ns" = wifi ] && echo "$L_P_WIFIWAIT" || echo "$L_P_ADDRWAIT")
          { trap '' PIPE
            while n=$(( $(date +%s) - netw0 )); [ $n -lt 120 ] && ! net_ok; do
              { echo "$(( n * 100 / 120 ))"; echo "# $(printf "$msg" "$n")"; } 2>/dev/null || break; sleep 1
            done; echo 100; } 2>/dev/null | ui message --progress --icon=busy --heading="$(plain "$L_P_NETWAIT_T")" \
               --text="$(plain "$(printf "$msg" "$nw")")" --button="$L_CANCEL:1"
          [ "${PIPESTATUS[1]}" = 1 ] && { ev "waiting for the network cancelled by the user after $(( $(date +%s) - netw0 )) s"; LAST_ERR=noaddr; break; }
          att=$((att-1)); continue
        fi
        LAST_ERR=noaddr
      else LAST_ERR=net; fi
      ev "attempt $att for $U: no network ($([ "$LAST_ERR" = net ] && echo "no cable and no Wi-Fi" || echo "no address after 2 min"))"
      ui message --icon=warn --heading="$(plain "$L_E_NET")" --text="$(plain "$(printf "$([ "$LAST_ERR" = net ] && echo "$L_P_NONET" || echo "$L_P_NOADDR")" "$att" "$max")")" --timeout=5
      continue
    fi
    [ $netw0 -gt 0 ] && [ $netok = 0 ] && { netok=1; ev "network ready after $(( $(date +%s) - netw0 )) s of waiting"; }
    # the log of the previous attempt or session stays as kiosk.log.prev: after a drop the next attempt starts at once
    [ -s $OTR_KRUN/kiosk.log ] && mv -f $OTR_KRUN/kiosk.log $OTR_KRUN/kiosk.log.prev; : > $OTR_KRUN/kiosk.log; rm -f $OTR_KRUN/kiosk.vm $OTR_KRUN/kiosk.quality $OTR_KRUN/kiosk.desktop $OTR_KRUN/kiosk.shell
    [ $att -eq 1 ] && [ "$3" != reconnect ] && { wake_pc || return 5; }
    st=$(date +%s)
    B=$(pick_broker $att "$BRHA")
    ( connect "$U" "$P" "$B"; echo $? > $OTR_KRUN/kiosk.rc ) &
    xp=$!
    {
      echo "8"; echo "# $txt  ($(printf "$L_P_ATTEMPT" "$att")$([ "$B" != "$BRHA" ] && echo ", $B"))"
      # Progress from what really happens (FreeRDP logs almost nothing at its usual level): connected to the broker,
      # redirected to the virtual machine (a connection to another address), the desktop window on screen. With the
      # window the screen closes (100); a closed screen must not end this loop (watchdog): writes ignore SIGPIPE.
      trap '' PIPE
      local s1=0 s2=0 s3=0 n=0 s1n=0 s1w="" seen=0 lost=0 tcponly=0 fp ips first="" q lastq=0 stuck=0 stopped=0 ui uo lui="" luo=0 lut=0
      # the times of the sign-in (in tenths of a second): the broker, the VM made ready, Windows until the desktop
      local t0 t1="" t2="" t3 qn=0 qs=0 qm=0 qrx0=0 qrx qpk=0 qt0=0 qlr=0 qlt=0 qu=0 r
      t0=$(date +%s%1N)
      # the UTC offset the session started with: Windows takes the time zone of the device only when a session
      # opens (time zone redirection), so a session open across a change of the clock (daylight saving time)
      # stayed one hour off until it was opened again (26/10/2026, two sessions open since Friday)
      local tzo; tzo=$(date +%z)
      while kill -0 $xp 2>/dev/null; do
        fp=$(pgrep -P $xp -x xfreerdp3 | head -1)
        # Cancel pressed before FreeRDP was there: it goes as soon as it is
        [ -f $OTR_KRUN/kiosk.cancel ] && [ -n "$fp" ] && kill -9 "$fp" 2>/dev/null
        if [ -n "$fp" ] && [ $s3 -eq 0 ]; then
          ips=$(ss -tnpH state established 2>/dev/null | grep "pid=$fp," | awk '{print $4}' | sed 's/:[0-9]*$//' | sort -u)
          [ -z "$first" ] && first=$(echo "$ips" | head -1)
          if [ $s1 -eq 0 ] && [ -n "$ips" ]; then echo "30"; echo "# $L_P_AUTH"; s1=1; s1n=$n; t1=$(date +%s%1N); fi
          # still on the broker after 5 s: it is preparing the virtual machine, usually starting it
          if [ $s1 -eq 1 ] && [ $s2 -eq 0 ] && [ -z "$s1w" ] && [ $((n - s1n)) -ge 12 ]; then echo "45"; echo "# $L_P_VMSTART"; s1w=1; fi
          if [ $s2 -eq 0 ] && [ -n "$first" ] && echo "$ips" | grep -qvx "$first"; then echo "65"; echo "# $L_P_STARTING"; s2=1; t2=$(date +%s%1N); fi
          if xdotool search --onlyvisible --pid "$fp" >/dev/null 2>&1; then pointer_show; echo "# $L_P_READY"; echo "100"; s3=1
            # the desktop on the screen: from now on this is an open session, whatever happens next (0.3.7: before,
            # anything still running after SESSION_THRESHOLD seconds was, and an attempt slow to fail was taken for a
            # session that dropped). The event makes report.sh send the status at once, so the other thin clients soon
            # know the user is connected here ("already active" warning)
            : > $OTR_KRUN/kiosk.desktop; ev "session of $U opened (broker $B)"
            [ -f $OTR_KRUN/kiosk.helped ] && { ev "connected after the connection help ($(cat $OTR_KRUN/kiosk.helped))"; rm -f $OTR_KRUN/kiosk.helped; }
            t3=$(date +%s%1N); t1=${t1:-$t3}; t2=${t2:-$t1}
            ev "sign-in of $U: $(tenths $((t3 - t0))) s (broker $(tenths $((t1 - t0))) s, VM $(tenths $((t2 - t1))) s, Windows $(tenths $((t3 - t2))) s)$([ "$3" = reconnect ] && echo ', reconnection')"
            ( sleep 15; sudo -n "$OTR/usb-hold.sh" release >/dev/null 2>&1 ) & echo $! > $OTR_KRUN/kiosk.usbrel
            remember_ok "$U" "$P" "$first"; fi
        fi 2>/dev/null
        # the user's desktop ready (shell_check), looked for in the first 5 minutes after the window and said once
        # with how long Windows took after it: the "Windows" time of the sign-in ends at the window, which may show
        # only the welcome screen
        if [ $s3 -eq 1 ] && [ ! -f $OTR_KRUN/kiosk.shell ] && [ $(( $(date +%s%1N) - t3 )) -lt 3000 ] && shell_check; then
          ev "desktop of $U ready $(tenths $(( $(date +%s%1N) - t3 ))) s after the window"
        fi
        sleep 0.4; n=$((n + 1))
        # Watchdog, every ~5 s: FreeRDP alive but without any TCP connection for 60 s = stuck. Seen with USB
        # redirection: a USB hotplug event during the disconnect deadlocks urbdrc against drdynvc and the
        # process never exits, so the screen stays frozen and nothing reconnects. Killed, it exits with 137
        # and the session is reopened like after any drop.
        [ $((n % 12)) -eq 0 ] || continue
        fp=$(pgrep -P $xp -x xfreerdp3 | head -1); [ -n "$fp" ] || continue
        # a session minimized (the button of FreeRDP's bar, or of the title bar once out of full screen with
        # Ctrl+Alt+Enter): with no taskbar it would never come back
        if [ $s3 -eq 1 ]; then
          for w in $(xdotool search --pid "$fp" 2>/dev/null); do xprop -id "$w" WM_STATE 2>/dev/null | grep -q Iconic && xdotool windowactivate "$w" 2>/dev/null; done
        fi
        # Watchdog 4: the clock changed (daylight saving time): the session is opened again at once, like after a
        # drop (code 137, a few seconds, the programs stay open on the server), so Windows shows the new time
        if [ $s3 -eq 1 ] && [ "$(date +%z)" != "$tzo" ]; then ev "session of $U: the time changed ($tzo to $(date +%z), daylight saving time), opened again so Windows shows the new time"; tzo=$(date +%z); kill -9 "$fp"; continue; fi
        # Stopped by the kernel (state T: it tried the console, or anything else that stops it) for 10 s: it never
        # goes on by itself. What it was doing kept, killed, the attempt ends with an error (not a drop to retry).
        if [ "$(awk '/^State/{print $2}' /proc/"$fp"/status 2>/dev/null)" = T ]; then stopped=$((stopped + 5))
          if [ $stopped -ge 10 ]; then hang_report "$fp"; ev "watchdog: FreeRDP stopped (state T) for 10 s, killed"; touch $OTR_KRUN/kiosk.stopped; kill -9 "$fp"; continue; fi
        else stopped=0; fi
        # No desktop yet after CONNECT_TIMEOUT seconds (a VM that starts takes one or two minutes): this attempt
        # ends, said on the screen. The Cancel button ends it earlier.
        if [ $s3 -eq 0 ] && [ $(( $(date +%s) - st )) -ge "$ctmo" ]; then ev "connection of $U: no desktop after $ctmo s, stopped"; touch $OTR_KRUN/kiosk.timeout; kill -9 "$fp"; continue; fi
        if ss -tnpH state established 2>/dev/null | grep -q "pid=$fp,"; then seen=1; lost=0
          # Watchdog 2: connected, but FreeRDP no longer reads. Data waits in its sockets and the queue never shrinks
          # for 60 s (a working FreeRDP empties it all the time, even under load). Seen during a call with
          # microphone and camera: the server stopped sending at 09:46, the connection stayed up, the screen stayed
          # frozen for hours until the device was switched off. What it was doing goes to session-hang.log first.
          q=$(recvq "$fp")
          if [ "$q" -gt 0 ] && [ "$q" -ge "$lastq" ]; then stuck=$((stuck + 5)); else stuck=0; fi; lastq=$q
          if [ $stuck -ge 60 ]; then
            hang_report "$fp"; ev "watchdog: FreeRDP connected but no longer reading for 60 s ($q bytes waiting), killed (session-hang.log)"
            kill -9 "$fp"; stuck=0
          fi
          # Watchdog 3: the UDP transport stalled. FreeRDP keeps sending over UDP (input, acknowledgements, resends)
          # and for 60 s nothing comes back: the server no longer sends the screen. Seen twice during calls with
          # camera and microphone (21 and 23/10/2026, VM event 145 "no updates for 11038 s"): the pointer moved, the
          # picture and the sound were stuck, nothing waited unread (watchdog 2 saw nothing). An idle session sends
          # nothing and is never taken for one. Killed, it reconnects over TCP until the device restarts.
          if ss -uanpH 2>/dev/null | grep -q "pid=$fp,"; then
            read -r ui uo < <(udp_counts)
            if [ "$ui" != "$lui" ]; then lui=$ui; luo=$uo; lut=$(date +%s)
            elif [ $(( $(date +%s) - lut )) -ge 60 ] && [ $((uo - luo)) -ge 20 ]; then
              hang_report "$fp"; ev "watchdog: FreeRDP received nothing over UDP for $(( $(date +%s) - lut )) s while it sent $((uo - luo)) datagrams, killed: TCP until the device restarts (session-hang.log)"
              [ "$(cfg TRANSPORT)" = auto ] && touch $OTR_KRUN/kiosk.udpstall
              kill -9 "$fp"; lui=""
            fi
          else lui=""; fi
          # the quality of the session for the manager (Experience): the latency of the connection to the VM, what comes in
          if [ $s3 -eq 1 ]; then
            r=$(ss -tinpH state established 2>/dev/null | grep -A1 "pid=$fp," | grep -o 'rtt:[0-9.]*' | tail -1 | cut -d: -f2)
            qrx=$(rx_bytes); r=$(awk -v r="$r" 'BEGIN { printf "%d", r * 10 + 0.5 }')
            if [ $qn -eq 0 ] && [ $qt0 -eq 0 ]; then qrx0=$qrx; qt0=$(date +%s); qlr=$qrx; qlt=$qt0; fi
            if [ "$r" -gt 0 ]; then qn=$((qn + 1)); qs=$((qs + r)); [ "$r" -gt $qm ] && qm=$r; fi
            if [ $(( $(date +%s) - qlt )) -gt 0 ]; then r=$(( (qrx - qlr) * 8 / 1000 / ($(date +%s) - qlt) )); [ $r -gt $qpk ] && qpk=$r; qlr=$qrx; qlt=$(date +%s); fi
            # the session over UDP at least once (a UDP socket of FreeRDP), for the anonymous counts
            [ "${qu:-0}" = 1 ] || { ss -uanpH 2>/dev/null | grep -q "pid=$fp," && qu=1; }
            [ $qn -gt 0 ] && echo "$qn $qs $qm $qrx0 $qrx $qpk $(( $(date +%s) - qt0 )) ${qu:-0}" > $OTR_KRUN/kiosk.quality
          fi
          # the server it is connected to now (address:port), after the broker's redirect the VM (vm_alive)
          ss -tnpH state established 2>/dev/null | grep "pid=$fp," | awk '{print $4}' | sed 's/^\[::ffff:\([0-9.]*\)\]/\1/' | tail -1 > $OTR_KRUN/kiosk.vm
          # TRANSPORT=udp: connected for 30 s without a UDP socket = UDP blocked, or FreeRDP fell back to TCP
          # after a UDP failure. The connection ends and counts as a failed attempt: the next one tries UDP.
          if [ $udponly = 1 ]; then
            if ss -uanpH 2>/dev/null | grep -q "pid=$fp,"; then tcponly=0; else tcponly=$((tcponly + 5)); fi
            [ $tcponly -ge 30 ] && { ev "UDP only: the session of $U runs without UDP, closed"; touch $OTR_KRUN/kiosk.noudp; kill -9 "$fp"; }
          fi
        elif [ $seen = 1 ]; then
          lost=$((lost + 5))
          [ $lost -ge 60 ] && { ev "watchdog: FreeRDP alive without any connection for 60 s, killed"; kill -9 "$fp"; }
        fi
      done
      echo "100"; echo "# $L_P_READY"
    } | { if [ $GREETER = 1 ]; then ui message --progress --icon=busy --heading="$(plain "$L_P_TITLE")" --text="$(plain "$txt")" --button="$L_CANCEL:30"
          else yad --progress --auto-close --undecorated --skip-taskbar --center --width=$(pxs 470) \
            --title="$TITLE" --text="$L_P_TITLE" --button="$L_CANCEL:30" 2>/dev/null; fi
        # Cancel while it connects: this attempt ends now, back to the sign-in screen (no retry, no error)
        if [ $? -eq 30 ]; then touch $OTR_KRUN/kiosk.cancel; kill -9 $(pgrep -P $xp -x xfreerdp3) 2>/dev/null; fi; }
    wait $xp 2>/dev/null
    # ended before the USB devices came back: back now (a pending release must not hit the next connection)
    kill "$(cat $OTR_KRUN/kiosk.usbrel 2>/dev/null)" 2>/dev/null; rm -f $OTR_KRUN/kiosk.usbrel
    [ -s /run/openthinrdp-usb-held ] && sudo -n "$OTR/usb-hold.sh" release >/dev/null 2>&1
    pointer_idle_hide
    d=$(( $(date +%s) - st )); ec=$(cat $OTR_KRUN/kiosk.rc 2>/dev/null)
    SESS_SECS=$d
    quality_event "$U"
    shell_learn
    # Ended by the Cancel button (5: back to the sign-in, no message), or killed stuck or without a desktop in
    # time (6: said on the screen, never retried by itself)
    if [ -f $OTR_KRUN/kiosk.cancel ]; then rm -f $OTR_KRUN/kiosk.cancel $OTR_KRUN/kiosk.stopped $OTR_KRUN/kiosk.timeout; ev "connection of $U cancelled with the button after ${d}s"; return 5; fi
    # disconnected by an administrator from the manager (the flag, then FreeRDP ended): the session stays open on its
    # desktop, this device goes back to the sign-in and does not reconnect
    if [ -f $OTR_KRUN/kiosk.disconnect ]; then rm -f $OTR_KRUN/kiosk.disconnect; ev "session of $U disconnected from the manager after $(duration $d)"; return 5; fi
    # closed on purpose on this device (0.3.6): the key combination of SESSION_CLOSE_KEY (rdp-action.sh leaves the
    # flag) or the close button of FreeRDP's bar (SESSION_BAR; it aborts the connection: 145, CONNECT_CANCELLED). As a
    # disconnect from Windows: the session stays open on its desktop, the end page here, no reconnection
    if [ -f $OTR_KRUN/kiosk.userclose ] || { [ "$(cfg SESSION_BAR)" = on ] && [ "$ec" = 145 ] && grep -q CONNECT_CANCELLED $OTR_KRUN/kiosk.log; }; then
      ev "session of $U ended after $(duration $d) (closed on the device with $([ -f $OTR_KRUN/kiosk.userclose ] && echo 'the key' || echo 'the bar'))"
      rm -f $OTR_KRUN/kiosk.userclose; return 0
    fi
    if [ -f $OTR_KRUN/kiosk.stopped ] || [ -f $OTR_KRUN/kiosk.timeout ]; then
      if [ -f $OTR_KRUN/kiosk.stopped ]; then STOP_MSG=$L_E_STOPPED; else STOP_MSG=$(printf "$L_E_TIMEOUT" "$ctmo"); fi
      rm -f $OTR_KRUN/kiosk.stopped $OTR_KRUN/kiosk.timeout; return 6
    fi
    # credentials: from the EXIT CODE and first, at any duration. Never retry a wrong password (the attempts
    # would lock the account). 134 = wrong password (measured), 132 authentication, 154 wrong password,
    # 135 locked, 148/149/152 expired or must change, 151 disabled, 155-159 access denied or restricted
    CRED_MSG=""
    case "$ec" in
      132|134|154) CRED_MSG=$L_C_INVALID ;;
      135)         CRED_MSG=$L_C_LOCKED ;;
      148|149|152) CRED_MSG=$L_C_EXPIRED ;;
      151|157)     CRED_MSG=$L_C_DISABLED ;;
      155|156|158|159) CRED_MSG=$L_C_DENIED ;;
    esac
    if [ -n "$CRED_MSG" ]; then ev "sign-in refused for $U (code $ec)"; sudo -n "$OTR/remember.sh" forget >/dev/null 2>&1; return 1; fi
    # UDP only and closed for running without UDP: a failed attempt, also after a long session. Three in a
    # row = UDP does not get through: say so instead of cutting the user off every 30 s
    if [ -f $OTR_KRUN/kiosk.noudp ]; then
      rm -f $OTR_KRUN/kiosk.noudp; noudp=$((noudp + 1)); LAST_EC=$ec; LAST_ERR=udp
      [ $noudp -ge 3 ] && break
      txt="$L_E_UDP, $L_P_RETRY"; sleep 5; continue
    fi
    # 5 = ERRINFO_DISCONNECTED_BY_OTHER_CONNECTION: same user signed in from another device. Never retry,
    # also during a reconnection: taking the session back would drop the other device, which would do the same
    if [ "$ec" = 5 ]; then ev "session of $U taken over by another device after $(duration $d) (code 5): no reconnection"; return 4; fi
    # the user's desktop was ready in this attempt (shell_check): the VM is up, so a wait for it before (vm_wait, the
    # restart after the welcome screen below) is over, and a drop now is a drop to reconnect at once, not "VM not ready"
    shell_check && { vmwait=0; vmfails=0; }
    # Code 1 with the window open but the user's desktop never ready (shell_check), on a VM that shows when it is
    # (shell_known): the session never started for the user. Seen 09/12/2026: the broker started a VM switched off
    # with its updates half done, the window opened on the welcome screen and Windows restarted 75 s later to finish
    # them; the user saw nothing, then the end page and the password again. A shutdown or a disconnect by the
    # administrator comes after the desktop and keeps its rules below. Here it is an attempt: wait for the VM (it is
    # restarting) and sign in again with the same password. Within 5 minutes of the start, at most 3 times per
    # sign-in (an administrator who switches the VM off again and again is obeyed at the fourth). Below 20 s the
    # rule further down already makes it an attempt.
    if [ "$ec" = 1 ] && [ -f $OTR_KRUN/kiosk.desktop ] && ! shell_check && shell_known && [ "$d" -ge 20 ] && [ "$d" -lt 300 ] && [ $noshell -lt 3 ]; then
      noshell=$((noshell+1)); LAST_EC=$ec; LAST_ERR=vm
      ev "session of $U closed by the server (code 1) $(duration $d) after it started, before the desktop was ready: the VM is restarting, signing in again"
      vm_wait && { att=$((att-1)); continue; }
      break
    fi
    # a session whose desktop appeared was open: only the exit code counts. Without a desktop it is an attempt that
    # failed, however long FreeRDP took (0.3.7, #222: a PC with Remote Desktop off drops the packets, FreeRDP waited
    # for its timeout past SESSION_THRESHOLD, and the attempt was taken for a session that dropped: up to 20 silent
    # reconnections, then the sign-in screen without a word).
    # Exception: code 1 below 20 s stays an attempt (seen once while re-entering a session: with the shutdown
    # page the countdown would have switched the device off)
    if [ -f $OTR_KRUN/kiosk.desktop ] && ! { [ "$ec" = 1 ] && [ "$d" -lt 20 ]; }; then
      # A VM that is still booting or finishing an update accepts the session and drops it after ~22 s with the
      # desktop never activated (ERRCONNECT_ACTIVATION_TIMEOUT; seen 7 times in a row after a Windows feature update).
      # The first one is retried at once, from the second on it is the wait for Windows; during the wait
      # any early drop is part of it.
      if [ "$d" -lt 90 ] && ! deliberate "$ec" && { [ $vmwait -gt 0 ] || grep -q 'ERRCONNECT_ACTIVATION_TIMEOUT' $OTR_KRUN/kiosk.log; }; then
        vmfails=$((vmfails+1))
        if [ $vmwait -gt 0 ] || [ $vmfails -ge 2 ]; then vm_wait && { att=$((att-1)); continue; }; break; fi
        ev "session of $U dropped after $(duration $d) before the desktop was ready (code $ec): trying again$(last_error)"
        sleep 2; continue
      fi
      # Code 1 ("disconnection initiated by an administrative tool on the server") means: an administrator
      # disconnected the session, or the VM is shutting down or restarting. Both must end on the shutdown page,
      # never reconnect (the administrator would see the user come straight back, the VM would be started again).
      # The server also sends it when it closes a session the kiosk has just reopened after a drop: only then,
      # within 2 minutes of the automatic reconnection and once every 5 minutes, it counts as one more drop.
      # (A user disconnect or sign out from Windows ends with 12.)
      if [ "$ec" = 1 ] && [ "$3" = reconnect ] && [ "$d" -lt 120 ] && [ $(( $(date +%s) - ${LAST_EC1:-0} )) -gt 300 ]; then
        LAST_EC1=$(date +%s); ev "session of $U closed by the server $(duration $d) after the automatic reconnection (code 1): reconnecting once more"; return 3
      fi
      # Windows 11 also sends 1, never 5, when another device takes the session over, directly on the VM or through
      # the broker (measured 13/10/2026). A VM that still answers did not shut down: the session was taken over or
      # disconnected on the server. Same page as code 5: no reconnection, Resume here on request.
      if [ "$ec" = 1 ] && vm_alive; then
        ev "session of $U disconnected after $(duration $d) while its VM still runs (code 1): taken over by another device or disconnected on the server, no reconnection"; return 4
      fi
      if deliberate "$ec"; then ev "session of $U ended after $(duration $d) ($(reason "$ec"), code $ec)"; return 0; fi
      ev "session of $U DROPPED after $(duration $d) ($(reason "$ec"), code $ec): reconnecting$(last_error)"; return 3
    fi
    LAST_EC=$ec; LAST_ERR=$(err_class "$ec")
    # the broker answered and only the VM was missing: the next attempts go to the same broker (connect, kiosk.brpin).
    # Any other failure lets the alias choose again
    if [ "$LAST_ERR" = vm ]; then cp -f $OTR_KRUN/kiosk.srv $OTR_KRUN/kiosk.brpin 2>/dev/null; else rm -f $OTR_KRUN/kiosk.brpin; fi
    # the broker answered and the VM refused twice in a row: it is restarting or updating, wait for it instead of
    # spending the attempts (16 attempts and "desktop not available" were seen during a Windows update)
    if [ "$LAST_ERR" = vm ]; then vmfails=$((vmfails+1)); else vmfails=0; fi
    if [ $vmwait -gt 0 ] || [ $vmfails -ge 2 ]; then
      [ $vmwait -eq 0 ] && ev "$(attempt_failed)"
      vm_wait && { att=$((att-1)); continue; }
      break
    fi
    ev "$(attempt_failed)"
    # why, checked once at the first failure (0.3.7, #222). With one PC (no domain) a clear cause ends the attempts at
    # once and the help says what to do; with a domain the brokers may come back: the attempts go on, the cause is
    # said at the end. Never while reconnecting a session that dropped (the network is coming back)
    if [ -z "$DIAG" ] && [ "$3" != reconnect ] && case "$LAST_ERR" in dns|broker|other) true ;; *) false ;; esac; then
      DIAG=$(diag_screen "$B"); ev "connection check of $B: $DIAG"
      [ "$(setup_kind)" != domain ] && [ "$DIAG" != rdp-answers ] && break
    fi
    txt="$(err_title $LAST_ERR), $L_P_RETRY"
    sleep 5
  done
  ev "desktop not available for $U after $att attempts: $LAST_ERR${DIAG:+ ($DIAG)}"
  return 2
}

# --- kiosk page (WEB_BUTTON=kiosk) --------------------------------------------------------------
# A page opened without a network would stay on the error: wait for the network up to 60 s.
kiosk_page(){
  local url i; url=$(cfg KIOSK_URL); [ -z "$url" ] && return 1
  for i in $(seq 1 60); do net_ok && break; sleep 1; done
  ev "kiosk page: opening $url"
  "$OTR/browser.sh" kiosk "$url"
  ev "kiosk page: closed"
}
# Countdown of the login form in kiosk mode: if within 5 s nobody touches the screen, moves the mouse or
# presses a key, close the form and mark "expired" (-> page). Any input stops it and the form stays.
# Without mouse and keyboard the page starts by itself. Without xprintidle: plain countdown.
KEXP=/tmp/otr-kiosk-expired
kiosk_countdown(){
  local t0 el idle i; t0=$(date +%s%3N)
  for i in $(seq 1 50); do
    sleep 0.1
    if command -v xprintidle >/dev/null; then
      idle=$(xprintidle 2>/dev/null); el=$(( $(date +%s%3N) - t0 ))
      # input arrived after the form appeared (300 ms margin for the window to open): stopped, from now on
      # the 5 minutes without input rule applies
      [ -n "$idle" ] && [ "$idle" -lt $(( el - 300 )) ] && [ $el -gt 600 ] && { kiosk_idle; return; }
    fi
  done
  touch $KEXP; pkill -f -- '--class=OtrLogin' 2>/dev/null
}
# kiosk stopped by hand and then left alone: after 5 minutes without input the page comes back
kiosk_idle(){
  local idle
  while sleep 5; do idle=$(xprintidle 2>/dev/null); [ -n "$idle" ] && [ "$idle" -gt 300000 ] && break; done
  touch $KEXP; pkill -f -- '--class=OtrLogin' 2>/dev/null
}
# power_off REASON [reboot]: switch off (or restart), after a software update that is installing
power_off(){
  local act=poweroff; [ "$2" = reboot ] && act=reboot
  ev "$([ $act = reboot ] && echo restart || echo 'power off') ($1)"
  if updating; then
    ev "$act waits for the software update to finish"
    echo $act > $OTR_KRUN/openthinrdp-poweroff-pending   # install.sh does not restart the X session, auto-update.sh does this
    # full screen with the progress; ends when the update is over
    ui message --update --icon=update --heading="$(plain "$L_UPDATE_RUNNING")" --text="$(plain "$L_WAIT_UPDATE") (%p%)"
    wait_update
  fi
  # apply.sh writes /etc/network/interfaces and the other files of the system in the background: switching off in the
  # middle of one of them is how a device comes back with a half-written file (no Wi-Fi, settings that look lost). Wait
  # for its lock, then flush what is on the disk. 10 s at most: a power off must not hang on a stuck script. (#201;
  # the lock opened for reading: the file is root's, this runs as the kiosk user, and flock needs no more)
  local i
  if [ -r /run/openthinrdp-apply.lock ]; then
    exec 8</run/openthinrdp-apply.lock
    for i in $(seq 1 20); do flock -n 8 && break; sleep 0.5; done
    exec 8<&-
  fi
  sync
  # the live system from a USB stick: what was set and installed goes to the stick now and while it switches off (the
  # first time the partition made at this start is filled then, persist.sh seed). Said on the screen: the stick stays in
  if live_stick; then
    ui message --icon=busy --heading="$(plain "$L_LIVE_SAVING_T")" --text="$(plain "$L_LIVE_SAVING")" --timeout=4 >/dev/null &
    sync; sleep 4
  fi
  # through sudo (sudoers: these two commands only): the image has no polkit, and without it logind refused the kiosk
  # ("Access denied", #239). A refusal of any kind is said in the events, not a silent logo on the screen
  local err; sleep 1; err=$(sudo -n /usr/bin/systemctl $act 2>&1) || err=$(systemctl $act 2>&1) || ev "$act refused: $(echo "$err" | head -1 | cut -c1-150)"; exit 0
}
# the live system started from a USB stick (not installed), and one that cannot keep its settings (Ventoy or another
# boot manager, a CD, no room on the stick: persist.sh): everything set on it is lost at power off
live_stick(){ [ -d /run/live/medium ] && ! otr_installed; }
live_unsaved(){ live_stick && case "$(cat /run/openthinrdp-persist 2>/dev/null)" in "not a live stick"|"no room") true ;; *) false ;; esac; }
# ui MODE ARGS...: the screens of ui.py (sign-in, messages, progress) with the colors and pictures of the site
ui(){ local m=$1; shift; python3 "$OTR/ui.py" "$m" --title="$TITLE" --lang="$(cfg LANGUAGE)" --top="$(cfg BG_TOP)" --bottom="$(cfg BG_BOTTOM)" \
        --splash="$SPLASH" --logo="$LOGO" "$@" 2>/dev/null; }
# plain text for ui.py: no Pango tags
plain(){ printf '%s' "$1" | sed 's/<[^>]*>//g'; }
# The keyboard of the settings in X, now (#269), and the layout X really has after it, for the status (report.sh
# KEYBOARD_X: the manager shows a device whose keys are not the ones set, #270)
kbd_set(){ KBNOW=$(otr_keyboard); setxkbmap "$KBNOW" 2>/dev/null && KBSET=$KBNOW
  setxkbmap -query 2>/dev/null | sed -n 's/^layout: *//p' > $OTR_KRUN/kiosk.kbd; }
# KEYBOARD as the settings save it: <shown> <shown at the opening> <language saved>. Untouched with the language too: as
# it was (empty = it follows the language). Otherwise what the field shows: empty when that is the language's own
# layout, else the layout itself; so changing only the language never changes the keys under the fingers
kbd_saved(){ if [ "$1" = "$2" ] && [ "$3" = "$(cfg LANGUAGE)" ]; then cfg KEYBOARD
  elif [ "$1" = "$(otr_lang_kbd "$3")" ]; then echo ""; else echo "$1"; fi; }
# --- updates of a device without a management folder: asked on its screen ----------------------------------------
# With central settings (a management folder, the manager) the site decides and nothing is asked here. Without them
# (the live system from the USB stick, an image of its own with site.conf only) nobody else decides: auto-update.sh
# offers every new version (/run/openthinrdp-update-offer: "<new> <current> [<major>]") with its changes, and this
# asks at the sign-in screen. A normal update: Enter or 30 s without an answer installs it. A major update (a change
# to how a session connects or runs): only with a yes. Not now: until the next start. The install restarts the kiosk.
managed(){ [ -s "$OTR_LIB/central-common.conf" ]; }
update_question(){
  local i v cur maj rc
  [ -f /run/openthinrdp-update-offer ] && [ ! -f $OTR_KRUN/openthinrdp-update-declined ] || return 0
  read -r v cur maj < /run/openthinrdp-update-offer; [ -n "$v" ] || return 0
  [ "$(cat $OTR_KRUN/openthinrdp-update-accepted 2>/dev/null)" = "$v" ] && return 0
  # an offer of before the version running now (installed another way meanwhile: the manager, a job, by hand) is not
  # one any more: never "update to" an older version (seen 09/12/2026, 0.3.15 -> 0.4.3 offered the 0.4.2 it had found)
  i=$(cat "$OTR_LIB/update-version" 2>/dev/null || cat "$OTR/VERSION" 2>/dev/null)
  [ -n "$i" ] && [ "$(printf '%s\n%s\n' "$v" "$i" | sort -V | tail -1)" = "$i" ] && return 0
  if [ -n "$maj" ]; then
    ui text --heading="$(plain "$(printf "$L_UPD_MAJOR_T" "$v")")" --text="$(plain "$(printf "$L_UPD_MAJOR" "$cur" "$v")")" \
       --t-close="$L_UPD_NOTNOW" --button="$(printf "$L_UPD_GET" "$v"):1" < /run/openthinrdp-update-notes
  else
    ui text --heading="$(plain "$L_UPD_OFFER_T")" --text="$(plain "$(printf "$L_UPD_OFFER" "$cur" "$v")")" --timeout=30 \
       --t-close="$L_UPD_NOTNOW" --button="$(printf "$L_UPD_GET" "$v"):1" --primary=1 < /run/openthinrdp-update-notes
  fi
  rc=$?
  # 1 = install; 70 = 30 s without an answer (a normal update only: the major question has no timeout)
  if [ $rc != 1 ] && [ $rc != 70 ]; then
    : > $OTR_KRUN/openthinrdp-update-declined; ev "software update $v not now, on the device: staying on $cur until the next start"; return 0
  fi
  update_install "$v" "on the device$([ -n "$maj" ] && echo ' (major update)')"
}
# update_install VERSION WHY: the event starts report.sh, which installs it; the install restarts this kiosk with it
update_install(){
  local v=$1 i
  echo "$v" > $OTR_KRUN/openthinrdp-update-accepted; ev "software update $v chosen $2"
  { echo "10"; echo "# $(printf "$L_UPD_GET" "$v")"
    for i in $(seq 1 120); do updating && break; sleep 0.5; done
    echo "100"; } | ui message --progress --icon=update --heading="$(plain "$L_UPDATE_RUNNING")" --text="$(plain "$(printf "$L_UPD_GET" "$v")")"
  ui message --update --icon=update --heading="$(plain "$L_UPDATE_RUNNING")" --text="$(plain "$L_UPD_INSTALL") (%p%)"
  wait_update
}
# At the start of a device without a management folder (#199): the sign-in screen at once, never behind the update
# check (it used to wait up to 20 s for a network and 45 s for the update source: a minute at every power on). The
# check runs in the background (report.sh at boot). A version offered later: update_watch closes the sign-in screen
# once nobody has typed for 10 s (not in a session), and the main loop asks (update_question) before drawing it again.
start_update_check(){
  managed || [ "$(cfg UPDATE_FROM)" = off ] && return 0
  first_update               # the first start: the newest version before anything else
  update_question            # an offer already there (the kiosk restarted): asked now
}
# The FIRST start of a device without a management folder (nothing set up yet: the ISO someone is trying, a new
# install): the newest version is installed before the hardware test and the setup, without asking. Whoever tries
# OpenThinRDP tries the current version, not the one of the ISO with what was fixed since (#201). Only with a
# network: a cable within 10 s; on Wi-Fi this runs again as soon as the Wi-Fi page connects. Once per start (the
# install restarts the kiosk with the new version); the other starts never wait for the check (#199).
first_update(){
  local i v cur maj
  [ -z "$(cfg BROKER)" ] || return 0
  managed || [ "$(cfg UPDATE_FROM)" = off ] && return 0
  [ -f $OTR_KRUN/openthinrdp-first-update ] && return 0
  for i in $(seq 1 20); do net_ok && break; sleep 0.5; done
  net_ok || return 0
  : > $OTR_KRUN/openthinrdp-first-update
  if [ ! -f /run/openthinrdp-update-offer ]; then
    # the event starts report.sh at once, which asks the update source (an answer in seconds; 45 s at most)
    ev "first start: looking for a newer version"
    { echo "15"; echo "# $L_UPD_CHECK"
      for i in $(seq 1 90); do [ -f /run/openthinrdp-update-offer ] || [ -f /run/openthinrdp-update-checked ] && break; sleep 0.5; done
      echo "100"; } | ui message --progress --icon=busy --heading="$(plain "$L_UPD_CHECK_T")" --text="$(plain "$L_UPD_CHECK")"
  fi
  [ -f /run/openthinrdp-update-offer ] || { ev "first start: no newer version found"; return 0; }
  read -r v cur maj < /run/openthinrdp-update-offer; [ -n "$v" ] || return 0
  update_install "$v" "at the first start (from $cur)"
}
# The language and the keyboard first, as Windows asks them (the first start of a new device, region_open): the
# questions after it in the language chosen, and what is typed then (the network folder, the computer, a password)
# with the keyboard that is really there. A site that set its language, a management folder, a device set up: not
# asked. After first_update: a newer version asks it with its own screen.
region_question(){
  local l f lang kb tmp
  [ $GREETER = 1 ] && region_open || return 0
  read -r lang kb < <({ for l in $(otr_langs); do
      f=$(otr_lang_file "$l") || continue
      # every language with its own texts: a subshell, the texts of the device stay as they are
      ( otr_lang_read "$OTR/lang/en.sh"; [ "$l" = en ] || otr_lang_read "$f" keys
        printf 'L\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$l" "$(otr_lang_name "$l")" "$(otr_lang_kbd "$l")" \
          "$(plain "$L_REGION_T")" "$(plain "$L_REGION")" "$L_F_LANGUAGE" "$L_F_KEYBOARD" "$L_REGION_TRY" "$L_NEXT" )
    done; otr_kbds | sed 's/^/K\t/'; } | ui region --kbd="$(otr_keyboard)")
  if otr_langs | grep -qx -- "${lang:-x}" && [[ ${kb:-} =~ ^[a-z][a-z0-9_-]{1,15}$ ]]; then
    # the keyboard stored only when it is not the usual one of the language: then it keeps following the language
    [ "$kb" = "$(otr_lang_kbd "$lang")" ] && kb=""
    tmp=$(mktemp); printf 'LANGUAGE=%s\nKEYBOARD=%s\n' "$lang" "$kb" > "$tmp"
    if sudo -n "$OTR/save-config.sh" "$tmp" --heal >/dev/null 2>&1; then ev "language and keyboard chosen at the first start: $lang ${kb:-$(otr_lang_kbd "$lang")}"
    else ev "language and keyboard of the first start not saved ($lang ${kb:-$(otr_lang_kbd "$lang")})"; fi
    rm -f "$tmp"; otr_lang
  fi
  # the keyboard of the settings again: the screen set the one tried last
  kbd_set
}
start_update_check
region_question
# the live system (from the USB stick) tests the hardware at its first start: what anyone trying it wants to know.
# The mark in the home folder: on a stick that keeps its settings it stays, and the test is not shown at every start
otr_installed || [ -f "$HOME/.openthinrdp-selftest-shown" ] || { : > "$HOME/.openthinrdp-selftest-shown"; selftest_dialog; }

# --- main loop ----------------------------------------------------------------------------------
# first start: no broker yet -> the settings dialog opens by itself (it is the setup of a new device).
# A new device takes its name from the MAC address in the boot service, which runs alongside: wait for it (20 s
# at most), otherwise the dialog shows "thinclient" and saving it would undo the new name.
if [ -z "$(cfg BROKER)" ]; then
  for i in $(seq 1 40); do
    [ "$(hostname)" != thinclient ] && break
    case "$(systemctl show -p ActiveState --value openthinrdp-boot.service 2>/dev/null)" in active|failed) break ;; esac
    sleep 0.5
  done
  # with a domain or without, asked once (also live from the USB stick): the settings then show only what it needs
  if [ -z "$(setup_kind)" ] && [ $GREETER = 1 ]; then
    ui message --icon=info --heading="$(plain "$L_SETUP_ASK_T")" --text="$(plain "$L_SETUP_ASK")" \
       --button="$L_SETUP_DOMAIN:22" --button="$L_SETUP_WORKGROUP:21" --primary=21 --default=21 >/dev/null
    case $? in 22) k=domain ;; *) k=workgroup ;; esac
    tmp=$(mktemp); printf 'SETUP=%s\n' "$k" > "$tmp"; sudo -n "$OTR/save-config.sh" "$tmp" --heal >/dev/null 2>&1; rm -f "$tmp"
    ev "kind of setup chosen at the first start: $k"
  fi
  # the anonymous data for the project, asked once too, when neither the device nor its site chose: what each level
  # sends is said on the screen, Full is the one ready (stats.sh sends nothing before the answer)
  if ! anon_decided && [ $GREETER = 1 ]; then
    ui message --icon=info --heading="$(plain "$L_STATS_ASK_T")" --text="$(plain "$L_STATS_ASK")" \
       --button="$L_STATS_OFF:33" --button="$L_STATS_ERRORS:32" --button="$L_STATS_FULL:31" --primary=31 --default=31 >/dev/null
    case $? in 33) k=off ;; 32) k=errors ;; *) k=full ;; esac
    tmp=$(mktemp); printf 'ANON_STATS=%s\n' "$k" > "$tmp"; sudo -n "$OTR/save-config.sh" "$tmp" --heal >/dev/null 2>&1; rm -f "$tmp"
    ev "anonymous data chosen at the first start: $k"
  fi
  ev "no broker configured: settings dialog opened"; settings_dialog
fi
AUTO=1       # the first sign-in screen may sign in with the password remembered (remember.sh)
CONN=""      # the computer chosen on the sign-in screen when there are several (CONNECTIONS); empty = BROKER
KSTOPPED=0   # 1 = somebody used the form: no countdown until we go back to the page
while true; do
  # a new version offered to a device without a management folder: asked before the sign-in screen (update_question)
  update_question
  look
  # the keyboard of the settings now, also when the management folder changed it (or the language it follows):
  # before, only the start of X set it (#269)
  [ "$(otr_keyboard)" = "${KBSET:-}" ] || kbd_set
  HOSTN=""; { read -r HOSTN; } 2>/dev/null < /proc/sys/kernel/hostname   # what hostname prints, without starting it
  WEB=$(cfg WEB_BUTTON); WEBBTN=()
  case "$WEB" in app|browser) WEBBTN=(--button="$(cfg WEB_LABEL):7") ;; kiosk) WEBBTN=(--button="$L_KIOSK:7") ;; esac
  KTXT=""; KPID=""; rm -f $KEXP
  [ -z "$(cfg BROKER)" ] && KTXT="\n<small>$L_NO_BROKER</small>"
  live_unsaved && KTXT="$KTXT\n<small>$L_LIVE_UNSAVED</small>"
  if [ "$WEB" = kiosk ]; then
    if [ -z "$(cfg KIOSK_URL)" ]; then KTXT="\n<small>$L_K_NOPAGE</small>"
    elif [ $KSTOPPED -eq 0 ]; then KTXT="\n<small>$L_K_COUNTDOWN</small>"; kiosk_countdown & KPID=$!
    elif command -v xprintidle >/dev/null; then KTXT="\n<small>$L_K_IDLE</small>"; kiosk_idle & KPID=$!
    fi
  fi
  # IP only if already there: the form does not wait for it (it is always shown in the settings dialog)
  IPNOW=$(ipv4)
  # the password remembered: the first sign-in screen after the start signs in by itself (once: after a session or a
  # failure the screen is shown as always)
  # how long the device took from power on to its first sign-in screen (once per start; /tmp is new at every start).
  # Only within 10 minutes of power on: a kiosk restarted later (an update from a version without the mark) would
  # measure how long the device has been on (#199)
  [ -e $OTR_KRUN/kiosk.bootready ] || { : > $OTR_KRUN/kiosk.bootready; read -r up _ < /proc/uptime; up=${up%%.*}
    [ "$up" -lt 600 ] && ev "sign-in screen ready $up s after power on"; }
  # (sudo only when the setting is on: remember.sh gives nothing otherwise, and sudo costs a start of its own)
  AUTOL=""; [ "$AUTO" = 1 ] && { AUTO=0; [ "$(cfg REMEMBER_PASSWORD)" = on ] && AUTOL=$(sudo -n "$OTR/remember.sh" get 2>/dev/null); }
  if [ -n "$AUTOL" ]; then OUT="${AUTOL%%$'\t'*}|${AUTOL#*$'\t'}"; rc=10; ev "automatic sign-in of ${AUTOL%%$'\t'*} (password remembered)"
  elif [ $GREETER = 1 ]; then
    WEBL=""; case "$WEB" in app|browser) WEBL=$(cfg WEB_LABEL) ;; kiosk) WEBL=$L_KIOSK ;; esac
    NOTE=$(printf '%b' "$KTXT" | sed 's/<[^>]*>//g; /^$/d')
    OUT=$(ui login --class=OtrLogin --heading="$L_LOGIN_HEADING" \
          --info="$HOSTN${IPNOW:+  ·  $IPNOW}" --note="$NOTE" --user="${NEXTU:-$DEF}" \
          --web="$WEBL" --t-user="$L_USER" --t-password="$L_PASSWORD" \
          --t-signin="$L_SIGNIN" --t-shutdown="$L_SHUTDOWN" --t-restart="$L_RESTART" --t-settings="$L_SETTINGS" \
          --t-diag="$L_DIAG" --t-power="$L_POWER" --hosts="$(conn_hosts)" --host="$CONN" \
          --t-net="$L_NET_CABLE|$L_NET_WIFI|$L_NET_NONE|$L_NET_NOIP" 2>/dev/null)
    rc=$?
    # 1 or 2 = ui.py did not work (a Python error; the sign-in screen never ends so): the yad form from now on, a sign-in
    # must always be possible
    case $rc in 1|2) GREETER=0; ev "sign-in screen of ui.py failed (code $rc): the simple form from now on"; continue ;; esac
  else
    # Enter in the password field presses the LAST button: Sign in goes last with the highest code
    OUT=$(yad --form $IMG --class=OtrLogin --title="$TITLE" \
          --text="<b>$L_LOGIN_HEADING</b>   [ $HOSTN${IPNOW:+  -  IP $IPNOW} ]$KTXT" \
          --separator="|" --field="$L_USER" --field="$L_PASSWORD:H" --focus-field=2 --width=$(pxs 430) --center \
          --button="$L_SHUTDOWN:5" --button="⚙:3" --button="ℹ:4" "${WEBBTN[@]}" --button="$L_SIGNIN:10" "${NEXTU:-$DEF}" "" 2>/dev/null)
    rc=$?
  fi
  # kiosk: nobody touched anything -> page; otherwise the form stays without countdown
  NEXTU=""
  if [ -n "$KPID" ]; then
    kill $KPID 2>/dev/null; wait $KPID 2>/dev/null
    if [ -f $KEXP ]; then rm -f $KEXP; KSTOPPED=0; kiosk_page; continue; fi
    # stopped only when a button closed the form: closed by monitor_watch (late monitor) = draw it again
    case $rc in 0|3|4|5|6|7|8|10) [ $KSTOPPED -eq 0 ] && ev "kiosk page: start stopped by the user"; KSTOPPED=1 ;; *) continue ;; esac
  fi
  # the power menu of the sign-in screen is already a deliberate choice: no second question
  [ $rc -eq 6 ] && power_off "Restart button" reboot
  [ $rc -eq 5 ] && [ $GREETER = 1 ] && power_off "Shut down button"
  if [ $rc -eq 5 ]; then
    # dialog WITHOUT fields: Enter presses the FIRST button -> No goes first
    yad $IMG --title="$TITLE" --width=$(pxs 360) --center --text="<b>$L_ASK_SHUTDOWN</b>" \
        --button="$L_NO:1" --button="$L_YES_SHUTDOWN:5" 2>/dev/null
    [ $? -eq 5 ] && power_off "Shut down button"
    continue
  fi
  [ $rc -eq 3 ] && { settings_dialog; continue; }
  # the network on the sign-in screen pressed: the Wi-Fi page, behind the PIN of the settings
  [ $rc -eq 8 ] && { pin_ok && { wifi_page; first_update; }; continue; }
  [ $rc -eq 4 ] && { diag_dialog; continue; }
  if [ $rc -eq 7 ]; then
    [ "$WEB" = kiosk ] && { KSTOPPED=0; kiosk_page; continue; }
    "$OTR/browser.sh"; continue
  fi
  { [ $rc -eq 10 ] || [ $rc -eq 0 ]; } || { sleep 1; continue; }
  U=$(echo "$OUT" | cut -d'|' -f1); P=$(echo "$OUT" | cut -d'|' -f2-); P=${P%|}
  # the computer chosen on the sign-in screen (several computers), else the main one
  CONN=""; [ -f $OTR_KRUN/kiosk.host ] && { CONN=$(cat $OTR_KRUN/kiosk.host); rm -f $OTR_KRUN/kiosk.host; }
  [ "$CONN" = "$(cfg BROKER)" ] && CONN=""
  # an empty field = the default user AS IT IS NOW (read again: the form may have been drawn before the central
  # settings brought it); still nobody = the name is asked, never a connection without a user (FreeRDP would ask for
  # it on the console nobody sees)
  [ -z "$U" ] && U=$(cfg DEFAULT_USER); [ -z "$P" ] && continue
  if [ -z "$U" ]; then ui message --icon=warn --text="$(plain "$L_E_NOUSER")" --timeout=8 --button="$L_OK:0" --primary=0 --default=0; continue; fi
  OTHER=$(session_elsewhere "$U")
  if [ -n "$OTHER" ]; then
    # dialog WITHOUT fields: Enter presses the FIRST button -> Cancel (nobody drops a colleague by mistake)
    ui message --icon=warn --text="$(plain "$(printf "$L_ELSEWHERE" "$U" "$OTHER")")" \
       --button="$L_CANCEL:1" --button="$L_CONNECT_ANYWAY:10" --primary=1 --default=1
    [ $? -eq 10 ] || { ev "sign-in of $U cancelled: session already active on $OTHER"; continue; }
    ev "session of $U already active on $OTHER: connecting here confirmed"
  fi
  MODE=""; DROPS=0
  while true; do
    session "$U" "$P" $MODE; res=$?
    # dropped: back into the same session without asking (never the shutdown page); after 20 drops in a row
    # back to the login. A session that stayed up at least 5 minutes resets the count.
    if [ $res -eq 3 ]; then
      [ "${SESS_SECS:-0}" -ge 300 ] && DROPS=0
      DROPS=$((DROPS+1)); MODE=reconnect
      [ $DROPS -le 20 ] && { sleep 2; continue; }
      ev "too many drops in a row for $U: back to the login"; break
    fi
    if [ $res -eq 2 ] && [ "$MODE" = reconnect ]; then show_err "$LAST_ERR" "$U" "$L_E_NOTRESTORED"; break; fi
    MODE=""; DROPS=0
    # cancelled with the button: straight back to the sign-in; stuck or too slow: said, then back to the sign-in
    [ $res -eq 5 ] && break
    if [ $res -eq 6 ]; then
      ui message --icon=error --text="$(plain "$STOP_MSG")" --small="$(hostname)  ·  IP $(ipv4)  ·  $(date '+%d/%m %H:%M')" \
         --timeout=60 --button="$L_OK:0" --primary=0 --default=0
      break
    fi
    if [ $res -eq 4 ]; then
      # no reconnection; the user moved to the other device -> this one switches off after 30 s.
      # Dialog WITHOUT fields: Enter presses the FIRST button -> Back to login; Resume here only by click
      ui message --icon=warn --text="$(plain "$(printf "$L_TAKEN" "$U")")" --timeout=30 \
         --button="$L_BACK_LOGIN:1" --button="$L_RESUME_HERE:10" --button="$L_SHUTDOWN:5" --primary=1 --default=1
      rc=$?
      [ $rc -eq 10 ] && { ev "session of $U resumed on this device (user choice)"; continue; }
      { [ $rc -eq 5 ] || [ $rc -eq 70 ]; } && power_off "session taken over by another device"
      break
    fi
    if [ $res -eq 0 ]; then
      OFF=$(cfg_num SHUTDOWN_SECS 10); TOPT=(); TXT=$L_END_ASK; BOPT=()
      # the live system from a USB stick (someone trying OpenThinRDP, a laptop at home): no countdown, it is
      # switched off only when asked, with the settings written to the stick first (power_off)
      if live_stick; then OFF=0; BOPT=(--button="$L_BACK_LOGIN:1"); fi
      [ "$OFF" -gt 0 ] && { TOPT=(--timeout="$OFF"); TXT=$(printf "$L_END_COUNTDOWN" "$OFF"); }
      # Enter = Connect. 10/0 = Connect, 5 = Shut down, 70 = countdown expired, anything else = login
      ui message --icon=power --heading="$(plain "$L_END_TITLE")" --text="$(plain "$TXT")" "${TOPT[@]}" \
         --button="$L_SHUTDOWN:5" "${BOPT[@]}" --button="$L_CONNECT:10" --primary=10 --default=10
      rc=$?
      if [ $rc -eq 10 ] || [ $rc -eq 0 ]; then
        # Connect after a sign out or a disconnect: whoever is in front of the device now types the password again,
        # the name stays filled in (#240). The password remembered for the default user (REMEMBER_PASSWORD=on)
        # connects as at power on; a dropped connection never comes here (res 3 above)
        [ "$(sudo -n "$OTR/remember.sh" get 2>/dev/null)" = "$U"$'\t'"$P" ] && continue
        ev "session of $U ended: Connect asks the password again"; NEXTU=$U; P=""; OUT=""; break
      fi
      { [ $rc -eq 5 ] || [ $rc -eq 70 ]; } && power_off "after the session ended"
      break
    elif [ $res -eq 1 ]; then
      # without a domain: the Microsoft account and the PIN of Windows Hello are the usual cause, said with its steps
      # and the help on the site (0.3.7); a locked, expired or disabled account as before
      if [ "$(setup_kind)" != domain ] && [ "${CRED_MSG:-$L_C_INVALID}" = "$L_C_INVALID" ]; then help_screen password "" password; break; fi
      HINT=""; [ "$(setup_kind)" = workgroup ] && HINT="\n\n$L_C_MSACCOUNT"
      ui message --icon=error --text="$(plain "${CRED_MSG:-$L_C_INVALID}$HINT")" --timeout=20 --button="$L_OK:0" --primary=0 --default=0; break
    else
      # one PC and a cause found: the help with its steps, Try again, Change the address (0.3.7, #222)
      if [ -n "$DIAG" ] && [ "$(setup_kind)" != domain ]; then
        help_screen "$DIAG" "${CONN:-$(cfg BROKER)}" connect; rc=$?
        [ $rc -eq 10 ] && { ev "connection help: trying again"; continue; }
        [ $rc -eq 11 ] && { ev "connection help: changing the address"; settings_dialog; }
        break
      fi
      show_err "$LAST_ERR" "$U"; break
    fi
  done
done
