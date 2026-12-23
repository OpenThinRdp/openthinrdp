#!/bin/bash
# Check, save and apply the settings of a file of KEY=value lines (otr/settings/save.py). Runs as root: from the
# settings page (otrd, for the kiosk), central-apply.sh, the first start.   save-config.sh <file> [--print] [--heal]
exec /opt/openthinrdp/run settings.save "$@"
