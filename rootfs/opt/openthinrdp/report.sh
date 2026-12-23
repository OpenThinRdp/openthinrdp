#!/bin/bash
# Status of this device in the management folder, and everything that comes back from it (otr/report/run.py). Runs as
# root.
exec /opt/openthinrdp/run report.run "$@"
