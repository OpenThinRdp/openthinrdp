#!/bin/bash
# The signed software updates (otr/updates): their check, by the report, and their install, in a unit of its own. Runs
# as root.
exec /opt/openthinrdp/run updates.main "$@"
