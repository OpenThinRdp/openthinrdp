#!/bin/bash
# The hardware and system test of this device (otr/health/selftest.py). Runs as root.   selftest.sh [--save]
exec /opt/openthinrdp/run health.selftest "$@"
