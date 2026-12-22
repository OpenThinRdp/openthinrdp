# limit=2400
# A session against a real RDP server: wrong password, right password, the network lost and back, the end of the
# session (back to the device, then switched off, as set), the server off.
PASSWORD='Prova-0300!'
# sign_in PASSWORD: typed on the sign-in screen, the user name already filled in (DEFAULT_USER)
sign_in(){ vm_type "$1"; vm_key ret; }
kiosk_events(){ gssh "sudo -n cat /var/log/openthinrdp/events.log"; }

scenario(){
  rdp_server; nla_server
  # SHUTDOWN_SECS=0: the end of a session asks, nothing switches off
  device bios "BROKER=10.0.2.2:$NLA_PORT" DEFAULT_USER=tester RDP_CERT=ignore LANGUAGE=it KEYBOARD=us SHUTDOWN_SECS=0
  signin_screen_it
  sign_in 'Wrong-9999!'
  need 90 "wrong password: said in Italian" screen_has 'password.*(non valid|errat)|non validi'
  vm_key ret
  gssh "sudo -n sed -i 's/^BROKER=.*/BROKER=10.0.2.2:$RDP_PORT/' /etc/openthinrdp/site.conf"
  vm_off; vm_start --fw bios --disk "$DISK"
  signin_screen_it
  sign_in "$PASSWORD"
  need 120 "right password: the session on the server" rdp_session
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'

  vm_link off
  need 180 "network lost: the screen says it" screen_has 'riconnessione|rete assente|connessione persa|cavo'
  vm_link on
  need 180 "network back: the session is on the screen again" screen_has 'OTR.?SESSION.?OK'
  check "the same session on the server" rdp_session

  docker exec "$RDP_CT" pkill -u tester openbox
  need 90 "session ended: the question to connect again or switch off" screen_has 'spegn|riconnett'
  check "the device stays on" vm_running

  gssh "sudo -n sed -i 's/^SHUTDOWN_SECS=.*/SHUTDOWN_SECS=5/' /etc/openthinrdp/site.conf"
  vm_key ret
  need 90 "Connect: the password asked again" screen_has 'accedi|desktop remoto'
  sign_in "$PASSWORD"
  need 120 "a second session" rdp_session
  # no ssh connection left open: logind refuses the kiosk's power off while someone else is logged in
  ssh_drop
  docker exec "$RDP_CT" pkill -u tester openbox
  need 120 "session ended with SHUTDOWN_SECS=5: the device switches itself off" vm_stopped
  wait "$VM_PID" 2>/dev/null; VM_PID=""; ssh_drop

  docker stop -t 1 "$RDP_CT" >/dev/null
  vm_start --fw bios --disk "$DISK"
  signin_screen_it
  sign_in "$PASSWORD"
  need 180 "server off: said on the screen" screen_has 'non raggiungibile|nessun|non risponde|non disponibile'
  vm_off
}
signin_screen_it(){ need 240 "the sign-in window" signin_window; need 90 "the sign-in screen drawn" screen_has 'accedi|desktop remoto'; }
