#!/bin/sh
# The manager runs this path over SSH (signing in with a PIN or a badge, otr/signin).
exec /opt/openthinrdp/run signin "$@"
