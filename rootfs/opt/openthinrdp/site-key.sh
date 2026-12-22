#!/bin/bash
# The public keys of the site, sent by the manager over SSH (otr/site_key.py).
exec python3 -I -c 'import sys
sys.path.insert(0, "/opt/openthinrdp")
from otr.site_key import main
sys.exit(main(sys.argv[1:]))' "$@"
