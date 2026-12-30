# limit=2400
# Sign-in with a PIN, on a TPM (emulated): once the free sign-in of the promise is over (taken away on the device),
# without the licence of the site the password is asked; with it, a person
# enrolled as the manager does it (without a domain: the Windows password sealed in the TPM), then the PIN alone opens
# the session; a wrong PIN opens nothing; with the licence gone the password is asked again. Badges and cards use the
# same path, typed by their reader: the reader itself is hardware (docs/release-checklist.md).
# the card of the sign-in screen with a PIN: its heading and the name of its field, alone on its line (the words of the
# screen, without it, are there with a password too; "PIN or badge not valid" is another screen)
pin_asked() {
  local text
  text=$(vm_text)
  grep -qiE 'remote desktop' <<<"$text" && grep -qE '^[^[:alnum:]]*PIN[^[:alnum:]]*$' <<<"$text"
}
# (the card of the sign-in screen is there, without the PIN)
no_pin() { screen_has 'remote desktop' && ! pin_asked; }
scenario() {
  rdp_server
  VM_EXTRA=(--tpm)
  device bios "BROKER=10.0.2.2:$RDP_PORT" RDP_CERT=ignore LANGUAGE=en KEYBOARD=us SIGNIN=pin DEFAULT_USER=tester
  need 330 "the sign-in screen drawn" screen_has 'sign.?in|remote desktop|PIN'
  licence_keys
  promise over
  licence_list no
  check "no licence for this site" licence_is no
  vm_off
  vm_start --fw bios --disk "$DISK" --tpm
  signin_screen 330
  check "without a licence the PIN is not asked" no_pin
  need 180 "ssh answers" vm_ssh true
  licence_list yes
  licence_is yes || {
    gssh "sudo -n /opt/openthinrdp/signin-key.sh status; ls -l /etc/openthinrdp/license /etc/openthinrdp/update-key.asc
      date; cat /var/lib/openthinrdp/license-seen /opt/openthinrdp/BUILT"
    fail "the licence is active"
  }
  say "ok: the licence is active"
  printf '482915\nProva-0300!\n' | vm_ssh "sudo -n /opt/openthinrdp/signin-key.sh enroll person1 password tester" ||
    fail "the person could not be enrolled"
  say "ok: enrolled"
  # the screen of the PIN, as after the next start
  vm_off
  vm_start --fw bios --disk "$DISK" --tpm
  waitfor 330 pin_asked || {
    gssh "ls -la /dev/tpm*; sudo -n find /etc/openthinrdp/signin -ls
      sudo -n grep -rn SIGNIN /etc/openthinrdp --include=*.conf; sudo -n /opt/openthinrdp/signin-key.sh status
      journalctl -b -o short-monotonic | grep -iE 'tpm|openthinrdp-(session|secrets)' | head -40" || true
    fail "the PIN is not asked"
  }
  vm_type 111111
  vm_key ret
  need 60 "the wrong PIN is said" screen_has 'badge not valid'
  check "a wrong PIN opens no session" no_session
  vm_key ret
  need 90 "the PIN asked again" pin_asked
  vm_type 482915
  vm_key ret
  need 120 "the right PIN: a session on the server" rdp_session
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
  licence_list no
  check "the licence is not active any more" licence_is no
  vm_off
  vm_start --fw bios --disk "$DISK" --tpm
  signin_screen 330
  check "with the licence gone the PIN is not asked" no_pin
  # up to the end of February 2027 the same device, without a licence, asks the PIN
  if [ "$(date +%s)" -lt "$(sed -n 's/^FREE_BEFORE = //p' "$ROOT/rootfs/opt/openthinrdp/otr/licensing.py")" ]; then
    need 180 "ssh answers" vm_ssh true
    promise on
    licence_is yes || fail "the sign-in is free up to the end of February 2027"
    vm_off
    vm_start --fw bios --disk "$DISK" --tpm
    need 330 "without a licence, while it is free, the PIN is asked" pin_asked
  fi
  vm_off
}
