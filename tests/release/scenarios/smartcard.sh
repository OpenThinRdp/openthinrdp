# limit=2400
# A smart card reader plugged in for the first time (the CCID reader of QEMU) while the device is on: before it, the
# session redirects no reader; the service installs PC/SC from the Debian mirror (as root, nothing asked to the kiosk),
# the kiosk user sees the reader (polkit), and the next session redirects it.
# the arguments of the FreeRDP that runs, one a line (in memory, not on its command line)
freerdp_args() {
  gssh 'p=$(pgrep -nx xfreerdp3) || exit 1
    sudo -n sh -c "for f in /proc/$p/fd/*; do case \$(readlink \$f) in */memfd:otr*) cat \$f ;; esac; done"'
}
redirects_readers() { freerdp_args | grep -qx /smartcard; }
with_session() {
  vm_type 'Prova-0300!'
  vm_key ret
  need 120 "a session on the server" rdp_session
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
}
scenario() {
  local args
  rdp_server
  VM_EXTRA=(--tablet) # its USB controller takes the reader too
  device bios "BROKER=10.0.2.2:$RDP_PORT" DEFAULT_USER=tester RDP_CERT=ignore LANGUAGE=en KEYBOARD=us SHUTDOWN_SECS=0
  signin_screen 330
  check "no PC/SC in the image" absent "test -e /usr/sbin/pcscd" gssh
  with_session
  args=$(freerdp_args)
  grep -qx /f <<<"$args" || fail "the arguments of FreeRDP could not be read"
  case $'\n'$args$'\n' in *$'\n/smartcard\n'*) fail "readers redirected without PC/SC" ;; esac
  check "no smart card errors in the session log" \
    absent "sudo -n grep -q SCARD_E /run/openthinrdp/kiosk/kiosk.log" gssh

  qmp device_add '{"driver":"usb-ccid","bus":"tab.0","id":"reader"}' >/dev/null || fail "the reader was not plugged in"
  need 600 "PC/SC installed by the service" gssh "sudo -n grep -q 'smartcard installed' /var/log/openthinrdp/events.log"
  need 60 "its socket listens" gssh 'test -S /run/pcscd/pcscd.comm'
  need 90 "the kiosk user sees the reader plugged in before PC/SC was there" \
    gssh 'sudo -n -u kiosk timeout 20 pcsc_scan -r | grep -q QEMU'

  docker exec "$RDP_CT" pkill -u tester openbox
  need 90 "session ended: the question to connect again" screen_has 'connect|switch off|shut down'
  vm_key ret
  signin_screen 90
  with_session
  need 30 "the next session redirects the reader" redirects_readers
  no_failed_units
  vm_off
}
