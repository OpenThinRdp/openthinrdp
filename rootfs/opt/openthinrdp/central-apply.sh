#!/bin/bash
# The settings of the management folder put to use (otr/settings/folder.py), from the last copies report.sh keeps. Runs
# as root.
exec /opt/openthinrdp/run settings.folder "$@"
