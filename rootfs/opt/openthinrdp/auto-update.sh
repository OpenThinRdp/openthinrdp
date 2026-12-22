#!/bin/bash
# The signed software updates (otr/updates): their check, by the report, and their install, in a unit of its own. Runs as root.
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.updates.main import main
sys.exit(main(sys.argv[1:]))' "$@"
