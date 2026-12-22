#!/bin/bash
# The switch of a device from ifupdown to systemd-networkd, and back (otr/net/migrate.py). Runs as root.
#   network.sh boot | recover | status
. /opt/openthinrdp/lib/common.sh
otr_py net.migrate "$@"
