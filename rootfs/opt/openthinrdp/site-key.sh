#!/bin/bash
# The public keys of the site, sent by the manager over SSH (otr/site_key.py).
exec /opt/openthinrdp/run site_key "$@"
