#!/bin/bash
# OpenThinRDP kiosk: login form, RDP session through the broker, reconnection, settings dialog.
# openthinrdp-session.service runs this file, and this file starts the X server: systemd -> kiosk.sh -> Xorg (no xinit or startx
# in between). Openbox, the window manager,
# starts beside the kiosk once X is there, and nothing waits for it. The screen and the keyboard are set here.
#
# The file: the state of the kiosk in one block, then its functions by subject (X, the screens of ui.py, the
# monitors, FreeRDP, a connection, a session, help and diagnostics, the settings, updates and the first start, the kiosk
# page, power, the keyboard, the sign-in loop), main at the end. Sourced (the tests do), it only defines them.
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/usb.sh
. /opt/openthinrdp/lib/netif.sh

# --- the state of the kiosk --------------------------------------------------------------------------------------
export DISPLAY=:0 PYTHONNOUSERSITE=1 XAUTHORITY=${XDG_RUNTIME_DIR:-/run/user/$UID}/Xauthority
XORG=/usr/lib/xorg/Xorg
# The files of this kiosk are in its own folder, made by root at boot ($OTR_KRUN, lib/common.sh), never under a fixed
# name in /tmp, where another account could have put a file or a link of its own first
XFAIL=$OTR_KRUN/kiosk.xfail           # why X did not start: said once per reason and boot (x_fail)
KSTATE=$OTR_KRUN/kiosk.state          # "scale screens language" of the kiosk, for its watcher (watch_screen)
FORMSIG=$OTR_KRUN/kiosk.formsig       # what the sign-in screen showing now was drawn from (form_sig)
# INSESSION is removed at every start of the kiosk (main): one stopped in a session (kiosk-after-session.sh starts the
# screen again when a new connection begins, Xorg may crash) left it, and the watcher left the next screens alone
INSESSION=$OTR_KRUN/kiosk.insession   # a connection or a session under way: the watcher leaves the screen alone
KEXP=$OTR_KRUN/kiosk.expired          # the kiosk page: nobody touched the sign-in screen in time
RECLAIMED=$OTR_KRUN/kiosk.reclaimed   # USB devices given back to their Linux driver while the kiosk runs (usb_reclaim)
FRCAPS_F=$HOME/.cache/openthinrdp/freerdp   # what this FreeRDP can do (frdp_caps)
SHELLSEEN=$HOME/.openthinrdp-shell-seen     # the VMs that tell when the user's desktop is ready (shell_known)
# ui returns this when no screen of ui.py can open (GREETER=0, or ui.py failed): never a choice of the user
UI_NONE=125
GREETER=0      # 1 = the screens of ui.py (GTK); 0 = only the emergency sign-in form of yad
UI_LAST=""     # the last message that could not be shown (GREETER=0): the emergency form shows it
NAPFD=""       # a pipe nobody writes to: read -t on it is a sleep without a program (nap)
SCALE=100; DISP=""; DRES=""; DLAY=""; LOOK=""          # the screens (look)
TITLE=""; LOGO=""; SPLASH=""; IMG=()           # title, logo and background of the site (look)
HOSTN=""; SETUP_KIND=""; DEF=""                # the name of the device, the kind of setup, the default user (settings_load)
KBSET=""; KBNOW=""                             # the keyboard layout X has from the kiosk, and the one of the settings (kbd_set)
AUTO=1         # the first sign-in screen may sign in with the password remembered (remember.sh)
CONN=""        # the computer chosen on the sign-in screen when there are several (CONNECTIONS); empty = BROKER
NEXTU=""       # the user name the next sign-in screen shows (after a session that ended: the same person)
KSTOPPED=0     # 1 = somebody used the form: no countdown to the kiosk page until we go back to the page
KPID=""        # the countdown or the idle wait of the kiosk page (kiosk_countdown, kiosk_idle)
KDELAY=0       # the kiosk page closed at once last time: the seconds without input before it opens again
PIN_UNTIL=0; PIN_TYPED=""                      # the PIN of the settings, typed less than 2 minutes ago (pin_ok)
RDPSCAN=""; RDPSCAN_T=0                        # the computers with Remote Desktop found on this network, and when
SAVE_MSG=""    # what save-config.sh said (save_keys)
# what the last session or attempt ended with (session), for the messages of the sign-in loop
LAST_ERR=""; LAST_EC=""; LAST_EC1=0; DIAG=""; CRED_MSG=""; STOP_MSG=""; SESS_SECS=0
# A sign-in with a PIN or a badge (lib/kiosk-signin.sh): sign_in_loop sets it, connect and session read it
#   SIGNIN_UI     what the sign-in screen asks: "" (the password, as always), pin, badge, badge-pin
#   SIGNIN_FIXED  1 = the desktop of the station: the user is DEFAULT_USER, shown and not changed
#   SIGNIN_KIND   the credential of the person found: cert (the key in the TPM, a smart card sign-in) or password
#   SIGNIN_ID     the person (the manager's id), for the events
SIGNIN_UI=""; SIGNIN_FIXED=0; SIGNIN_KIND=""; SIGNIN_ID=""; SIGNIN_IDLE_T=0
SIGNIN_DIR=$OTR_ETC/signin                     # the people enrolled on this device (signin-key.sh)
SIGNIN_TPM=/dev/tpmrm0                         # the TPM their keys are in
SIGNIN_KRB=/usr/lib/openthinrdp/krb5           # the Kerberos of a sign-in with a certificate (openthinrdp-krb5)
BADGE_TAP=$OTR_KRUN/badge.tap                  # the number of the badge shown last (lib/badge.py)
BADGE_NEXT=$OTR_KRUN/badge.next                # a badge shown during a session: it signs in next
BADGE_PID=""; BADGE_IDS=""                     # lib/badge.py running, and the readers it was given
# The parts of the kiosk, by what they do. Functions only: the order does not
# matter, every one of them runs from main below.
. /opt/openthinrdp/lib/kiosk-x.sh
. /opt/openthinrdp/lib/kiosk-rdp.sh
. /opt/openthinrdp/lib/kiosk-connect.sh
. /opt/openthinrdp/lib/kiosk-session.sh
. /opt/openthinrdp/lib/kiosk-usb.sh
. /opt/openthinrdp/lib/kiosk-settings.sh
. /opt/openthinrdp/lib/kiosk-update.sh
. /opt/openthinrdp/lib/kiosk-signin.sh

# --- the screens of ui.py, and what they need --------------------------------------------------------------------
# ui MODE ARGS...: the screens of ui.py (sign-in, messages, progress) with the colors and pictures of the site.
# UI_NONE when no screen can open: GREETER=0 (then nothing is started; a message is kept for the emergency form in
# UI_LAST), or ui.py failed (125: an error, see ui.py; 2: its arguments; 126/127: Python missing). Every caller tells
# UI_NONE from a choice: never read as Cancel or No.
ui(){ local m=$1 rc lang top bot a h="" t=""; shift
  if [ "$GREETER" != 1 ]; then
    if [ "$m" = message ]; then
      for a in "$@"; do case "$a" in --heading=*) h=${a#--heading=} ;; --text=*) t=${a#--text=} ;; esac; done
      [ -n "$h$t" ] && UI_LAST="$h${h:+${t:+ - }}$t"
    fi
    return $UI_NONE
  fi
  cfgv lang LANGUAGE; cfgv top BG_TOP; cfgv bot BG_BOTTOM
  python3 "$OTR/ui.py" "$m" --title="$TITLE" --lang="$lang" --top="$top" --bottom="$bot" \
    --splash="$SPLASH" --logo="$LOGO" "$@" 2>/dev/null
  rc=$?
  case $rc in 2|125|126|127) ev "screen $m of ui.py failed (code $rc)"; return $UI_NONE ;; esac
  return $rc; }
# plain text for ui.py: no Pango tags (as sed 's/<[^>]*>//g' did, without starting it)
plain(){ local s=$1 o="" re='^([^<]*)<[^>]*>(.*)$'
  while [[ $s =~ $re ]]; do o+=${BASH_REMATCH[1]}; s=${BASH_REMATCH[2]}; done
  printf '%s' "$o$s"; }
# text for the markup of yad: & < > as entities
# The replacements quoted: since bash 5.2 (patsub_replacement, on by default) an unquoted & in the replacement stands for
# the text found, and "<" became "<lt;"
markup(){ local s=${1//&/"&amp;"}; s=${s//</"&lt;"}; printf '%s' "${s//>/"&gt;"}"; }
# a size in pixels for a window of yad at the scale of the screens
pxs(){ echo $(( $1 * SCALE / 100 )); }
# the small line under a message: the device, its address, the time
footer(){ host_read; printf "$L_HOST_FOOTER" "$HOSTN" "$(ipv4)" "$(date '+%d/%m %H:%M')"; }
# the name of the device, as hostname prints it, without starting it
host_read(){ HOSTN=""; { IFS= read -r HOSTN; } 2>/dev/null < /proc/sys/kernel/hostname; return 0; }
# nap SECONDS: a pause without a program (read with a timeout on a pipe nobody writes to); sleep without the pipe
nap(){ if [ -n "$NAPFD" ]; then read -r -t "$1" -u "$NAPFD" _ 2>/dev/null; else sleep "$1"; fi; return 0; }
# The settings as they are now, read once into memory (cfg_load, lib/common.sh) with what the kiosk derives from them.
# Before every sign-in screen, at every connection attempt, after every save: the kiosk reads the files once here, not
# for each of the dozens of values asked before each screen
settings_load(){ cfg_load; SETUP_KIND=$(setup_kind); cfgv DEF DEFAULT_USER; host_read; }
# save_keys KEY=value...: saved through save-config.sh (with --heal, as root, which checks the PIN), its answer in
# SAVE_MSG; then the settings read again. The values pass through a file of the kiosk's own folder ($OTR_KRUN, mode
# 700), deleted at once: never /tmp, the passwords and the PIN are among them.
save_keys(){ local t rc
  t=$(mktemp "$OTR_KRUN/kiosk.save.XXXXXX" 2>/dev/null) || { SAVE_MSG="no room to write the settings"; return 1; }
  printf '%s\n' "$@" > "$t"
  SAVE_MSG=$(sudo -n "$OTR/save-config.sh" "$t" --heal 2>&1); rc=$?
  rm -f "$t"
  settings_load
  return $rc; }

# --- the sign-in loop -----------------------------------------------------------------------------------------------
# what the sign-in screen of ui.py returns: 10 sign in, 3 settings, 4 diagnostics, 5 shut down, 6 restart, 7 the web
# button, 8 the network, 9 the screens; 143 = closed by the kiosk (the watcher, the countdown of the kiosk
# page). Anything else is a screen that failed: the emergency form of yad from then on (any
# code taken as a retry would go round the loop again, a new screen every second)
login_code_ok(){ case "$1" in 3|4|5|6|7|8|9|10|11|143) return 0 ;; *) return 1 ;; esac; }
# Steps of the sign-in loop (sign_in_loop): one job each, sharing the variables of the loop. Answer 1 = draw the
# sign-in screen again.
# The sign-in screen of ui.py, or the emergency form: what it shows and what it answers (OUT, rc)
sign_in_screen(){
  cfgv WEB WEB_BUTTON; WEBL=""
  case "$WEB" in app|browser) cfgv WEBL WEB_LABEL ;; kiosk) WEBL=$L_KIOSK ;; esac
  KTXT=""; KPID=""; rm -f "$KEXP"
  cfgv k BROKER; [ -z "$k" ] && KTXT="\n<small>$L_NO_BROKER</small>"
  live_unsaved && KTXT="$KTXT\n<small>$L_LIVE_UNSAVED</small>"
  # a newer release is out and this stick cannot update itself: written again with the Assistant (auto-update.sh)
  if [ -s /run/openthinrdp-live-old ]; then read -r k t < /run/openthinrdp-live-old; printf -v k "$L_LIVE_OLD" "$k" "$t"; KTXT="$KTXT\n<small>$k</small>"; fi
  if [ "$WEB" = kiosk ]; then
    cfgv k KIOSK_URL
    if [ -z "$k" ]; then KTXT="\n<small>$L_K_NOPAGE</small>"
    elif [ $KSTOPPED -eq 0 ] && [ "$KDELAY" -gt 0 ]; then kiosk_idle "$KDELAY" & KPID=$!
    elif [ $KSTOPPED -eq 0 ]; then KTXT="\n<small>$L_K_COUNTDOWN</small>"; kiosk_countdown & KPID=$!
    elif hash xprintidle 2>/dev/null; then KTXT="\n<small>$L_K_IDLE</small>"; kiosk_idle & KPID=$!
    fi
  fi
  # IP only if already there: the form does not wait for it (it is always shown in the settings dialog)
  IPNOW=$(ipv4)
  # how long the device took from power on to its first sign-in screen (once per start; the folder is new at every
  # start). Only within 10 minutes of power on: a kiosk restarted later (an update from a version without the mark)
  # would measure how long the device has been on
  [ -e "$OTR_KRUN/kiosk.bootready" ] || { : > "$OTR_KRUN/kiosk.bootready"; read -r up _ < /proc/uptime; up=${up%%.*}
    [ "$up" -lt 600 ] && ev "sign-in screen ready $up s after power on"; }
  # A PIN or a badge instead of the password (kiosk-signin.sh): what the screen asks, the user of the station fixed,
  # the badge readers taken; a badge shown during the last session signs in now (BADGE_NEXT)
  signin_ui; badge_watch
  # SIGNIN_PASSWORD: the Windows password too, asked with the link of the screen for one sign-in (back the same way)
  OTHERL=""
  if [ -n "$SIGNIN_UI" ]; then
    cfgv k SIGNIN_PASSWORD
    if [ "$k" != on ]; then PWASK=0
    elif [ "$PWASK" = 1 ]; then SIGNIN_UI=""; SIGNIN_FIXED=0; OTHERL=$L_SPIN_INSTEAD
    else OTHERL=$L_SPASSWORD_INSTEAD; fi
  fi
  PWL=$L_PASSWORD; SIGNOPT=()
  if [ -n "$SIGNIN_UI" ]; then
    PWL=$L_SPIN; SIGNOPT=(--signin="$SIGNIN_UI" --t-badge="$L_SBADGE_SHOW" --t-badgepin="$L_SBADGE_THEN_PIN" --badge-file="$BADGE_TAP")
    [ -s "$BADGE_NEXT" ] && mv -f "$BADGE_NEXT" "$BADGE_TAP"
    [ "$SIGNIN_FIXED" = 1 ] && { SIGNOPT+=(--user-fixed); NEXTU=$DEF; }
  fi
  [ -n "$OTHERL" ] && SIGNOPT+=(--t-other="$OTHERL")
  # the password remembered: the first sign-in screen after the start signs in by itself (once: after a session or a
  # failure the screen is shown as always). sudo only when the setting is on: remember.sh gives nothing otherwise,
  # and sudo costs a start of its own. Never with a PIN or a badge: the person in front of the device says who it is
  AUTOL=""; [ "$AUTO" = 1 ] && { AUTO=0; cfgv k REMEMBER_PASSWORD; [ "$k" = on ] && [ -z "$SIGNIN_UI" ] && AUTOL=$(sudo -n "$OTR/remember.sh" get 2>/dev/null); }
  if [ -n "$AUTOL" ]; then
    # the form of the sign-in screen: "user|password|" (the last | keeps a password that ends in |)
    OUT="${AUTOL%%$'\t'*}|${AUTOL#*$'\t'}|"; rc=10; ev "automatic sign-in of ${AUTOL%%$'\t'*} (password remembered)"
  elif [ "$GREETER" = 1 ]; then
    printf -v NOTE '%b' "$KTXT"; NOTE=$(plain "$NOTE"); t=""
    while IFS= read -r l; do [ -n "$l" ] && t+="${t:+$'\n'}$l"; done <<< "$NOTE"; NOTE=$t
    OUT=$(ui login --class=OtrLogin --heading="$L_LOGIN_HEADING" \
          --info="$HOSTN${IPNOW:+  ·  $IPNOW}" --note="$NOTE" --user="${NEXTU:-$DEF}" \
          --web="$WEBL" --t-user="$L_USER" --t-password="$PWL" "${SIGNOPT[@]}" \
          --t-signin="$L_SIGNIN" --t-shutdown="$L_SHUTDOWN" --t-restart="$L_RESTART" --t-settings="$L_SETTINGS" \
          --t-diag="$L_DIAG" --t-power="$L_POWER" --t-baduser="$L_SIGNIN_BAD_USER" --t-hosterror="$L_SIGNIN_HOST_ERROR" --t-show="$L_WP_SHOW" --hosts="$(conn_hosts)" --host="$CONN" \
          --t-screens="$(screens_offered && printf '%s' "$L_SCREENS")" \
          --t-net="$L_NET_CABLE|$L_F_WIFI|$L_NET_NONE|$L_NET_NOIP")
    rc=$?
    if ! login_code_ok $rc; then
      kiosk_timer_stop; GREETER=0; kiosk_state
      ev "sign-in screen of ui.py failed (code $rc): the emergency sign-in form from now on"; return 1
    fi
  else
    # The emergency form (no screens of ui.py: GTK for Python missing, or ui.py failed): sign in, the web button,
    # shut down; the last message that could not be shown above it. Enter in the password field presses the LAST
    # button: Sign in goes last with the highest code
    WEBBTN=(); [ -n "$WEBL" ] && WEBBTN=(--button="$WEBL:7")
    OUT=$(yad --form "${IMG[@]}" --class=OtrLogin --title="$TITLE" \
          --text="<b>$(markup "$L_LOGIN_HEADING")</b>   [ $(markup "$HOSTN")${IPNOW:+  -  $(printf "$L_IP_SHOWN" "$IPNOW")} ]$KTXT${UI_LAST:+\n\n$(markup "$UI_LAST")}" \
          --separator="|" --field="$L_USER" --field="$PWL:H" --focus-field=2 --width="$(pxs 430)" --center \
          --button="$L_SHUTDOWN:5" "${WEBBTN[@]}" --button="$L_SIGNIN:10" "${NEXTU:-$DEF}" "" 2>/dev/null)
    rc=$?; UI_LAST=""
    [ $rc = 127 ] && { kiosk_timer_stop; ev "no sign-in form can open (neither ui.py nor yad): trying again in 30 s"; sleep 30; return 1; }
  fi
  return 0
}
# What the screen answered (rc): the kiosk page, power, settings, network, diagnostics, screens, web, the link of
# SIGNIN_PASSWORD. 0 = go on with the sign-in
sign_in_action(){
  # kiosk: nobody touched anything -> page; otherwise the form stays without countdown
  NEXTU=""
  if kiosk_timer_stop; then
    if [ -f "$KEXP" ]; then rm -f "$KEXP"; KSTOPPED=0; kiosk_page; return 1; fi
    # stopped only when a button closed the form: closed by the watcher (late monitor) = draw it again
    case $rc in 0|3|4|5|6|7|8|9|10|11) [ $KSTOPPED -eq 0 ] && ev "kiosk page: start stopped by the user"; KSTOPPED=1 ;; *) return 1 ;; esac
  fi
  # the power menu of the sign-in screen is already a deliberate choice: no second question (neither on the
  # emergency form)
  [ $rc -eq 6 ] && power_off "Restart button" reboot
  [ $rc -eq 5 ] && power_off "Shut down button"
  [ $rc -eq 3 ] && { settings_dialog; return 1; }
  # the network on the sign-in screen pressed: the Wi-Fi page, behind the PIN of the settings
  [ $rc -eq 8 ] && { pin_ok && wifi_page; PIN_UNTIL=0; PIN_TYPED=""; return 1; }
  [ $rc -eq 4 ] && { diag_dialog; return 1; }
  [ $rc -eq 9 ] && { screens_page; return 1; }
  if [ $rc -eq 7 ]; then
    [ "$WEB" = kiosk ] && { KSTOPPED=0; kiosk_page; return 1; }
    "$OTR/browser.sh"; return 1
  fi
  # the link of SIGNIN_PASSWORD: the screen again, with the Windows password (said in the access log) or back to the PIN
  if [ $rc -eq 11 ]; then
    PWASK=$((1 - PWASK))
    [ "$PWASK" = 1 ] && ev "sign-in with a PIN or a badge: the Windows password asked instead on the screen (SIGNIN_PASSWORD)"
    return 1
  fi
  { [ $rc -eq 10 ] || [ $rc -eq 0 ]; } || { sleep 1; return 1; }
  return 0
}
# Who signs in: the user, the password or the PIN/badge, the computer chosen
sign_in_who(){
  notice_band_stop
  U=${OUT%%|*}; P=${OUT#*|}; P=${P%|}
  # the password asked instead is for this sign-in only: the next screen asks for the PIN or the badge again
  PWASK=0
  # the computer chosen on the sign-in screen (several computers), else the main one
  CONN=""; if [ -f "$OTR_KRUN/kiosk.host" ]; then { IFS= read -r CONN || :; } < "$OTR_KRUN/kiosk.host"; rm -f "$OTR_KRUN/kiosk.host"; fi
  cfgv k BROKER; [ "$CONN" = "$k" ] && CONN=""
  # no password (no PIN, no badge): the sign-in screen again
  [ -z "$P" ] && return 1
  # a PIN or a badge: whose it is (as root, counted) gives the user and the credential. The user of the station is
  # always DEFAULT_USER, whatever the screen sent; with a badge on a personal desktop the badge says who, never the
  # name in the field (the one of the last session, or DEFAULT_USER: another person's badge would be refused)
  SIGNIN_KIND=""; SIGNIN_ID=""
  if [ -n "$SIGNIN_UI" ]; then
    if [ "$SIGNIN_FIXED" = 1 ]; then cfgv U DEFAULT_USER
    elif [ "$SIGNIN_UI" != pin ]; then U=""; fi
    signin_find "$U" "$P" || { P=""; NEXTU=$U; return 1; }
  fi
  # an empty field = the default user AS IT IS NOW (read again: the form may have been drawn before the central
  # settings brought it); still nobody = the name is asked, never a connection without a user (FreeRDP would ask for
  # it on the console nobody sees)
  [ -z "$U" ] && cfgv U DEFAULT_USER
  if [ -z "$U" ]; then ui message --icon=warn --text="$(plain "$L_E_NOUSER")" --timeout=8 --button="$L_OK:0" --primary=0 --default=0; return 1; fi
  return 0
}
# The same user already in a session on another device: asked first
sign_in_elsewhere(){
  OTHER=$(session_elsewhere "$U")
  if [ -n "$OTHER" ]; then
    # dialog WITHOUT fields: Enter presses the FIRST button -> Cancel (nobody drops a colleague by mistake)
    printf -v t "$L_ELSEWHERE" "$U" "$OTHER"
    ui message --icon=warn --text="$(plain "$t")" \
       --button="$L_CANCEL:1" --button="$L_CONNECT_ANYWAY:10" --primary=1 --default=1
    rc=$?
    # nobody can be asked (no screens): the sign-in goes on, as typed, and it is said in the events
    if [ $rc = "$UI_NONE" ]; then ev "session of $U already active on $OTHER: connecting here (no screen to ask on)"
    elif [ $rc -ne 10 ]; then ev "sign-in of $U cancelled: session already active on $OTHER"; return 1
    else ev "session of $U already active on $OTHER: connecting here confirmed"; fi
  fi
  return 0
}
# The session and what follows it: drops, errors, the end of the session, the help screens
sign_in_run(){
  MODE=""; DROPS=0
  while true; do
    : > "$INSESSION"; session "$U" "$P" $MODE; res=$?; rm -f "$INSESSION"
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
      ui message --icon=error --text="$(plain "$STOP_MSG")" --small="$(footer)" \
         --timeout=60 --button="$L_OK:0" --primary=0 --default=0
      break
    fi
    if [ $res -eq 4 ]; then
      # no reconnection; the user moved to the other device -> this one switches off after 30 s.
      # Dialog WITHOUT fields: Enter presses the FIRST button -> Back to login; Resume here only by click
      printf -v t "$L_TAKEN" "$U"
      ui message --icon=warn --text="$(plain "$t")" --timeout=30 \
         --button="$L_BACK_LOGIN:1" --button="$L_RESUME_HERE:10" --button="$L_SHUTDOWN:5" --primary=1 --default=1
      rc=$?
      [ $rc -eq 10 ] && { ev "session of $U resumed on this device (user choice)"; continue; }
      { [ $rc -eq 5 ] || [ $rc -eq 70 ]; } && power_off "session taken over by another device"
      break
    fi
    if [ $res -eq 0 ]; then
      OFF=$(cfg_num SHUTDOWN_SECS 10); TOPT=(); TXT=$L_END_ASK
      [ "$OFF" -gt 0 ] && { TOPT=(--timeout="$OFF"); printf -v TXT "$L_END_COUNTDOWN" "$OFF"; }
      # Enter = Connect. 10/0 = Connect, 5 = Shut down, 70 = countdown expired, anything else = login (also without
      # the screens of ui.py: nobody asked, nothing switched off)
      ui message --icon=power --heading="$(plain "$L_END_TITLE")" --text="$(plain "$TXT")" "${TOPT[@]}" \
         --button="$L_SHUTDOWN:5" --button="$L_CONNECT:10" --primary=10 --default=10
      rc=$?
      if [ $rc -eq 10 ] || [ $rc -eq 0 ]; then
        # Connect after a sign out or a disconnect: whoever is in front of the device now types the password again,
        # the name stays filled in. The password remembered for the default user (REMEMBER_PASSWORD=on)
        # connects as at power on; a dropped connection never comes here (res 3 above)
        cfgv k REMEMBER_PASSWORD
        [ "$k" = on ] && [ "$(sudo -n "$OTR/remember.sh" get 2>/dev/null)" = "$U"$'\t'"$P" ] && continue
        ev "session of $U ended: Connect asks the password again"; NEXTU=$U; P=""; OUT=""; break
      fi
      { [ $rc -eq 5 ] || [ $rc -eq 70 ]; } && power_off "after the session ended"
      break
    elif [ $res -eq 1 ]; then
      # without a domain: the Microsoft account and the PIN of Windows Hello are the usual cause, said with its steps
      # and the help on the site; a locked, expired or disabled account gets its own message
      if [ "$SETUP_KIND" != domain ] && [ "${CRED_MSG:-$L_C_INVALID}" = "$L_C_INVALID" ]; then help_screen password "" password; break; fi
      HINT=""; [ "$SETUP_KIND" = workgroup ] && HINT="\n\n$L_C_MSACCOUNT"
      ui message --icon=error --text="$(plain "${CRED_MSG:-$L_C_INVALID}$HINT")" --timeout=20 --button="$L_OK:0" --primary=0 --default=0; break
    else
      # one PC and a cause found: the help with its steps, Try again, Change the address
      if [ -n "$DIAG" ] && [ "$SETUP_KIND" != domain ]; then
        cfgv k BROKER
        help_screen "$DIAG" "${CONN:-$k}" connect; rc=$?
        [ $rc -eq 10 ] && { ev "connection help: trying again"; continue; }
        [ $rc -eq 11 ] && { ev "connection help: changing the address"; settings_dialog; }
        break
      fi
      show_err "$LAST_ERR" "$U"; break
    fi
  done
}
sign_in_loop(){
  local WEB WEBL KTXT NOTE IPNOW OUT rc U P OTHER MODE DROPS res up AUTOL k l OFF TXT HINT t PWL OTHERL PWASK=0
  local -a WEBBTN TOPT SIGNOPT
  while true; do
    # what the screen is drawn from, before the settings are read: anything that changes after it draws it again
    form_sig > "$FORMSIG.new" 2>/dev/null && mv -f "$FORMSIG.new" "$FORMSIG"
    settings_load
    # a new version offered to a device without a management folder: asked before the sign-in screen (update_question)
    update_question
    notice_band
    look
    # the keyboard of the settings now, also when the management folder changed it (or the language it follows):
    # the start of X is not the only place that sets it
    [ "$(otr_keyboard)" = "$KBSET" ] || kbd_set
    sign_in_screen || continue
    sign_in_action || continue
    sign_in_who || continue
    sign_in_elsewhere || continue
    sign_in_run
    # the credential of a PIN or a badge leaves the memory with the session
    [ -n "$SIGNIN_KIND" ] && { P=""; SIGNIN_KIND=""; SIGNIN_ID=""; }
  done
}

# --- main -------------------------------------------------------------------------------------------------------------
main(){
  x_key
  cfg_load
  x_start
  # the background while Xorg starts: Python and its libraries loaded meanwhile, drawn the moment X takes
  # connections, in place of the boot picture, so X never shows black while the kiosk gets ready to draw it
  SPLASH=$(otr_splash); OTR_BG_WAIT=15 background &
  otr_lang     # the texts, while Xorg starts
  x_wait
  rm -f "$XFAIL" "$INSESSION" "$OTR_KRUN/kiosk.user"   # INSESSION: see at the top; kiosk.user: lib/kiosk-rdp.sh connect
  exec {NAPFD}<> <(:)
  x_desktop
  # The sign-in screen and the other screens of ui.py (GTK); without the Python GTK bindings (a device updated without
  # the Debian mirror) the emergency sign-in form of yad. Their files are looked at, not Python started only to
  # import GTK (a tenth of a second of a server before anything else). A sign-in screen that fails all the same
  # turns this off (sign_in_loop).
  GREETER=0
  [ -f /usr/lib/python3/dist-packages/gi/__init__.py ] && compgen -G '/usr/lib/*/girepository-1.0/Gtk-3.0.typelib' >/dev/null && GREETER=1
  : > "$RECLAIMED"
  settings_load
  look
  ev "kiosk started"
  watch_screen &
  pointer_idle_hide
  frdp_caps_read || { frdp_ask >/dev/null 2>&1 & }
  start_update_check
  region_question
  first_hardware_test
  first_network
  first_start
  sign_in_loop
}
# run, not sourced (the tests source this file for its functions)
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main "$@"; fi
