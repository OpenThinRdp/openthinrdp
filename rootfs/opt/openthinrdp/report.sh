#!/bin/bash
# Status of this device in the management folder, and everything that comes back from it (otr/report/run.py). Runs as root.
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.report.run import main
sys.exit(main())'
