#!/bin/bash
# Remote screen (manager > Remote screen), run as root over SSH by an administrator (otradmin): the screen of the
# device in the administrator's browser, reachable only through the SSH tunnel. Nothing listens on the network.
#   start   x11vnc on the X display (127.0.0.1:5900, one-time password) and the noVNC viewer with its WebSocket
#           bridge (127.0.0.1:6080, vncbridge.py), in the unit otr-remote-screen; prints PORT=6080, PASSWORD=... and
#           TOKEN=... (the WebSocket needs ?token=)
#           Stops by itself after 2 hours. While it is on, the screen says so and the event log records it.
#           REMOTE_CONSENT=ask: first a question on the screen; without a yes within a minute, ERROR=REFUSED.
#   stop    off
#   status  on or off
#   run     what the unit runs; cleanup  what systemd runs after it
. /opt/openthinrdp/lib/common.sh
text() { "$OTR/run" texts "$1"; }
U=otr-remote-screen
SELF=$(readlink -f "$0")          # the unit needs the full path, whatever way this script was started
ON=/run/openthinrdp-remote-screen # exists while on: the notice on the screen stays while it is there
# the one-time password and token: the folder is root's (the kiosk account reads in it, never creates or replaces),
# the files are the kiosk account's
RD=/run/openthinrdp-rs
PF=$RD/vnc.pass
PROC=${OTR_PROC:-/proc}
# own_port PORT: something listens on 127.0.0.1:PORT, and every process that does is one of the unit of the remote
# screen: the administrator's tunnel, password and token must not reach a program of somebody else on that port
own_port() {
  local pids p
  pids=$(ss -ltnpH 2>/dev/null | awk -v a="127.0.0.1:$1" '$4 == a' | grep -o 'pid=[0-9]*' | cut -d= -f2)
  [ -n "$pids" ] || return 1
  for p in $pids; do grep -q "/$U\.service" "$PROC/$p/cgroup" 2>/dev/null || return 1; done
}
# the remote screen can be shown here: on in the settings, x11vnc there, an X session running; else the reason, the end
may_start() {
  [ "$(cfg REMOTE_SCREEN)" = off ] && {
    echo "ERROR=the remote screen is off on this device (REMOTE_SCREEN=off)"
    exit 3
  }
  command -v x11vnc >/dev/null || {
    echo "ERROR=x11vnc is not installed (the next update installs it)"
    exit 4
  }
  pgrep -x Xorg >/dev/null || {
    echo "ERROR=no screen running"
    exit 5
  }
}
# REMOTE_CONSENT=ask: the user of the device first: no answer, a refusal or a question that could not be shown = no
consent() {
  local a
  [ "$(cfg REMOTE_CONSENT)" = ask ] || return 0
  runuser -u "$OTR_KIOSK_USER" -- env DISPLAY=:0 "$OTR/run" kiosk.screens.ask ask \
    --heading="$(text REMOTE_ASK_T)" --text="$(text REMOTE_ASK)" \
    --button="$(text REMOTE_ASK_NO):11" --button="$(text REMOTE_ASK_YES):0" --primary=0 --timeout=60 >/dev/null 2>&1
  a=$?
  [ $a = 0 ] || {
    ev "remote screen: not allowed by the user of the device ($([ $a = 70 ] && echo 'no answer' || echo 'refused'))"
    echo "ERROR=REFUSED"
    exit 8
  }
  ev "remote screen: allowed by the user of the device"
}
# PW and TK: a new password and token, each in a file that only the kiosk account reads
credentials() {
  # VNC authentication uses 8 characters at most
  PW=$(tr -dc 'A-HJ-NP-Za-km-z2-9' </dev/urandom | head -c 8)
  TK=$(tr -dc 'A-Za-z0-9_-' </dev/urandom | head -c 24)
  # a fresh folder owned by root: nothing in it can be a link planted by the kiosk account; every file is created new
  # by root (set -C: never over an existing entry), then given to the kiosk account without following a link
  rm -rf "$RD"
  install -d -m 755 -o root -g root "$RD"
  # the password goes into a file of the kiosk account (mode 600, in the folder above), read by x11vnc as -passwdfile:
  # never on a command line, where "ps" would show it (x11vnc -storepasswd takes it as an argument)
  (
    umask 077
    set -C
    printf '%s\n' "$PW" >"$PF"
  ) && chown -h "$OTR_KIOSK_USER" "$PF" && (
    umask 077
    set -C
    printf '%s\n' "$TK" >"$RD/token"
  ) && chown -h "$OTR_KIOSK_USER" "$RD/token" || {
    echo "ERROR=password"
    exit 6
  }
}
# the unit started, both ports its own; else the reason, everything stopped, the end
start_unit() {
  local i
  # systemd cleans up after the unit whatever ends it (stop, the 2 hours, a crash): notice off, password gone, event
  systemd-run --unit=$U --collect -p RuntimeMaxSec=7200 -p ExecStopPost="$SELF cleanup" "$SELF" run >/dev/null 2>&1
  for i in $(seq 1 40); do
    own_port 6080 && own_port 5900 && break
    sleep 0.25
  done
  systemctl is-active -q $U.service && own_port 6080 && own_port 5900 || {
    echo "ERROR=did not start (journalctl -u $U)"
    ev "remote screen: did not start, or its ports are held by another program"
    systemctl stop $U.service >/dev/null 2>&1
    exit 7
  }
}
case "$1" in
  start)
    may_start
    consent
    systemctl stop $U.service >/dev/null 2>&1
    credentials
    start_unit
    echo "PORT=6080"
    echo "PASSWORD=$PW"
    echo "TOKEN=$TK"
    ;;
  stop)
    systemctl stop $U.service >/dev/null 2>&1
    echo "STOPPED"
    ;;
  cleanup)
    rm -f "$ON"
    rm -rf "$RD"
    ev "remote screen: stopped"
    ;;
  status) if systemctl is-active -q $U.service; then echo on; else echo off; fi ;;
  run)
    touch "$ON"
    ev "remote screen: started by an administrator over SSH (stops by itself after 2 hours)"
    # shellcheck disable=SC2046  # one process number per word
    stop_all() {
      trap - TERM INT EXIT
      kill $(jobs -p) 2>/dev/null
      exit 0
    } # cleanup: ExecStopPost
    trap stop_all TERM INT EXIT
    # the notice and the blue frame around the screens (otr/kiosk/screens/ask.py), again after the X session restarts
    # (sign out of the kiosk, a crash) for as long as the remote screen is on: the frame must never be missing while
    # someone watches
    (while [ -f "$ON" ]; do
      runuser -u "$OTR_KIOSK_USER" -- env DISPLAY=:0 "$OTR/run" kiosk.screens.ask toast \
        --text="$(text REMOTE_SCREEN_ON)" --t-hide="$(text REMOTE_HIDE)" --while-file="$ON" >/dev/null 2>&1
      sleep 2
    done) &
    # as the kiosk account that owns the X session (as root the X server refuses its shared memory: BadAccess on
    # MIT-SHM, seen on the QEMU bench), and without root anyway. -forever: the viewer may reconnect; -shared: the
    # user keeps the mouse and keyboard
    runuser -u "$OTR_KIOSK_USER" -- env DISPLAY=:0 x11vnc -localhost -rfbport 5900 -passwdfile "$PF" \
      -forever -shared -noxdamage -quiet >/dev/null 2>&1 &
    XV=$!
    # what the bridge says (refused requests, x11vnc not reachable) goes to the journal of the unit, kept after the end
    runuser -u "$OTR_KIOSK_USER" -- python3 "$OTR/vncbridge.py" 6080 5900 "$OTR/novnc" "$RD/token" >/dev/null &
    BR=$!
    # either of the two ending ends the remote screen (not the notice: X restarting closes it)
    wait -n $XV $BR
    stop_all
    ;;
  *)
    echo "usage: $0 start | stop | status"
    exit 2
    ;;
esac
