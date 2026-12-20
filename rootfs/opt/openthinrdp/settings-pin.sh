#!/bin/bash
# The PIN of the settings, checked for the kiosk account. Runs as root (sudo from the kiosk, see sudoers): the hash of the
# PIN is readable by root only (lib/common.sh), so the kiosk cannot reverse a short PIN at its leisure from a file it reads.
#   settings-pin.sh check   the PIN typed on stdin (one line, never an argument): prints ok (right, or no PIN set), wrong or
#                           locked. The lockout is the one of the scripts that check the PIN again (otr_pin_check): five wrong
#                           ones in a row, a minute without tries, longer at each new round. The right PIN also puts the
#                           salted form in place of an old plain hash.
. /opt/openthinrdp/lib/common.sh
[ "${1-}" = check ] || { echo "usage: settings-pin.sh check" >&2; exit 2; }
IFS= read -r -n 256 p || true
otr_pin_check "$p"
case $? in 0) echo ok ;; 2) echo locked ;; *) echo wrong ;; esac
exit 0
