#!/bin/sh
# The manager runs this path over SSH (802.1X, otr/net/dot1x.py); the kiosk of before 0.5.0 too.
exec /opt/openthinrdp/run net.dot1x "$@"
