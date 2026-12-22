#!/bin/bash
# The hardware and system test of this device (otr/health/selftest.py). Runs as root.   selftest.sh [--save]
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.health.selftest import main
sys.exit(main(sys.argv[1:]))' "$@"
