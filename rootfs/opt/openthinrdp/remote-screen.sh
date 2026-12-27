#!/bin/sh
# The manager runs this path over SSH (the screen in its browser, otr/remote_screen).
exec /opt/openthinrdp/run remote_screen "$@"
