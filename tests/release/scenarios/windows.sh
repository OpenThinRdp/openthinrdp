# limit=2400
# A session on a real Windows, as in an office: the password checked by Windows, its desktop, UDP, the network lost and
# back on the same session, the sign-out. The Windows is one made for tests: a file ($OTR_RT_WINDOWS, else
# ~/otr-windows.txt) with its address, a user of its Remote Desktop Users and the password.
# On it the privacy page of a first sign-in is off (the policy DisablePrivacyExperience): it would wait for a click.
scenario() {
  local host user password
  read -r host user password 2>/dev/null <"${OTR_RT_WINDOWS:-$HOME/otr-windows.txt}" ||
    notrun "no test Windows: \$OTR_RT_WINDOWS, a file with address, user and password"
  waitfor 120 timeout 3 bash -c "</dev/tcp/$host/3389" || notrun "the test Windows does not answer (switched off?)"
  device bios "BROKER=$host" "DEFAULT_USER=$user" RDP_CERT=ignore LANGUAGE=en KEYBOARD=us SHUTDOWN_SECS=0
  signin_screen
  vm_type "$password"
  vm_key ret
  # (the first sign-in of a user takes Windows minutes)
  need 400 "the desktop of Windows: a command answers in it" windows_answers

  vm_link off
  need 180 "network lost: the screen says it" screen_has 'reconnect|no network|connection lost|cable'
  vm_link on
  need 180 "network back: the same desktop, the command still there" screen_has "$MARK"
  # (the quality of a session, with its transport, is written from its thirtieth second on)
  sleep 90

  vm_type logoff
  vm_key ret
  need 120 "signed out: the device asks what to do" screen_has 'switch off|connect again|connect$'
  gssh "sudo -n grep 'session quality' /var/log/openthinrdp/events.log"
  check "the session was over UDP" gssh "sudo -n grep -q 'session quality .* over UDP' /var/log/openthinrdp/events.log"
}
# a command window opened with Win+R, black on white: what it writes is read on the screen
MARK='OTR.{0,3}WINDOWS.{0,3}OK' # (the reading of the picture puts spaces of its own)
windows_answers() {
  screen_has "$MARK" && return
  # never typed on the sign-in screen: it would be wrong passwords, and Windows locks the user
  gssh pgrep -x xfreerdp3 || return
  vm_key meta_l-r
  sleep 3
  vm_type "cmd /t:f0 /k echo OTR.WINDOWS.OK"
  vm_key ret
  sleep 5
  screen_has "$MARK"
}
