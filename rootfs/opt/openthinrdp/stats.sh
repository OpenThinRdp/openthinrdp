#!/bin/bash
# The anonymous data for the project (otr/stats.py, docs/privacy.md). Runs as root.   stats.sh [--print]
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.stats import main
sys.exit(main(sys.argv[1:]))' "$@"
