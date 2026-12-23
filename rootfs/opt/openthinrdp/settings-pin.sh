#!/bin/bash
# The PIN of the settings, checked for the kiosk account (otr/settings/pin.py). Runs as root (otrd, bt.sh).
#   settings-pin.sh check   the PIN typed on stdin (one line, never an argument): prints ok, wrong or locked
exec /opt/openthinrdp/run settings.pin "$@"
