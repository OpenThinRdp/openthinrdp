#!/bin/sh
# 0.5.0: the kiosk of before runs it until its last session is over (install.sh); goes when FROM_MIN passes 0.5.0
exec /opt/openthinrdp/run health.selftest "$@"
