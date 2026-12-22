#!/bin/bash
# Check, save and apply the settings of a file of KEY=value lines (otr/settings/save.py). Runs as root: from the settings
# page (sudo, kiosk account), central-apply.sh, the first start.   save-config.sh <file> [--print] [--heal]
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.settings.save import main
sys.exit(main(sys.argv[1:]))' "$@"
