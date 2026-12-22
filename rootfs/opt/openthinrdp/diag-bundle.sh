#!/bin/bash
# The diagnostics of this device in one file (otr/health/bundle.py). Runs as root.
#   diag-bundle.sh requested|device|watchdog|power-off
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.health.bundle import main
sys.exit(main(sys.argv[1:]))' "$@"
