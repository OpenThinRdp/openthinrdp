#!/bin/bash
# The start of the X session of the kiosk: X runs Openbox, Openbox runs this file (openbox --startup, ~/.bash_profile).
# Started directly, never through sh: Debian's openbox-session and /etc/xdg/openbox/autostart run with dash, and
# lib/common.sh is bash since 0.4.0 (#270: sourced by dash it stopped and X kept the us keyboard).
. /opt/openthinrdp/lib/common.sh
xset s off -dpms s noblank &
setxkbmap "$(otr_keyboard)" &
exec /opt/openthinrdp/kiosk.sh
