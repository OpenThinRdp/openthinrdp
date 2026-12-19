#!/bin/bash
# The screen handed over from the boot picture to the kiosk, run by the kiosk as root through sudo, with one of
# two fixed words and nothing else (plymouth itself is never allowed to the kiosk account: with other arguments it
# runs commands as root):
#   release   right before the kiosk starts X: plymouth lets go of the screen, its picture still on it
#   quit      as soon as X takes connections: plymouth ends, its picture kept under X until the kiosk draws
# Both words are needed at those moments and not earlier (release before the session opens, quit before X starts):
# the screen would go back to the black text console for about two seconds, until the kiosk draws its background.
# Without plymouth running (a kiosk started again, a system without a boot picture) it does nothing.
pidof plymouthd >/dev/null 2>&1 || exit 0
case $1 in
  release) exec /usr/bin/plymouth deactivate ;;
  quit) exec /usr/bin/plymouth quit --retain-splash ;;
  *) echo "screen-handover.sh: release or quit" >&2; exit 2 ;;
esac
