#!/bin/sh
# Signing in with a PIN or a badge (otr/signin), for the manager: it runs this path over SSH
exec /opt/openthinrdp/run signin "$@"
