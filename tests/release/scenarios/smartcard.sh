# limit=2400
# A smart card reader plugged in for the first time (the CCID reader of QEMU, a "Gemalto ... [CCID Interface]") while the device is on: before it, the
# session redirects no reader; the service installs PC/SC from the Debian mirror (as root, nothing asked to the kiosk),
# the kiosk user sees the reader (polkit), and the next session redirects it.
# the arguments of the last FreeRDP started, one a line: FreeRDP reads them from memory and closes it, so the VM has
# in its PATH a xfreerdp3 that keeps a copy (of this test only: the password is among them) and runs the real one
keep_args() {
  printf '%s\n' '#!/bin/sh' 'for a; do case $a in /args-from:fd:*) cat "/proc/self/fd/${a##*:}" >/tmp/freerdp-args ;; esac; done' \
    'exec /usr/bin/xfreerdp3 "$@"' | vm_ssh "sudo -n install -m 755 /dev/stdin /usr/local/bin/xfreerdp3"
}
freerdp_args() { gssh 'sudo -n cat /tmp/freerdp-args'; }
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
  keep_args || fail "the copy of the arguments could not be set up"
  with_session
  args=$(freerdp_args)
  grep -qx /f <<<"$args" || fail "the arguments of FreeRDP could not be read"
  case $'\n'$args$'\n' in *$'\n/smartcard\n'*) fail "readers redirected without PC/SC" ;; esac
  check "no smart card errors in the session log" \
    absent "sudo -n grep -q SCARD_E /run/openthinrdp/kiosk/kiosk.log" gssh

  qmp device_add '{"driver":"usb-ccid","bus":"tab.0","id":"reader"}' >/dev/null || fail "the reader was not plugged in"
  need 600 "PC/SC installed by the service" gssh "sudo -n grep -q 'smartcard installed' /var/log/openthinrdp/events.log"
  need 60 "its socket listens" gssh 'test -S /run/pcscd/pcscd.comm'
  waitfor 90 gssh 'sudo -n -u kiosk timeout 20 pcsc_scan -r | grep -q CCID' || {
    gssh 'echo "- as kiosk:"; sudo -n -u kiosk timeout 20 pcsc_scan -r 2>&1; echo "- as root:"; sudo -n timeout 20 pcsc_scan -r 2>&1
      systemctl status pcscd.socket pcscd.service --no-pager 2>&1; journalctl -u pcscd --no-pager | tail -30; lsusb
      ls -lR /dev/bus/usb; id pcscd; cat /etc/udev/rules.d/*openthinrdp*usb* 2>/dev/null; udevadm info /dev/bus/usb/*/00[2-9] 2>/dev/null | grep -E "DEVNAME|PCSC|INTERFACES|MODEL=|TAGS"' || true
    fail "the kiosk user does not see the reader plugged in before PC/SC was there"
  }
  say "ok: the kiosk user sees the reader plugged in before PC/SC was there"

  docker exec "$RDP_CT" pkill -u tester openbox
  need 90 "session ended: the question to connect again" screen_has 'connect|switch off|shut down'
  vm_key ret
  signin_screen 90
  with_session
  need 30 "the next session redirects the reader" redirects_readers
  no_failed_units
  vm_off
}
