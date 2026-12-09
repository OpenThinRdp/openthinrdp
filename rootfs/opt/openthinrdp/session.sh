#!/bin/bash
# The X session of the kiosk, started by openthinrdp-session.service: X runs Openbox (its settings from
# /opt/openthinrdp/openbox-rc.xml, never from the home folder), Openbox runs this file. Bash, never sh (#270).
# "wait" (ExecStartPre): a new device takes its name from the MAC address at its first start (boot.sh); X must start
# after that, or no program could open the screen after the rename. At most 10 s: X always starts.
if [ "${1-}" = wait ]; then
  for i in $(seq 1 50); do [ -e /run/openthinrdp-name-ready ] && break; sleep 0.2; done
  exit 0
fi
. /opt/openthinrdp/lib/common.sh
# the start of X of before 0.4.3 in the home folder (the automatic login on tty1): nothing reads it any more
rm -f ~/.xinitrc ~/.config/openbox/rc.xml; grep -qs startx ~/.bash_profile && rm -f ~/.bash_profile
# Python of the screens without the user's own site folder (~/.local/lib/python3*): nothing the kiosk account could
# put in its home folder runs with them
export PYTHONNOUSERSITE=1
xset s off -dpms s noblank &
setxkbmap "$(otr_keyboard)" &
exec /opt/openthinrdp/kiosk.sh
