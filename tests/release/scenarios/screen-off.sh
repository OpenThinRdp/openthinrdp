# limit=2400
# The screen switches off when nobody uses the device (SCREEN_OFF_MINUTES), comes back with a key that reaches no
# field, and never switches off during a session. (The monitor's own sleep needs a real one: docs/release-checklist.md.)
screen_black() { vm_shot ocr && [ "$(convert "$S/ocr.png" -format '%[fx:mean<0.01]' info:)" = 1 ]; }
scenario() {
  rdp_server
  device bios "BROKER=10.0.2.2:$RDP_PORT" RDP_CERT=ignore LANGUAGE=en KEYBOARD=us DEFAULT_USER=tester \
    SCREEN_OFF_MINUTES=1
  signin_screen 330
  need 150 "the screen switched off after a minute without input" screen_black
  vm_key ret
  need 30 "a key brings the screen back" screen_has 'sign.?in|remote desktop'
  # had the key reached the field, the screen would say the password is missing, or refused
  check "the key that woke it pressed nothing" no_error
  vm_type 'Prova-0300!'
  vm_key ret
  need 120 "then a session as usual" rdp_session
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
  sleep 100
  check "the screen stays on during a session" screen_has 'OTR.?SESSION.?OK'
  vm_off
}
no_error() { screen_has 'remote desktop' && ! screen_has 'invalid user name|password expired|wrong password'; }
