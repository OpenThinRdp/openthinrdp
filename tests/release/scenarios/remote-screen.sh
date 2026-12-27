# limit=2400
# The screen of the device from the manager (remote-screen.sh, x11vnc and the bridge) during a session, asked to the
# person first; then the session closed with the key of the site.
BRIDGE=6080
# upgrade QUERY: the status line the bridge answers to a WebSocket with that query (an accepted one stays open: curl
# leaves it at its time limit, which is no failure)
upgrade_answer() {
  { curl -s -i --max-time 3 -H "Host: 127.0.0.1:$PORT_HERE" -H "Upgrade: websocket" -H "Connection: Upgrade" \
    -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" -H "Sec-WebSocket-Version: 13" \
    "http://127.0.0.1:$PORT_HERE/websockify$1" 2>/dev/null || :; } | head -1 | tr -d '\0\r'
}
scenario() {
  local token pid
  rdp_server
  VM_EXTRA=(--tablet)
  device bios "BROKER=10.0.2.2:$RDP_PORT" DEFAULT_USER=tester RDP_CERT=ignore LANGUAGE=en KEYBOARD=us SHUTDOWN_SECS=0 \
    REMOTE_CONSENT=ask SESSION_CLOSE_KEY=ctrl+alt+q
  signin_screen 330
  vm_type 'Prova-0300!'
  vm_key ret
  need 120 "a session on the server" rdp_session
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'

  vm_ssh "sudo -n /opt/openthinrdp/remote-screen.sh start" >"$S/remote.txt" 2>&1 &
  pid=$!
  need 60 "the person is asked" screen_has 'allow|administrator'
  # answered with the pointer only: a key typed into the session never allows it
  vm_click_blue || fail "the button to allow it was not found"
  wait "$pid" || fail "remote screen did not start: $(cat "$S/remote.txt")"
  token=$(sed -n 's/^TOKEN=//p' "$S/remote.txt" | tr -d '\r')
  [ -n "$token" ] || fail "no token: $(cat "$S/remote.txt")"
  PORT_HERE=$(free_port)
  ssh_opts
  ssh -o ControlPath=none "${SSH_OPTS[@]}" -p "$SSH_PORT" -N -L "$PORT_HERE:127.0.0.1:$BRIDGE" otradmin@127.0.0.1 &
  BG+=($!)
  need 30 "the page of the viewer through the tunnel" \
    curl -sf -o /dev/null "http://127.0.0.1:$PORT_HERE/vnc_lite.html"
  check "a wrong token is refused" eval "upgrade_answer '?token=wrong' | grep -q 403"
  check "the token of this time is accepted" eval "upgrade_answer '?token=$token' | grep -q 101"
  need 60 "the screen says it is watched" screen_has 'administrator'
  gssh "sudo -n /opt/openthinrdp/remote-screen.sh stop" >/dev/null
  check "stopped" gssh "sudo -n /opt/openthinrdp/remote-screen.sh status | grep -qx off"
  no_failed_units

  vm_key ctrl-alt-q
  need 60 "the key of the site closes the session" absent "pgrep -x xfreerdp3" gssh
  sleep 15
  check "and it is not opened again" absent "pgrep -x xfreerdp3" gssh
  vm_off
}
