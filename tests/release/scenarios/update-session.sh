# limit=3600
# The update while a person is in a session (a device of a management folder, the major update released by the
# manager): the session stays, the new kiosk is loaded when it ends and nothing of the old one is left.
OLD_KIOSK="kiosk.sh ui.py browser.sh need.sh usb-eject.sh usb-hold.sh kiosk-after-session.sh"
old_kiosk_gone() { gssh "cd /opt/openthinrdp && for f in $OLD_KIOSK lib/kiosk-x.sh; do [ ! -e \$f ] || exit 1; done"; }
scenario() {
  local set pid
  rdp_server
  mapfile -t set < <(
    kept_settings
    managed_settings
    echo SHUTDOWN_SECS=0
  )
  throwaway_key
  mkdir -p "$S/share/updates" "$S/share/config"
  echo UPDATE_MAJOR=0.4.3 >"$S/share/config/common.conf"
  smb_share "$S/share"
  old_disk "$LAST_RELEASE" "${set[@]}"
  managed_disk "$DISK"
  # a USB stick in the device all along: the old kiosk holds it for the session
  truncate -s 64M "$S/usb.img"
  mkfs.vfat "$S/usb.img" >/dev/null || notrun "mkfs.vfat is missing"
  vm_start --fw bios --disk "$DISK" --usb "$S/usb.img" --tablet
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $LAST_RELEASE" version_is "$LAST_RELEASE"
  signin_screen 330
  session_on_it "a session on the old version"
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
  pid=$(session_pid)

  publish "$S/share/updates"
  check_now
  wait_update
  check "the session is still the same one" same_session "$pid"
  need 120 "the session still on the screen" screen_has 'OTR.?SESSION.?OK'
  no_failed_units

  docker exec "$RDP_CT" pkill -u tester openbox
  # the old kiosk asks first what to do; the new one is loaded once the person is back at its sign-in screen
  need 90 "the old kiosk says the session ended" screen_has 'session ended'
  vm_click_blue || fail "its button to connect again was not found"
  need 180 "the new kiosk runs" gssh "pgrep -f 'kiosk[.]main'"
  signin_screen 330
  need 90 "the scripts of the old kiosk are gone" old_kiosk_gone
  no_failed_units
  session_on_it "a session from the new kiosk"
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
  docker exec "$RDP_CT" pkill -u tester openbox
  vm_off

  # the same hardware at both starts: without the tablet the network adapter moves in its bus and changes name
  vm_start --fw bios --disk "$DISK" --usb "$S/usb.img" --tablet
  need 180 "ssh answers" vm_ssh true
  check "version $V" version_is "$V"
  network_is new
  updated_checks
  vm_off
}
