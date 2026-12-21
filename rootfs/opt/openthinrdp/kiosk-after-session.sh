#!/bin/bash
# Started by an update installed while a remote session was open (install.sh): the running kiosk is still the old
# one. As soon as that session is over and the device is back to the sign-in screen, or a new connection starts,
# the X session is restarted with the new kiosk, so the next connection already has the new version. A device
# that switches off at the end of the session is left alone (the kiosk says so in its folder, $OTR_KRUN): it starts
# with the new kiosk anyway.
. /opt/openthinrdp/lib/common.sh
# the session of now: at most 2 hours (a FreeRDP that never ends must not hold the new kiosk back for ever)
ev "software update: waiting for the session to end before the new kiosk is loaded"
for i in $(seq 1 "${OTR_AFTER_WAIT:-3600}"); do pgrep -x xfreerdp3 >/dev/null || break; sleep 2; done
pgrep -x xfreerdp3 >/dev/null && ev "software update: the session did not end in 2 hours, the new kiosk is loaded anyway"
for i in $(seq 1 7200); do
  [ -f $OTR_KRUN/openthinrdp-poweroff-pending ] && exit 0
  # back to the sign-in screen, a new connection, or X gone with the session (nothing left to wait for)
  if pgrep -f -- '--class=OtrLogin' >/dev/null || pgrep -x xfreerdp3 >/dev/null || ! pgrep -x Xorg >/dev/null; then
    ev "software update: new kiosk loaded after the session"
    otr_session_restart
    exit 0
  fi
  sleep 1
done
