#!/bin/bash
# The diagnostics of this device in one file (otr/health/bundle.py). Runs as root.
#   diag-bundle.sh requested|device|watchdog|power-off
exec /opt/openthinrdp/run health.bundle "$@"
