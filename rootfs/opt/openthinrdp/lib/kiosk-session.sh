# A session of the kiosk: the connection, its watch (window, desktop, quality, latency), the reconnections and how it
# ends.
# Sourced by kiosk.sh only, after its state (the variables at its top) and the other libraries.
# --- session ------------------------------------------------------------------------------------
# (the exit codes, the errors shown, the broker and the computer woken: kiosk-connect.sh)
# The watch of one attempt and of the session it opens (session runs it beside connect): the progress on the screen
# from what really happens (FreeRDP logs almost nothing at its usual level): connected to the broker, redirected to the
# virtual machine (a connection to another address), the desktop window on screen. With the window the screen closes
# (100); a closed screen must not end this loop (the watchdog): writes ignore SIGPIPE.
# The loop is session_watch; each part of it is a function named sw_*. They all work on the locals of session_watch
# and of session (bash scoping), and those that can end an iteration early return 1: the loop then goes on to the
# next one ("sw_x || continue").
# The loop runs every 0.4 s until the window and every second after it; the watchdog every 5 s at least, its counters
# in the seconds really passed.
session_watch(){
  trap '' PIPE
  local s1=0 s2=0 s3=0 s1w="" seen=0 lost=0 tcponly=0 fp="" first="" a lastq=0 stuck=0 stopped=0 w tk
  local lui="" luo=0 lut=0 t0 t1="" t2="" t3=0 now wd dt usbrel=0 tzo tzt k v cams="" camt=0 ucp=""
  local qn=0 qs=0 qm=0 qrx0=0 qrx=0 qpk=0 qt0=0 qlr=0 qlt=0 qu=0 r
  local SSE SSQ SSU SSR SSP UDP_IN UDP_OUT; local -a SSPEERS
  echo "8"; echo "# $txt  ($(printf "$L_P_ATTEMPT" "$att")$([ "$B" != "$BRHA" ] && echo ", $B"))"
  # the times of the sign-in (in tenths of a second): the broker, the VM made ready, Windows until the desktop
  t10 t0; wd=$t0
  # the UTC offset the session started with: Windows takes the time zone of the device only when a session opens
  # (time zone redirection), so a session open across a change of the clock (daylight saving time) would stay one
  # hour off until it is opened again
  tzo=$(date +%z); tzt=$EPOCHSECONDS
  while kill -0 "$xp" 2>/dev/null; do
    t10 now
    sw_find_freerdp
    sw_progress
    sw_desktop_ready
    sw_usb_release
    sw_webcams || continue
    if [ $s3 -eq 0 ]; then tk=0.4; else tk=1; fi
    nap "$tk"
    # signed in with a PIN or a badge: a badge shown, or nobody at the device for SIGNIN_LOCK minutes, and the session
    # leaves the device (kiosk-signin.sh)
    [ $s3 -eq 1 ] && [ -n "$SIGNIN_KIND" ] && signin_leave_check "$fp" && continue
    # the watchdog, every 5 s at least
    t10 now; (( now - wd >= 50 )) || continue
    dt=$(( (now - wd + 5) / 10 )); wd=$now
    sw_watchdog || continue
  done
  [ -n "$ucp" ] && kill "$ucp" 2>/dev/null
  echo "100"; echo "# $L_P_READY"
}

# FreeRDP of this attempt (connect's child), looked for until it is there. Cancel pressed before FreeRDP was there:
# it goes as soon as it is.
sw_find_freerdp(){
  if [ -z "$fp" ] || ! kill -0 "$fp" 2>/dev/null; then fp=$(pgrep -u "$UID" -P "$xp" -x xfreerdp3); fp=${fp%%$'\n'*}; fi
  [ -f "$OTR_KRUN/kiosk.cancel" ] && [ -n "$fp" ] && kill -9 "$fp" 2>/dev/null
}

# The progress on the screen, until the desktop window is there: the broker answered (the connection is open), the
# connection moved to another address (the virtual machine), the window.
sw_progress(){
  if [ -n "$fp" ] && [ $s3 -eq 0 ]; then
    ss_peers
    if [ ${#SSPEERS[@]} -gt 0 ]; then
      [ -n "$first" ] || first=${SSPEERS[0]%:*}
      if [ $s1 -eq 0 ]; then echo "30"; echo "# $L_P_AUTH"; s1=1; t1=$now; fi
      if [ $s2 -eq 0 ]; then for a in "${SSPEERS[@]}"; do [ "${a%:*}" != "$first" ] && { echo "65"; echo "# $L_P_STARTING"; s2=1; t2=$now; break; }; done; fi
    fi
    # still on the broker after 5 s: it is preparing the virtual machine, usually starting it
    if [ $s1 -eq 1 ] && [ $s2 -eq 0 ] && [ -z "$s1w" ] && (( now - t1 >= 50 )); then echo "45"; echo "# $L_P_VMSTART"; s1w=1; fi
    if xdotool search --onlyvisible --pid "$fp" >/dev/null 2>&1; then sw_window_up; fi 2>/dev/null
  fi
}

# The desktop window is on the screen: from now on this is an open session, whatever happens next (an attempt slow to
# fail is not taken for a session that dropped). The event makes report.sh send the status at once, so the other thin
# clients soon know the user is connected here ("already active" warning).
sw_window_up(){
  pointer_show; echo "# $L_P_READY"; echo "100"; s3=1
  : > "$OTR_KRUN/kiosk.desktop"; ev "session of $U opened (broker $B)"
  # a badge read before the desktop was there (while connecting) does not end it: only one shown from now on
  rm -f "$BADGE_TAP"
  if [ -f "$OTR_KRUN/kiosk.helped" ]; then a=""; { read -r a < "$OTR_KRUN/kiosk.helped"; } 2>/dev/null
    ev "connected after the connection help ($a)"; rm -f "$OTR_KRUN/kiosk.helped"; fi
  t3=$now; t1=${t1:-$t3}; t2=${t2:-$t1}
  ev "sign-in of $U: $(tenths $((t3 - t0))) s (broker $(tenths $((t1 - t0))) s, VM $(tenths $((t2 - t1))) s, Windows $(tenths $((t3 - t2))) s)$([ "$mode" = reconnect ] && echo ', reconnection')"
  # the USB devices held back for the desktop (connect) are released 15 s after the window, below (sw_usb_release)
  usbrel=$EPOCHSECONDS
  # the corner of the USB devices (kiosk-usb.sh): plugged in and out said, the button of the sticks. Its process
  # number is kept in ucp and the corner is stopped with the session.
  usb_corner >/dev/null 2>&1 & ucp=$!
  [ -n "$SIGNIN_KIND" ] || remember_ok "$U" "$P" "$first"
}

# The user's desktop ready (shell_check), looked for in the first 5 minutes after the window and said once with how
# long Windows took after it: the "Windows" time of the sign-in ends at the window, which may show only the welcome
# screen.
sw_desktop_ready(){
  if [ $s3 -eq 1 ] && [ ! -f "$OTR_KRUN/kiosk.shell" ] && (( now - t3 < 3000 )) && shell_check; then
    t10 a; ev "desktop of $U ready $(tenths $(( a - t3 ))) s after the window"
  fi
}

# The USB devices held back for the desktop are released 15 s after the window.
sw_usb_release(){
  if [ "$usbrel" -gt 0 ] && (( EPOCHSECONDS - usbrel >= 15 )); then
    usbrel=-1; [ -s /run/openthinrdp-usb-held ] && sudo -n "$OTR/usb-hold.sh" release >/dev/null 2>&1
  fi
  return 0
}

# Watchdog 5: a webcam plugged in or out during the session. FreeRDP announces the cameras to Windows only when it
# connects (its camera channel has no hotplug): said on the screen, then the session is opened again at once, like
# after a drop (code 137, a few seconds, the programs stay open). Sound devices need nothing: the session follows
# PipeWire. Looked at from the release of the devices held for the desktop on; a change must last 3 s.
# Returns 1 when it opened the session again.
sw_webcams(){
  if [ $s3 -eq 1 ] && [ "$usbrel" = -1 ] && [ "$HASCAM" = 1 ] && [ -n "$fp" ]; then
    usb_cam_sigv a
    if [ -z "$cams" ]; then cams="=$a"
    elif [ "=$a" = "$cams" ]; then camt=0
    elif [ $camt = 0 ]; then camt=$EPOCHSECONDS
      OTR_UI_SCALE=${SCALE:-100} python3 "$OTR/ui.py" toast --timeout=8 --text="$L_CAM_RECONNECT" >/dev/null 2>&1 &
    elif (( EPOCHSECONDS - camt >= 3 )); then
      ev "session of $U: webcams changed (${cams#=} to $a), opened again so that Windows sees them"
      cams="=$a"; camt=0; kill -9 "$fp"; return 1
    fi
  fi
  return 0
}

# The checks of every 5 s. FreeRDP alive but without any TCP connection for 60 s = stuck. Seen with USB redirection: a
# USB hotplug event during the disconnect deadlocks urbdrc against drdynvc and the process never exits, so the screen
# stays frozen and nothing reconnects. Killed, it exits with 137 and the session is reopened like after any drop.
# Returns 1 when FreeRDP was killed or is not there.
sw_watchdog(){
  sw_timeout || return 1
  [ -n "$fp" ] && kill -0 "$fp" 2>/dev/null || return 1
  sw_unminimize
  sw_clock || return 1
  sw_stopped || return 1
  ss_scan
  if [ "$SSE" = 1 ]; then seen=1; lost=0
    sw_not_reading
    sw_udp_stall
    sw_quality
    sw_vm_address
    sw_udp_only
  elif [ $seen = 1 ]; then
    lost=$((lost + dt))
    [ $lost -ge 60 ] && { ev "watchdog: FreeRDP alive without any connection for 60 s, killed"; kill -9 "$fp"; }
  fi
  return 0
}

# No desktop yet after ctmo seconds (150, a fixed value of session, not a setting; a VM that starts takes one or two minutes): this attempt ends, said on
# the screen. The Cancel button ends it earlier. Also before FreeRDP is there (connect still preparing): its steps
# are stopped. Returns 1 when the attempt was stopped.
sw_timeout(){
  if [ $s3 -eq 0 ] && [ $(( EPOCHSECONDS - st )) -ge "$ctmo" ]; then
    ev "connection of $U: no desktop after $ctmo s, stopped"; : > "$OTR_KRUN/kiosk.timeout"
    if [ -n "$fp" ]; then kill -9 "$fp" 2>/dev/null; else pkill -TERM -u "$UID" -P "$xp" 2>/dev/null; fi
    return 1
  fi
  return 0
}

# A session minimized (the button of FreeRDP's bar, or of the title bar once out of full screen with Ctrl+Alt+Enter):
# with no taskbar it would never come back.
sw_unminimize(){
  if [ $s3 -eq 1 ]; then
    for w in $(xdotool search --pid "$fp" 2>/dev/null); do [[ $(xprop -id "$w" WM_STATE 2>/dev/null) == *Iconic* ]] && xdotool windowactivate "$w" 2>/dev/null; done
  fi
  return 0
}

# Watchdog 4: the clock changed (daylight saving time): the session is opened again at once, like after a drop (code
# 137, a few seconds, the programs stay open on the server), so Windows shows the new time. Asked once a minute
# (date: the zone of the device as it is now, which the shell itself does not read again). Returns 1 when it did.
sw_clock(){
  if [ $s3 -eq 1 ] && (( EPOCHSECONDS - tzt >= 60 )); then
    tzt=$EPOCHSECONDS; a=$(date +%z)
    if [ "$a" != "$tzo" ]; then ev "session of $U: the time changed ($tzo to $a, daylight saving time), opened again so Windows shows the new time"; tzo=$a; kill -9 "$fp"; return 1; fi
  fi
  return 0
}

# Stopped by the kernel (state T: it tried the console, or anything else that stops it) for 10 s: it never goes on by
# itself. What it was doing is kept, then it is killed and the attempt ends with an error (not a drop to retry).
# Returns 1 when it killed it.
sw_stopped(){
  a=""; { while read -r k v _; do [ "$k" = State: ] && { a=$v; break; }; done < "/proc/$fp/status"; } 2>/dev/null
  if [ "$a" = T ]; then stopped=$((stopped + dt))
    if [ $stopped -ge 10 ]; then hang_report "$fp"; ev "watchdog: FreeRDP stopped (state T) for 10 s, killed"; : > "$OTR_KRUN/kiosk.stopped"; kill -9 "$fp"; return 1; fi
  else stopped=0; fi
  return 0
}

# Watchdog 2: connected, but FreeRDP no longer reads. Data waits in its sockets and the queue never shrinks for 60 s (a
# working FreeRDP empties it all the time, even under load). Seen during a call with microphone and camera: the server
# stopped sending, the connection stayed up, the screen stayed frozen for hours until the device was switched off.
# What it was doing goes to session-hang.log first.
sw_not_reading(){
  if [ "$SSQ" -gt 0 ] && [ "$SSQ" -ge "$lastq" ]; then stuck=$((stuck + dt)); else stuck=0; fi; lastq=$SSQ
  if [ $stuck -ge 60 ]; then
    hang_report "$fp"; ev "watchdog: FreeRDP connected but no longer reading for 60 s ($SSQ bytes waiting), killed (session-hang.log)"
    kill -9 "$fp"; stuck=0
  fi
}

# Watchdog 3: the UDP transport stalled. FreeRDP keeps sending over UDP (input, acknowledgements, resends) and for 60 s
# nothing comes back: the server no longer sends the screen. Seen during calls with camera and microphone: the pointer
# moved, the picture and the sound were stuck, nothing waited unread (watchdog 2 sees nothing). An idle session sends
# nothing and is never taken for one. Killed, it reconnects over TCP until the device restarts.
sw_udp_stall(){
  if [ "$SSU" = 1 ]; then
    udp_countsv
    if [ "$UDP_IN" != "$lui" ]; then lui=$UDP_IN; luo=$UDP_OUT; lut=$EPOCHSECONDS
    elif [ $(( EPOCHSECONDS - lut )) -ge 60 ] && [ $(( UDP_OUT - luo )) -ge 20 ]; then
      hang_report "$fp"; ev "watchdog: FreeRDP received nothing over UDP for $(( EPOCHSECONDS - lut )) s while it sent $(( UDP_OUT - luo )) datagrams, killed: TCP until the device restarts (session-hang.log)"
      cfgv a TRANSPORT; [ "$a" = auto ] && : > "$OTR_KRUN/kiosk.udpstall"
      kill -9 "$fp"; lui=""
    fi
  else lui=""; fi
}

# The quality of the session for the manager (Experience): the latency of the connection to the VM, what comes in.
sw_quality(){
  if [ $s3 -eq 1 ]; then
    ms10 r "$SSR"; rx_bytesv qrx
    if [ $qn -eq 0 ] && [ $qt0 -eq 0 ]; then qrx0=$qrx; qt0=$EPOCHSECONDS; qlr=$qrx; qlt=$qt0; fi
    if [ "$r" -gt 0 ]; then qn=$((qn + 1)); qs=$((qs + r)); [ "$r" -gt $qm ] && qm=$r; fi
    if [ $(( EPOCHSECONDS - qlt )) -gt 0 ]; then r=$(( (qrx - qlr) * 8 / 1000 / (EPOCHSECONDS - qlt) )); [ $r -gt $qpk ] && qpk=$r; qlr=$qrx; qlt=$EPOCHSECONDS; fi
    # the session over UDP at least once (a UDP socket of FreeRDP), for the anonymous counts
    [ "$SSU" = 1 ] && qu=1
    [ $qn -gt 0 ] && echo "$qn $qs $qm $qrx0 $qrx $qpk $(( EPOCHSECONDS - qt0 )) $qu" > "$OTR_KRUN/kiosk.quality"
  fi
  return 0
}

# The server it is connected to now (address:port): after the broker's redirect, the VM (vm_alive).
sw_vm_address(){
  a=$SSP; [[ $a =~ ^\[::ffff:([0-9.]+)\](:.*)$ ]] && a=${BASH_REMATCH[1]}${BASH_REMATCH[2]}
  echo "$a" > "$OTR_KRUN/kiosk.vm"
}

# TRANSPORT=udp: connected for 30 s without a UDP socket = UDP blocked, or FreeRDP fell back to TCP after a UDP
# failure. The connection ends and counts as a failed attempt: the next one tries UDP.
sw_udp_only(){
  if [ "$udponly" = 1 ]; then
    if [ "$SSU" = 1 ]; then tcponly=0; else tcponly=$((tcponly + dt)); fi
    [ $tcponly -ge 30 ] && { ev "UDP only: the session of $U runs without UDP, closed"; : > "$OTR_KRUN/kiosk.noudp"; kill -9 "$fp"; }
  fi
  return 0
}
# The screen while it connects (ui.py --progress, fed by session_watch). Cancel while it connects: this attempt ends
# now, back to the sign-in screen (no retry, no error): FreeRDP killed, and the step connect is in (a reset, a question
# to DNS) stopped, connect then gives up (conn_stopped). Without the screens of ui.py the attempt runs without one.
session_screen(){ local r
  ui message --progress --icon=busy --heading="$(plain "$L_P_TITLE")" --text="$(plain "$txt")" --button="$L_CANCEL:30"; r=$?
  if [ $r -eq 30 ]; then
    : > "$OTR_KRUN/kiosk.cancel"
    pkill -KILL -u "$UID" -P "$xp" -x xfreerdp3 2>/dev/null; pkill -TERM -u "$UID" -P "$xp" 2>/dev/null
  fi
  return 0; }

# session USER PASSWORD [reconnect]. Returns 0 = ended deliberately, 1 = credentials refused,
# 2 = desktop not available after the attempts, 3 = session DROPPED (the caller reconnects without asking),
# 4 = session taken over from another device (warn, never reconnect: the two devices would fight),
# 5 = back to the sign-in without a word (Cancel, disconnected from the manager), 6 = stopped, said (STOP_MSG)
# The steps of session (one job each, they share its variables). Their answer: 0 = go on, 10 = next attempt
# (continue), 11 = no more attempts (break), 20 + N = session returns N.
# Waiting for the network: without it calling the broker is pointless
session_wait_network(){
  # without a network calling the broker is pointless. Cable in or Wi-Fi on: the address is on its way (DHCP,
  # a switch port that waits ~30 s after the link before it passes traffic): wait for it up to 2 minutes on a screen
  # with Cancel, the attempts do not count. No cable and no Wi-Fi: say so and retry in 5 s.
  if ! net_ok; then
    ns=$(net_state); LAST_EC=""
    if [ "$ns" != none ]; then
      [ $netw0 -eq 0 ] && { netw0=$EPOCHSECONDS; ev "attempt $att for $U: $([ "$ns" = wifi ] && echo "Wi-Fi on, not connected yet" || echo "cable connected, no address yet"): waiting for the network up to 2 min"; }
      nw=$(( EPOCHSECONDS - netw0 ))
      if [ $nw -lt 120 ]; then
        # one screen that counts the seconds and closes by itself when the address comes (or after 2 minutes)
        if [ "$ns" = wifi ]; then msg=$L_P_WIFIWAIT; else msg=$L_P_ADDRWAIT; fi
        printf -v t "$msg" "$nw"
        { trap '' PIPE
          while n=$(( EPOCHSECONDS - netw0 )); [ $n -lt 120 ] && ! net_ok; do
            { echo "$(( n * 100 / 120 ))"; printf "# $msg\n" "$n"; } 2>/dev/null || break; sleep 1
          done; echo 100; } 2>/dev/null | ui message --progress --icon=busy --heading="$(plain "$L_P_NETWAIT_T")" \
             --text="$(plain "$t")" --button="$L_CANCEL:1"
        r=${PIPESTATUS[1]}
        [ "$r" = 1 ] && { ev "waiting for the network cancelled by the user after $(( EPOCHSECONDS - netw0 )) s"; LAST_ERR=noaddr; return 11; }
        # no screen: the wait goes on without one
        [ "$r" = "$UI_NONE" ] && sleep 2
        att=$((att-1)); return 10
      fi
      LAST_ERR=noaddr
    else LAST_ERR=net; fi
    ev "attempt $att for $U: no network ($([ "$LAST_ERR" = net ] && echo "no cable and no Wi-Fi" || echo "no address after 2 min"))"
    if [ "$LAST_ERR" = net ]; then printf -v t "$L_P_NONET" "$att" "$max"; else printf -v t "$L_P_NOADDR" "$att" "$max"; fi
    ui message --icon=warn --heading="$(plain "$L_E_NET")" --text="$(plain "$t")" --timeout=5
    [ $? = "$UI_NONE" ] && sleep 5
    return 10
  fi
  return 0
}
# One attempt: FreeRDP started by connect with its screen, its end, what the kiosk keeps of it
session_attempt(){
  # the log of the previous attempt or session stays as kiosk.log.prev: after a drop the next attempt starts at once
  [ -s "$OTR_KRUN/kiosk.log" ] && mv -f "$OTR_KRUN/kiosk.log" "$OTR_KRUN/kiosk.log.prev"; : > "$OTR_KRUN/kiosk.log"
  rm -f "$OTR_KRUN/kiosk.vm" "$OTR_KRUN/kiosk.quality" "$OTR_KRUN/kiosk.desktop" "$OTR_KRUN/kiosk.shell"
  [ $att -eq 1 ] && [ "$mode" != reconnect ] && { wake_pc || return 25; }
  st=$EPOCHSECONDS
  B=$(pick_broker $att "$BRHA")
  connect "$U" "$P" "$B" &
  xp=$!
  session_watch 2>/dev/null | session_screen
  # the exit code of connect: FreeRDP's
  wait "$xp"; ec=$?
  # ended before the USB devices came back: back now (a pending release must not hit the next connection)
  [ -s /run/openthinrdp-usb-held ] && sudo -n "$OTR/usb-hold.sh" release >/dev/null 2>&1
  pointer_idle_hide
  d=$(( EPOCHSECONDS - st ))
  SESS_SECS=$d
  quality_event "$U"
  shell_learn
  return 0
}
# The attempt ended on this device by the user, the manager or the person leaving
session_ended_here(){
  # Ended by the Cancel button (5: back to the sign-in, no message), or killed stuck or without a desktop in
  # time (6: said on the screen, never retried by itself)
  if [ -f "$OTR_KRUN/kiosk.cancel" ]; then rm -f "$OTR_KRUN/kiosk.cancel" "$OTR_KRUN/kiosk.stopped" "$OTR_KRUN/kiosk.timeout"; ev "connection of $U cancelled with the button after ${d}s"; return 25; fi
  # disconnected by an administrator from the manager (the flag, then FreeRDP ended): the session stays open on its
  # desktop, this device goes back to the sign-in and does not reconnect
  if [ -f "$OTR_KRUN/kiosk.disconnect" ]; then rm -f "$OTR_KRUN/kiosk.disconnect"; ev "session of $U disconnected from the manager after $(duration $d)"; return 25; fi
  # signed in with a PIN or a badge, the session left the device (kiosk-signin.sh signin_leave_check): a badge shown
  # (the next sign-in takes it) or nobody at the device. It stays open on its server; back to the sign-in, no message
  if [ -f "$OTR_KRUN/kiosk.signinleft" ]; then
    v=""; { read -r v < "$OTR_KRUN/kiosk.signinleft"; } 2>/dev/null; rm -f "$OTR_KRUN/kiosk.signinleft"
    if [ "$v" = badge ]; then ev "session of $U left the device after $(duration $d): a badge was shown"
      touch -c "$BADGE_NEXT"      # it signs in on the next screen: its few seconds count from now, the session closed
    else ev "session of $U left the device after $(duration $d): ${v#idle } minutes without keyboard and mouse"; fi
    return 25
  fi
  # closed on purpose on this device: the key combination of SESSION_CLOSE_KEY (rdp-action.sh leaves the
  # flag) or the close button of FreeRDP's bar (SESSION_BAR; it aborts the connection: 145, CONNECT_CANCELLED). As a
  # disconnect from Windows: the session stays open on its desktop, the end page here, no reconnection
  cfgv v SESSION_BAR
  if [ -f "$OTR_KRUN/kiosk.userclose" ] || { [ "$v" = on ] && [ "$ec" = 145 ] && grep -q CONNECT_CANCELLED "$OTR_KRUN/kiosk.log"; }; then
    ev "session of $U ended after $(duration $d) (closed on the device with $([ -f "$OTR_KRUN/kiosk.userclose" ] && echo 'the key' || echo 'the bar'))"
    rm -f "$OTR_KRUN/kiosk.userclose"; return 20
  fi
  if [ -f "$OTR_KRUN/kiosk.stopped" ] || [ -f "$OTR_KRUN/kiosk.timeout" ]; then
    if [ -f "$OTR_KRUN/kiosk.stopped" ]; then STOP_MSG=$L_E_STOPPED; else printf -v STOP_MSG "$L_E_TIMEOUT" "$ctmo"; fi
    rm -f "$OTR_KRUN/kiosk.stopped" "$OTR_KRUN/kiosk.timeout"; return 26
  fi
  return 0
}
# The exit code says the credentials were refused: never retried (the attempts would lock the account)
session_credentials(){
  # credentials: from the EXIT CODE and first, at any duration. Never retry a wrong password (the attempts
  # would lock the account). 134 = wrong password (measured on the server), 132 authentication, 154 wrong password,
  # 135 locked, 148/149/152 expired or must change, 151 disabled, 155-159 access denied or restricted
  CRED_MSG=""
  case "$ec" in
    132|134|154) CRED_MSG=$L_C_INVALID ;;
    135)         CRED_MSG=$L_C_LOCKED ;;
    148|149|152) CRED_MSG=$L_C_EXPIRED ;;
    151|157)     CRED_MSG=$L_C_DISABLED ;;
    155|156|158|159) CRED_MSG=$L_C_DENIED ;;
  esac
  # signed in with a PIN or a badge: the TPM opened the credential, so the person was right; Windows refused what the
  # device keeps (a certificate revoked or not mapped, a password changed since the enrolment): the administrator's
  if [ -n "$CRED_MSG" ] && [ -n "$SIGNIN_KIND" ]; then
    ev "sign-in refused for $U (code $ec): the $SIGNIN_KIND kept for $SIGNIN_ID on this device"; CRED_MSG=$L_SIGNIN_REFUSED; return 21
  fi
  if [ -n "$CRED_MSG" ]; then ev "sign-in refused for $U (code $ec)"; sudo -n "$OTR/remember.sh" forget >/dev/null 2>&1; return 21; fi
  return 0
}
# The exit code of the attempt that ended: UDP, a takeover, the VM restarting, a drop or a session that ended
session_exit_class(){
  # UDP only and closed for running without UDP: a failed attempt, also after a long session. Three in a
  # row = UDP does not get through: say so instead of cutting the user off every 30 s
  if [ -f "$OTR_KRUN/kiosk.noudp" ]; then
    rm -f "$OTR_KRUN/kiosk.noudp"; noudp=$((noudp + 1)); LAST_EC=$ec; LAST_ERR=udp
    [ $noudp -ge 3 ] && return 11
    txt="$L_E_UDP, $L_P_RETRY"; sleep 5; return 10
  fi
  # 5 = ERRINFO_DISCONNECTED_BY_OTHER_CONNECTION: same user signed in from another device. Never retry,
  # also during a reconnection: taking the session back would drop the other device, which would do the same
  if [ "$ec" = 5 ]; then ev "session of $U taken over by another device after $(duration $d) (code 5): no reconnection"; return 24; fi
  # the user's desktop was ready in this attempt (shell_check): the VM is up, so a wait for it before (vm_wait, the
  # restart after the welcome screen below) is over, and a drop now is a drop to reconnect at once, not "VM not ready"
  shell_check && { vmwait=0; vmfails=0; }
  # Code 1 with the window open but the user's desktop never ready (shell_check), on a VM that shows when it is
  # (shell_known): the session never started for the user. Seen: the broker started a VM switched off
  # with its updates half done, the window opened on the welcome screen and Windows restarted 75 s later to finish
  # them; the user saw nothing, then the end page and the password again. A shutdown or a disconnect by the
  # administrator comes after the desktop and keeps its rules below. Here it is an attempt: wait for the VM (it is
  # restarting) and sign in again with the same password. Within 5 minutes of the start, at most 3 times per
  # sign-in (an administrator who switches the VM off again and again is obeyed at the fourth). Below 20 s the
  # rule further down already makes it an attempt.
  if [ "$ec" = 1 ] && [ -f "$OTR_KRUN/kiosk.desktop" ] && ! shell_check && shell_known && [ "$d" -ge 20 ] && [ "$d" -lt 300 ] && [ $noshell -lt 3 ]; then
    noshell=$((noshell+1)); LAST_EC=$ec; LAST_ERR=vm
    ev "session of $U closed by the server (code 1) $(duration $d) after it started, before the desktop was ready: the VM is restarting, signing in again"
    vm_wait && { att=$((att-1)); return 10; }
    return 11
  fi
  # a session whose desktop appeared was open: only the exit code counts. Without a desktop it is an attempt that
  # failed, however long FreeRDP took (a PC with Remote Desktop off drops the packets, FreeRDP waits
  # for its timeout past SESSION_THRESHOLD, and the attempt would be taken for a session that dropped: up to 20 silent
  # reconnections, then the sign-in screen without a word).
  # Exception: code 1 below 20 s stays an attempt (seen once while re-entering a session: with the shutdown
  # page the countdown would have switched the device off)
  if [ -f "$OTR_KRUN/kiosk.desktop" ] && ! { [ "$ec" = 1 ] && [ "$d" -lt 20 ]; }; then
    # A VM that is still booting or finishing an update accepts the session and drops it after ~22 s with the
    # desktop never activated (ERRCONNECT_ACTIVATION_TIMEOUT; seen 7 times in a row after a Windows feature update).
    # The first one is retried at once, from the second on it is the wait for Windows; during the wait
    # any early drop is part of it.
    if [ "$d" -lt 90 ] && ! deliberate "$ec" && { [ $vmwait -gt 0 ] || grep -q 'ERRCONNECT_ACTIVATION_TIMEOUT' "$OTR_KRUN/kiosk.log"; }; then
      vmfails=$((vmfails+1))
      if [ $vmwait -gt 0 ] || [ $vmfails -ge 2 ]; then vm_wait && { att=$((att-1)); return 10; }; return 11; fi
      ev "session of $U dropped after $(duration $d) before the desktop was ready (code $ec): trying again$(last_error)"
      sleep 2; return 10
    fi
    # Code 1 ("disconnection initiated by an administrative tool on the server") means: an administrator
    # disconnected the session, or the VM is shutting down or restarting. Both must end on the shutdown page,
    # never reconnect (the administrator would see the user come straight back, the VM would be started again).
    # The server also sends it when it closes a session the kiosk has just reopened after a drop: only then,
    # within 2 minutes of the automatic reconnection and once every 5 minutes, it counts as one more drop.
    # (A user disconnect or sign out from Windows ends with 12.)
    if [ "$ec" = 1 ] && [ "$mode" = reconnect ] && [ "$d" -lt 120 ] && [ $(( EPOCHSECONDS - ${LAST_EC1:-0} )) -gt 300 ]; then
      LAST_EC1=$EPOCHSECONDS; ev "session of $U closed by the server $(duration $d) after the automatic reconnection (code 1): reconnecting once more"; return 23
    fi
    # Windows 11 also sends 1, never 5, when another device takes the session over, directly on the VM or through
    # the broker (measured on the server). A VM that still answers did not shut down: the session was taken over or
    # disconnected on the server. Same page as code 5: no reconnection, Resume here on request.
    if [ "$ec" = 1 ] && vm_alive; then
      ev "session of $U disconnected after $(duration $d) while its VM still runs (code 1): taken over by another device or disconnected on the server, no reconnection"; return 24
    fi
    if deliberate "$ec"; then ev "session of $U ended after $(duration $d) ($(reason "$ec"), code $ec)"; return 20; fi
    ev "session of $U DROPPED after $(duration $d) ($(reason "$ec"), code $ec): reconnecting$(last_error)"; return 23
  fi
  return 0
}
# An attempt that failed: why, said once, the cause found for one PC, the text of the next screen
session_failed(){
  LAST_EC=$ec; LAST_ERR=$(err_class "$ec")
  # the broker answered and only the VM was missing: the next attempts go to the same broker (connect, kiosk.brpin).
  # Any other failure lets the alias choose again
  if [ "$LAST_ERR" = vm ]; then cp -f "$OTR_KRUN/kiosk.srv" "$OTR_KRUN/kiosk.brpin" 2>/dev/null; else rm -f "$OTR_KRUN/kiosk.brpin"; fi
  # the broker answered and the VM refused twice in a row: it is restarting or updating, wait for it instead of
  # spending the attempts (16 attempts and "desktop not available" were seen during a Windows update)
  if [ "$LAST_ERR" = vm ]; then vmfails=$((vmfails+1)); else vmfails=0; fi
  if [ $vmwait -gt 0 ] || [ $vmfails -ge 2 ]; then
    [ $vmwait -eq 0 ] && ev "$(attempt_failed)"
    vm_wait && { att=$((att-1)); return 10; }
    return 11
  fi
  ev "$(attempt_failed)"
  # why, checked once at the first failure. With one PC (no domain) a clear cause ends the attempts at
  # once and the help says what to do; with a domain the brokers may come back: the attempts go on, the cause is
  # said at the end. Never while reconnecting a session that dropped (the network is coming back)
  if [ -z "$DIAG" ] && [ "$mode" != reconnect ] && case "$LAST_ERR" in dns|broker|other) true ;; *) false ;; esac; then
    DIAG=$(diag_screen "$B"); ev "connection check of $B: $DIAG"
    [ "$SETUP_KIND" != domain ] && [ "$DIAG" != rdp-answers ] && return 11
  fi
  txt="$(err_title $LAST_ERR), $L_P_RETRY"
  return 0
}

session(){
  local U="$1" P="$2" mode=${3-} att=0 max=8 txt="$L_P_CONNECTING" B BRHA st d ec xp udponly=0 noudp=0 vmfails=0 vmwait=0 vmlog=0
  local ctmo=150 ns n nw netw0=0 netok=0 msg noshell=0 v r t b
  cfgv b BROKER; BRHA=${CONN:-$b}; frdp_caps
  rm -f "$OTR_KRUN/kiosk.cancel" "$OTR_KRUN/kiosk.stopped" "$OTR_KRUN/kiosk.timeout" "$OTR_KRUN/kiosk.disconnect" "$OTR_KRUN/kiosk.userclose" "$OTR_KRUN/kiosk.brpin"
  [ "$mode" = reconnect ] && { max=40; txt="$L_P_RECONNECTING"; }
  LAST_ERR=""; LAST_EC=""; DIAG=""
  cfgv v TRANSPORT
  if [ "$v" = udp ]; then
    cfgv t RDP_GATEWAY
    if [ -n "$t" ]; then ev "TRANSPORT=udp with an RD Gateway: TCP used (FreeRDP carries no UDP through a gateway)"
    elif [ "$HASUDP" = 1 ]; then udponly=1; else ev "TRANSPORT=udp but this FreeRDP has no UDP transport: TCP used"; fi
  fi
  while [ $att -lt $max ]; do
    att=$((att+1))
    # the settings as they are now at every attempt (central settings may come during a long wait)
    settings_load
    rm -f "$OTR_KRUN/kiosk.noudp"
    session_wait_network;    r=$?; case $r in 10) continue ;; 11) break ;; 2?) return $((r - 20)) ;; esac
    [ $netw0 -gt 0 ] && [ $netok = 0 ] && { netok=1; ev "network ready after $(( EPOCHSECONDS - netw0 )) s of waiting"; }
    session_attempt;    r=$?; case $r in 10) continue ;; 11) break ;; 2?) return $((r - 20)) ;; esac
    session_ended_here;    r=$?; case $r in 10) continue ;; 11) break ;; 2?) return $((r - 20)) ;; esac
    session_credentials;    r=$?; case $r in 10) continue ;; 11) break ;; 2?) return $((r - 20)) ;; esac
    session_exit_class;    r=$?; case $r in 10) continue ;; 11) break ;; 2?) return $((r - 20)) ;; esac
    session_failed;    r=$?; case $r in 10) continue ;; 11) break ;; 2?) return $((r - 20)) ;; esac
    sleep 5
  done
  ev "desktop not available for $U after $att attempts: $LAST_ERR${DIAG:+ ($DIAG)}"
  return 2
}
