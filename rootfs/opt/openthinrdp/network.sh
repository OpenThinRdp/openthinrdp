#!/bin/bash
# The switch of a device from ifupdown to systemd-networkd, and back (otr/net/migrate.py). Runs as root.
#   network.sh boot | recover | status
exec /opt/openthinrdp/run net.migrate "$@"
