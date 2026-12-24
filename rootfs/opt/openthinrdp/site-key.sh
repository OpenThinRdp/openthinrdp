#!/bin/sh
# The manager runs this path over SSH (the keys of the site, otr/site_key.py).
exec /opt/openthinrdp/run site_key "$@"
