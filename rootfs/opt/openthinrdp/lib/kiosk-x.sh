# The screen of the kiosk: the X server it starts, the monitors and their layout, the watcher beside the sign-in
# screen (monitors plugged in late, a sign-in screen drawn from what is no longer there, the notice of an update).
# Part of kiosk.sh (split by what each part does);
# sourced by kiosk.sh only, after its state (the variables at its top) and the other libraries.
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
x_key(){
  ( umask 077; { printf '\xff\xff\x00\x00\x00\x01\x30\x00\x12MIT-MAGIC-COOKIE-1\x00\x10'; head -c 16 /dev/urandom; } > "$XAUTHORITY.new" &&
    mv -f "$XAUTHORITY.new" "$XAUTHORITY" ) || x_fail "the key of X could not be written: ${XAUTHORITY%/*}"
  [ "$HOME/.Xauthority" -ef "$XAUTHORITY" ] || ln -sfn "$XAUTHORITY" "$HOME/.Xauthority" 2>/dev/null
  return 0; }
# The branch ignores SIGPIPE: the kiosk closes its end of the pipe once X is up, and a second signal of Xorg
# written then would have ended the branch, which alone sees Xorg end (a kiosk left without X, never started again).
# Xorg itself gets SIGPIPE back as it was. The kiosk to end is this shell ($BASHPID: also when it runs in a subshell).
# The boot picture lets go of the screen right before (screen-handover.sh): until then it stays on.
x_start(){ local me=$BASHPID
  sudo -n "$OTR/screen-handover.sh" release >/dev/null 2>&1
  exec {XFD}< <(
    trap '' PIPE
    trap 'echo up 2>/dev/null' USR1
    ( trap - PIPE; trap '' USR1 TTIN TTOU
      exec "$XORG" :0 vt1 -keeptty -background none -nolisten tcp -noreset -auth "$XAUTHORITY" >&2 ) &
    x=$!
    while wait $x; s=$?; [ $s -gt 128 ] && kill -0 $x 2>/dev/null; do :; done
    echo "the X server ended (code $s): the kiosk ends with it, and systemd starts both again" >&2
    kill -TERM "$me" 2>/dev/null ); }
# the end of the pipe is closed after the wait, whatever came (left open it would stay open in the kiosk and in every program
# it starts). X there: the boot picture ends, kept under X until the kiosk draws (screen-handover.sh).
x_wait(){ local i
  if read -r -t 15 -u "$XFD" _; then exec {XFD}<&-; x_handed; return 0; fi
  exec {XFD}<&-
  for ((i = 0; i < 120; i++)); do xset q >/dev/null 2>&1 && { x_handed; return 0; }; sleep 1; done
  x_fail "no X server after 2 minutes"; }
x_handed(){ sudo -n "$OTR/screen-handover.sh" quit >/dev/null 2>&1 & }
# X did not start: said on stderr (the journal) every time, in the events once per reason and boot, and a pause of
# 10 s before systemd starts the kiosk again (without the pause: a start a second, and an event each time, for as long as X fails)
x_fail(){ echo "$1" >&2
  if ! grep -qxF -- "$1" "$XFAIL" 2>/dev/null; then
    echo "$1" >> "$XFAIL"; ev "screen: $1; the kiosk tries again every 10 s (said once)"
  fi
  sleep 10; exit 1; }
# Beside the kiosk, nothing waits for them: Openbox (full screen, the keyboard to the window in front, notices above;
# it takes the windows already open when it comes; started again if it ever ends); no screen saver or power saving of
# X; NumLock on (FreeRDP sends its state to Windows when connecting); and the kiosk's own account allowed whatever key
# it has (a program root starts for it with an old ~/.Xauthority). The keyboard layout of the settings at once,
# and the one X really has then, for the status (report.sh KEYBOARD_X): kbd_set, a few milliseconds.
x_desktop(){
  hash openbox 2>/dev/null && { openbox_loop & }
  kbd_set
  { xset s off -dpms s noblank; numlockx on; xhost +si:localuser:"$(id -un)"; } >/dev/null 2>&1 &
}
# Openbox started again when it ends: after a second when it ran a while; when it ends within a minute of its start,
# after twice the wait of the time before, up to a minute (a broken Openbox is not started every second for good).
# When X itself is gone (the switch after an update ends it), Openbox ended with it: the loop ends, nothing to say.
openbox_loop(){ local t d=1 said=""
  while :; do
    t=$EPOCHSECONDS
    openbox --config-file "$OTR/openbox-rc.xml" >/dev/null 2>&1
    xset q >/dev/null 2>&1 || return 0
    if (( EPOCHSECONDS - t >= 60 )); then d=1
    else d=$(( d * 2 > 60 ? 60 : d * 2 ))
      [ -n "$said" ] || { said=1; ev "Openbox ended within a minute of its start: started again, after a longer wait each time (up to 60 s)"; }
    fi
    sleep "$d"
  done; }

# --- screen -------------------------------------------------------------------------------------------------
# DISPLAY_RESOLUTION on every monitor that offers it (native = its own); DISPLAY_SCALE for the screens of the device
# (ui.py: OTR_UI_SCALE; yad and the other GTK windows: GDK_DPI_SCALE), the web page (browser.sh) and the remote
# desktop (connect). Applied at the start and before every sign-in form when the settings or the monitors changed.
# What X says of the monitors (xrandr --current): asked once per look and kept in XRC while it lasts (look sets it,
# display_modes asks again after changing a mode); elsewhere asked every time.
xr(){ if [ -n "${XRCSET:-}" ]; then printf '%s\n' "$XRC"; else xrandr --current 2>/dev/null; fi; }
# xr_parse: the one reader of what xrandr says (xr), for everything that asks about the monitors (xr_scan, xr_conn,
# out_modes, out_pref, out_other):
#   XP_NAMES  the connected outputs in the order X lists them
#   XP_GEO    for each one that shows a picture: "X Y WIDTH HEIGHT"
#   XP_DARK   the ones connected without a picture ("connected (normal ...": no mode)
#   XP_MODES  for each output: its modes (WIDTHxHEIGHT), blank separated
#   XP_PREF   for each output: its preferred mode (the one with a + in the list)
#   XP_OTHER  1 = a connected output shows a mode that is not its preferred one (a * without a +)
xr_parse(){ local l cur="" conn=0 m re=' connected (primary )?([0-9]+)x([0-9]+)\+([0-9]+)\+([0-9]+)'
  XP_NAMES=(); XP_DARK=(); XP_OTHER=0; declare -gA XP_GEO=() XP_MODES=() XP_PREF=()
  while IFS= read -r l; do
    if [[ $l == [!\ ]* ]]; then
      cur=${l%% *}; conn=0
      if [[ $l == *' connected'* ]]; then
        conn=1; XP_NAMES+=("$cur")
        if [[ $l =~ $re ]]; then XP_GEO[$cur]="${BASH_REMATCH[4]} ${BASH_REMATCH[5]} ${BASH_REMATCH[2]} ${BASH_REMATCH[3]}"
        elif [[ $l =~ \ connected\ (primary\ )?\( ]]; then XP_DARK+=("$cur"); fi
      fi
    elif [ -n "$cur" ] && [ -n "${l//[[:space:]]/}" ]; then
      read -r m _ <<< "$l"; XP_MODES[$cur]+="${XP_MODES[$cur]:+ }$m"
      [[ $l == *+* ]] && [ -z "${XP_PREF[$cur]-}" ] && XP_PREF[$cur]=$m
      [ $conn = 1 ] && [[ $l == *\** && $l != *+* ]] && XP_OTHER=1
    fi
  done <<< "$(xr)"
  return 0; }
# xr_scan: the connected monitors, read by the shell (no awk and sort for each question):
#   XR_OUT    their names from left to right (a monitor without a picture counts at 0)
#   XR_DARK   the ones connected without a picture ("connected (normal ...": no mode)
#   XR_MAXW   the width of the widest one as it shows now (0: none shows)
#   XR_SIDE   1 = they show at different places from left to right (X starts them side by side, below)
#   XR_APART  1 = no two of them show the same place: each its own picture. X puts the monitors side by side at its
#             start when all have a preferred mode that fits (Xorg 21.1 xf86Crtc.c, xf86TargetRightOf), else it starts
#             them all at 0,0, the same picture on each (clone, xf86TargetPreferred/Fallback)
xr_scan(){ local n x y w i j t a b
  local -A xs=() ps=(); local -a pos=()
  XR_OUT=(); XR_DARK=(); XR_MAXW=0; XR_SIDE=0; XR_APART=0
  xr_parse; (( ${#XP_DARK[@]} )) && XR_DARK=("${XP_DARK[@]}")
  for n in "${XP_NAMES[@]}"; do
    if [ -n "${XP_GEO[$n]-}" ]; then
      read -r x y w _ <<< "${XP_GEO[$n]}"
      xs[$x]=1; ps[$x,$y]=1; (( w > XR_MAXW )) && XR_MAXW=$w
    else x=0; fi
    pos+=("$x $n")
  done
  # left to right, the same name order as sort -n for monitors at the same place
  for ((i = 1; i < ${#pos[@]}; i++)); do
    t=${pos[i]}; j=$i
    while (( j > 0 )); do
      a=${t%% *}; b=${pos[j-1]%% *}
      (( a < b )) || { (( a == b )) && [[ ${t#* } < ${pos[j-1]#* } ]]; } || break
      pos[j]=${pos[j-1]}; j=$((j - 1))
    done
    pos[j]=$t
  done
  for t in "${pos[@]}"; do XR_OUT+=("${t#* }"); done
  (( ${#xs[@]} > 1 )) && XR_SIDE=1
  (( ${#ps[@]} > 1 && ${#ps[@]} == ${#XR_OUT[@]} - ${#XR_DARK[@]} )) && XR_APART=1
  return 0; }
# the modes a monitor offers (WIDTHxHEIGHT, one per line)
out_modes(){ xr_parse; local m; for m in ${XP_MODES[$1]-}; do printf '%s\n' "$m"; done; }
# the preferred mode of a monitor, and whether a monitor shows another one than its preferred (other / native)
out_pref(){ xr_parse; printf '%s\n' "${XP_PREF[$1]-}"; }
out_other(){ xr_parse; if [ "$XP_OTHER" = 1 ]; then echo other; else echo native; fi; }
# monitors side by side stay side by side, in the same order; one without the mode keeps its own resolution
display_modes(){ local res o prev="" side
  cfgv res DISPLAY_RESOLUTION; [ -n "$res" ] || res=native
  xr_scan; side=$XR_SIDE
  for o in "${XR_OUT[@]}"; do
    if [ "$res" != native ] && out_modes "$o" | grep -qxF -- "$res"; then xrandr --output "$o" --mode "$res" 2>/dev/null
    else
      [ "$res" != native ] && ev "screen $o has no $res mode: its own resolution kept"
      xrandr --output "$o" --auto 2>/dev/null
    fi
    [ "$side" = 1 ] && [ -n "$prev" ] && xrandr --output "$o" --right-of "$prev" 2>/dev/null
    prev=$o
  done
  [ -z "${XRCSET:-}" ] || XRC=$(xrandr --current 2>/dev/null)
  return 0; }
# The screens by number: their place among the connected outputs as X lists them (the order of the connectors:
# the same after a restart, whatever their place on the desk). One line each: NAME, and X Y W H when it shows a picture.
xr_conn(){ local n x y w h
  xr_parse
  for n in "${XP_NAMES[@]}"; do
    if [ -n "${XP_GEO[$n]-}" ]; then read -r x y w h <<< "${XP_GEO[$n]}"; printf '%s %s %s %s %s\n' "$n" "$x" "$y" "$w" "$h"
    else printf '%s\n' "$n"; fi
  done; }
# DISPLAY_ORDER (the numbers from left to right: 2,1) and DISPLAY_PRIMARY (the number of the main screen: Windows puts
# its taskbar there; FreeRDP takes the primary output of X). The screens not in the order follow on the right in their
# own order; one without a picture is left out. Without an order, monitors side by side go in the order of the
# connectors (as X starts them), monitors showing the same picture stay so. DLAY: what was set before (back to auto =
# laid out once more as X would).
display_layout(){ local ord pri o n l prev=""; local -a c=() lit=() row=() args=()
  cfgv ord DISPLAY_ORDER; cfgv pri DISPLAY_PRIMARY; [ "$pri" = auto ] && pri=""
  [[ $pri =~ ^[1-8]?$ ]] || pri=""      # only a number is an index of the connectors (never a text that bash would calculate)
  [ -n "$ord$pri${DLAY:-}" ] || return 0
  DLAY=$ord$pri
  while IFS= read -r l; do [ -n "$l" ] || continue; c+=("${l%% *}"); [[ $l == *' '* ]] && lit+=("${l%% *}"); done <<< "$(xr_conn)"
  (( ${#c[@]} > 1 )) || return 0
  xr_scan
  if [ -n "$ord" ] || [ "$XR_SIDE" = 1 ]; then
    for n in ${ord//,/ } $(seq ${#c[@]}); do
      [[ $n =~ ^[1-9]$ ]] || continue
      o=${c[n-1]:-}; [ -n "$o" ] || continue
      [[ " ${lit[*]} " == *" $o "* ]] && [[ " ${row[*]} " != *" $o "* ]] && row+=("$o")
    done
    for o in "${row[@]}"; do
      if [ -z "$prev" ]; then args+=(--output "$o" --pos 0x0); else args+=(--output "$o" --right-of "$prev"); fi
      prev=$o
    done
  fi
  if [ -n "$pri" ] && [ -n "${c[pri-1]:-}" ]; then args+=(--output "${c[pri-1]}" --primary); else args+=(--noprimary); fi
  xrandr "${args[@]}" 2>/dev/null || ev "screens: xrandr refused the order ${ord:-auto}, main screen ${pri:-auto}"
  [ -z "${XRCSET:-}" ] || XRC=$(xrandr --current 2>/dev/null)
  [ -z "$ord$pri" ] || ev "screens: from left to right ${row[*]:-as they are}, main screen ${pri:-auto}${pri:+ (${c[pri-1]:-not connected})}"
  return 0; }
# SCALE: DISPLAY_SCALE, or auto: 200 on a monitor 3200 pixels wide and more (4K), else 100 (needs xr_scan)
display_scale(){ local s; cfgv s DISPLAY_SCALE
  case "$s" in 100|125|150|175|200) SCALE=$s ;; *) if (( XR_MAXW >= 3200 )); then SCALE=200; else SCALE=100; fi ;; esac; }
# DISPLAY_MAX_BPC: the most bits per colour on the cable of each monitor, where the driver has the setting (max bpc:
# amdgpu, i915...), within what it allows; only when it differs. auto, the default, touches nothing: a change sets the
# mode again and the monitor loses the picture for a moment, at every start (asking 8 of every monitor leaves it
# black until the sign-in screen). 8 is for the adapters and monitors that show nothing with more; the remote
# desktop never sends more than 8 anyway
display_bpc(){ local want l o="" cur="" v tab=$'\t'
  cfgv want DISPLAY_MAX_BPC
  case "$want" in 8|10|12|16) ;; *) return 0 ;; esac
  # an output at the start of a line, its properties one tab in, the values of a property two tabs in (range: (8, 16))
  while IFS= read -r l; do
    if [[ $l == [![:space:]]* ]]; then o=""; cur=""; [[ $l == *' connected'* ]] && o=${l%% *}; continue; fi
    [ -n "$o" ] || continue
    if [[ $l =~ ^${tab}max\ bpc:\ ([0-9]+) ]]; then cur=${BASH_REMATCH[1]}
    elif [[ $l == "$tab"[![:space:]]* ]]; then cur=""
    elif [ -n "$cur" ] && [[ $l =~ range:\ \(([0-9]+),\ *([0-9]+)\) ]]; then
      v=$want; (( v > BASH_REMATCH[2] )) && v=${BASH_REMATCH[2]}; (( v < BASH_REMATCH[1] )) && v=${BASH_REMATCH[1]}
      [ "$v" = "$cur" ] || { xrandr --output "$o" --set "max bpc" "$v" 2>/dev/null && ev "screen $o: $v bits per colour (was $cur)"; }
      cur=""
    fi
  done <<< "$(xrandr --current --prop 2>/dev/null)"
  return 0; }
display_apply(){ local res dsc bpc sig ord pri
  cfgv res DISPLAY_RESOLUTION; [ -n "$res" ] || res=native; cfgv dsc DISPLAY_SCALE; cfgv bpc DISPLAY_MAX_BPC
  cfgv ord DISPLAY_ORDER; cfgv pri DISPLAY_PRIMARY
  xr_scan; sig="$res|$dsc|$bpc|$ord|$pri|${XR_OUT[*]}|$XR_MAXW"
  [ "$sig" = "$DISP" ] && return 0
  DISP=$sig
  display_bpc
  # the native resolution is what X starts with: nothing to change until another one is chosen
  if [ "$res" != native ] || [ "$DRES" != native ]; then display_modes; DRES=$res; xr_scan; fi
  display_layout; xr_scan
  display_scale
  printf -v GDK_DPI_SCALE '%d.%02d' $((SCALE / 100)) $((SCALE % 100))
  export OTR_UI_SCALE=$SCALE GDK_DPI_SCALE
  { [ "$res" != native ] || [ "$SCALE" != 100 ]; } && ev "screen: resolution $res, scale $SCALE% ($XR_MAXW pixels wide)"
  return 0; }

# Background: the boot splash is always the image's own; from here on the background picture of the site
# (management folder, otherwise the image's). Plymouth quits leaving its picture until X draws: no black gap. The
# image's own picture is drawn where and as large as the boot splash has it (at most 40% of the width, in the middle),
# so the change from one to the other cannot be seen; a picture of the site as it is.
# On a scaled screen the picture grows with it: a copy made once per picture and scale, in the kiosk's own folder,
# written whole under another name first (under a fixed name in /tmp, two writers at once could leave half
# a picture there).
background(){ local s=$SPLASH t top bot fit=""
  if [ "${SPLASH%/*}" = "$OTR/branding" ]; then fit=40
  elif [ "$SCALE" != 100 ] && [ -f "$SPLASH" ]; then
    s=$OTR_KRUN/splash-$SCALE${SPLASH//\//_}
    if ! { [ -s "$s" ] && [ "$s" -nt "$SPLASH" ]; }; then
      t=$s.$BASHPID
      if python3 - "$SPLASH" "$t" "$SCALE" <<'PY' 2>/dev/null
import sys, gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); k = int(sys.argv[3]) / 100
p.scale_simple(int(p.get_width() * k), int(p.get_height() * k), GdkPixbuf.InterpType.HYPER).savev(sys.argv[2], 'png', [], [])
PY
      then mv -f "$t" "$s"; else rm -f "$t"; s=$SPLASH; fi
    fi
  fi
  cfgv top BG_TOP; cfgv bot BG_BOTTOM
  python3 "$OTR/background.py" "$top" "$bot" "$s" $fit 2>>"$OTR_KRUN/background.log"; }
# title, logo and background, read again before every form: a logo or background picture of the management folder
# (branding.sh) and new colors show up without restarting the kiosk; the screen settings too
look(){
  local now t="" top bot XRCSET=1 XRC
  XRC=$(xrandr --current 2>/dev/null)
  # the first time, what the monitors show: X starts each on its preferred mode (+ in the list), a mode in use (*) that
  # is not the preferred one was set before (a kiosk started again in the same X session) and is put back when native
  # is chosen
  [ -n "$DRES" ] || DRES=$(out_other)
  display_apply
  cfgv TITLE TITLE; LOGO=$(otr_logo); IMG=(); [ -f "$LOGO" ] && IMG=(--image="$LOGO")
  SPLASH=$(otr_splash)
  t=$(stat -c %Y "$SPLASH" 2>/dev/null); cfgv top BG_TOP; cfgv bot BG_BOTTOM
  now="$SPLASH $t $top $bot $SCALE $XR_MAXW"
  # the background drawn beside the kiosk: nothing waits for it
  [ "$now" = "$LOOK" ] || { LOOK=$now; background & }
  kiosk_state; }
# what the watcher needs of the kiosk (it runs beside it, with its own copy of the variables): the scale of the
# screens, whether the screens of ui.py work, the language
kiosk_state(){ local l; cfgv l LANGUAGE
  printf '%s %s %s\n' "$SCALE" "$GREETER" "${l:-en}" > "$KSTATE.new" 2>/dev/null && mv -f "$KSTATE.new" "$KSTATE"; }

# --- the watcher beside the kiosk: the monitors, a sign-in screen out of date, the notice of an update --------------
# what the sign-in screen is drawn from, besides the settings the kiosk reads: the pictures of the management folder,
# the settings files (central-apply.sh writes them only when something changes: a default user that came after the
# form was drawn), a newer version for a managed device (the band above the form says it). The sign-in loop writes it to FORMSIG before it reads the settings; the watcher compares with it (a copy of its own would miss the files written while the kiosk is busy and see the kiosk's own saves as news)
# Always 0: stat ends with 1 when one of the files is missing (no update offered, no logos, no site.conf: the usual
# case), and the sign-in loop, which writes the signature only on success, would never write it, and nothing would be drawn again
form_sig(){ stat -c '%n %i %s %Y' "$OTR_LIB"/branding/*.png "$OTR_CONF" "$OTR_SITE" /run/openthinrdp-newer 2>/dev/null; return 0; }
# Closes the sign-in form of this account (its window class), whatever it shows
form_kill(){ pkill -u "$UID" -f -- '--class=OtrLogin' 2>/dev/null; }
# The sign-in screen closed, so the sign-in loop draws it again: never under somebody typing, only after 10 s
# without input (1 = not now, try again); nothing to do during a session (the next screen is drawn after it)
form_close(){ local idle
  [ -f "$INSESSION" ] && return 0
  idle=$(xprintidle 2>/dev/null) || idle=60000
  [[ $idle =~ ^[0-9]+$ ]] && [ "$idle" -ge 10000 ] || return 1
  form_kill
  return 0; }
# Every 2 s:
# - Screen always on. A monitor that powers on or wakes up AFTER X (slow HDMI, monitor off at boot) leaves X without
#   a picture on it and the screen black for good: such a monitor is enabled, the background and the sign-in screen
#   drawn again. Said once when it happens; while it stays dark tried again every minute, quietly (trying every 2 s would put an event each time in the log and close the screen under somebody typing).
# Every 5 s:
# - The sign-in screen drawn from what is no longer there (form_sig): drawn again, not under somebody typing.
# - Software update installing: a small notice in the top right corner while it lasts, so nobody switches the device
#   off in the middle (the Shut down button waits for it anyway). Not during a connection or a session (it would cover
#   it), not while the full screen power-off notice shows the same progress, and only with the screens of ui.py.
watch_screen(){ local o sc=100 gr=0 lg="" lang="" was="" dark n tdark=0 t5=0 redraw="" y="" sig drawn XRCSET=1 XRC
  trap '' PIPE
  cfg_unload     # the files, not the copy of the kiosk at the time of the fork
  while nap 2; do
    { read -r sc gr lg; } 2>/dev/null < "$KSTATE"
    [ -n "$lg" ] && [ "$lg" != "$lang" ] && { lang=$lg; otr_lang; }
    XRC=$(xrandr --current 2>/dev/null); xr_scan; dark=${XR_DARK[*]}
    if [ -n "$dark" ] && { [ "$dark" != "$was" ] || (( EPOCHSECONDS - tdark >= 60 )); }; then
      [ "$dark" != "$was" ] && ev "monitor connected without picture ($dark): enabled"
      tdark=$EPOCHSECONDS; n=${#XR_DARK[@]}
      # --current does not probe the monitor (no flicker); --auto gives the dark one its mode, display_modes the
      # resolution of the settings and the order side by side
      # only the dark outputs get their mode (xrandr --auto without --output touches every monitor); the resolution and the
      # layout again only when the set of dark outputs is new (not every minute for a monitor that stays dark)
      for o in "${XR_DARK[@]}"; do xrandr --output "$o" --auto 2>/dev/null; done
      if [ "$dark" != "$was" ]; then display_modes; display_layout; display_bpc; fi; sleep 1
      xset s off -dpms s noblank 2>/dev/null
      XRC=$(xrandr --current 2>/dev/null); xr_scan
      if (( ${#XR_DARK[@]} < n )); then
        SCALE=$sc; SPLASH=$(otr_splash); background
        redraw=1     # the form was drawn for the screens of before
      fi
      dark=${XR_DARK[*]}
    fi
    was=$dark
    (( EPOCHSECONDS - t5 >= 5 )) || continue
    t5=$EPOCHSECONDS
    [ -n "$redraw" ] && form_close && redraw=""
    if [ -f "$FORMSIG" ]; then
      sig=$(form_sig); drawn=$(<"$FORMSIG")
      [ "$sig" = "$drawn" ] || form_close
    fi
    if [ "$gr" = 1 ] && [ ! -f "$INSESSION" ] && [ ! -f "$OTR_KRUN/openthinrdp-poweroff-pending" ] && updating; then
      if [ -z "$y" ] || ! kill -0 "$y" 2>/dev/null; then
        OTR_UI_SCALE=$sc python3 "$OTR/ui.py" toast --text="$L_UPDATE_RUNNING (%p%)" >/dev/null 2>&1 & y=$!
      fi
    elif [ -n "$y" ]; then kill "$y" 2>/dev/null; y=""; fi
  done; }

# Pointer on the kiosk screens: hidden while the mouse is still, back as soon as it moves (unclutter-xfixes). Not in
# the remote desktop, where Windows draws its own pointer: stopped as soon as the desktop window is on screen.
# (This account's own only: a pgrep or pkill without -u looks at every account of the device)
pointer_idle_hide(){
  command -v unclutter >/dev/null || return 0
  pgrep -u "$UID" -x unclutter >/dev/null || { unclutter --timeout 2 --jitter 3 --start-hidden --hide-on-touch >/dev/null 2>&1 & }
  return 0; }
pointer_show(){ pkill -u "$UID" -x unclutter 2>/dev/null; return 0; }
