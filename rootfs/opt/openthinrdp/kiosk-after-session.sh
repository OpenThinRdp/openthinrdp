#!/bin/bash
# The kiosk of before 0.5.0 (kiosk.sh) replaced by the one an update installed (install.sh, in a unit of its own), as
# soon as no session is open: however long (a working day is 8 hours or more), never the session of a person at work. A
# device that switches off at the end of the session is left alone, it starts with the new kiosk anyway.
. /opt/openthinrdp/lib/common.sh
# 1 is pgrep's "none": a pgrep that could not look does not end the session of a person
session() {
  pgrep -x xfreerdp3 >/dev/null
  [ $? != 1 ]
}
! session || ev "software update: waiting for the session to end before the new kiosk is loaded"
while :; do
  while session; do sleep 2; done
  for _ in $(seq 7200); do
    [ ! -f $OTR_KRUN/openthinrdp-poweroff-pending ] || exit 0
    # back at the sign-in screen, a new connection, or X gone with the session
    ! pgrep -f -- '--class=OtrLogin' >/dev/null && ! session && pgrep -x Xorg >/dev/null || break
    sleep 1
  done
  session || break # a session opened meanwhile is waited for too
done
ev "software update: new kiosk loaded"
pkill -x Xorg
for _ in $(seq 50); do
  pgrep -x Xorg >/dev/null || break
  sleep 0.1
done
systemctl start openthinrdp-session.service # its Restart= does it, unless it was stopped
