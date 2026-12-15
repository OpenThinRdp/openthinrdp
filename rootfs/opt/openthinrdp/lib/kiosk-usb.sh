# shellcheck shell=bash
# The corner of the USB devices during a session (0.4.5): bottom right of the main screen, just above the clock of
# Windows (ui.py corner). Every device plugged in or out is said there for a few seconds by its name (hubs are not:
# they are only the way the others come); while a stick is mounted here (usb-mount.sh) the button that removes the
# sticks safely stays there: every write finished, unmounted, the stick switched off (usb-eject.sh). A stick still in
# use is said, not unmounted. Started by session_watch when the desktop is on the screen, stopped with the session.

# usb_names VAR: the USB devices plugged in now, "port<TAB>name" one per line (the name the device gives, or its id)
usb_names(){ local _und _unc _unn _uns=""
  for _und in "$USB_SYS"/[0-9]*-*; do
    [[ ${_und##*/} == *:* ]] && continue
    _unc=""; { read -r _unc < "$_und/bDeviceClass"; } 2>/dev/null; [ "$_unc" = 09 ] && continue
    _unn=""; { read -r _unn < "$_und/product"; } 2>/dev/null; [ -n "$_unn" ] || usb_idv _unn "$_und"
    _uns+="${_und##*/}"$'\t'"$_unn"$'\n'
  done
  printf -v "$1" '%s' "$_uns"; }

# usb_sticks_mounted: 0 when a stick is mounted here (a /dev/sd* on /media)
usb_sticks_mounted(){ local d m _
  while read -r d m _; do [[ $d == /dev/sd* && $m == /media/* ]] && return 0; done < "${USB_MOUNTS:-/proc/mounts}"
  return 1; }

usb_corner(){
  local -A was=() now=(); local l k note="" nt=0 btn shown="" w="" r out a i o busy first=1
  local above=$(( 48 * ${SCALE:-100} / 100 ))
  trap '[ -n "$w" ] && kill "$w" 2>/dev/null; exit 0' TERM
  while :; do
    usb_names l; now=()
    while IFS=$'\t' read -r k a; do [ -n "$k" ] && now[$k]=$a; done <<< "$l"
    if [ $first = 0 ]; then
      # the notice: one line "what happened<TAB>the devices" for those plugged in, one for those unplugged
      i=""; o=""
      for k in "${!now[@]}"; do [ -n "${was[$k]+x}" ] || i+="${i:+, }${now[$k]}"; done
      for k in "${!was[@]}"; do [ -n "${now[$k]+x}" ] || o+="${o:+, }${was[$k]}"; done
      a=""; [ -n "$i" ] && a="$L_USB_IN"$'\t'"$i"; [ -n "$o" ] && a+="${a:+$'\n'}$L_USB_OUT"$'\t'"$o"
      [ -n "$a" ] && { note=$a; nt=$EPOCHSECONDS; ev "USB in the session:${i:+ in $i}${o:+ out $o}"; }
    fi
    first=0; was=(); for k in "${!now[@]}"; do was[$k]=${now[$k]}; done
    # the notice lasts 6 s: then the window (if the button keeps it) has hidden it by itself
    if [ -n "$note" ] && (( EPOCHSECONDS - nt >= 6 )); then note=""; [ "$shown" = "1|$nt" ] && shown="1|"; fi
    btn=0; usb_sticks_mounted && btn=1
    # the window: closed by itself (the notice over) or pressed
    if [ -n "$w" ] && ! kill -0 "$w" 2>/dev/null; then
      wait "$w"; r=$?; w=""; [ $r != 0 ] && note=""
      if [ $r = 0 ] && [ "${shown%%|*}" = 1 ]; then
        out=$(sudo -n "$OTR/usb-eject.sh" 2>/dev/null); busy=""
        while read -r k a; do [ "$k" = BUSY ] && busy+="${busy:+, }$a"; done <<< "$out"
        if [ -n "$busy" ]; then note="$L_EJECT_BUSY"$'\t'"$(printf "$L_EJECT_BUSY_HINT" "$busy")"; else note=$L_EJECT_OK; fi
        nt=$EPOCHSECONDS; ev "USB sticks removed from the corner: ${out//$'\n'/, }"
        usb_sticks_mounted && btn=1 || btn=0
      fi
      shown=""
    fi
    a="$btn|${note:+$nt}"
    if [ "$a" != "$shown" ]; then
      [ -n "$w" ] && { kill "$w" 2>/dev/null; wait "$w" 2>/dev/null; w=""; }
      if [ $btn = 1 ] || [ -n "$note" ]; then
        OTR_UI_SCALE=${SCALE:-100} python3 "$OTR/ui.py" corner --above="$above" --small="$note" \
          --text="$([ $btn = 1 ] && printf '%s' "$L_EJECT")" >/dev/null 2>&1 & w=$!
      fi
      shown=$a
    fi
    sleep 1
  done; }
