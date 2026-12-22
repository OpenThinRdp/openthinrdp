#!/bin/bash
# The settings of the management folder put to use (otr/settings/folder.py), from the last copies report.sh keeps. Runs as root.
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.settings.folder import main
sys.exit(main())'
