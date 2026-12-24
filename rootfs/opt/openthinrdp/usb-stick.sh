#!/bin/sh
# The manager runs this path over SSH (the stick of a site, otr/usb/stick.py).
exec /opt/openthinrdp/run usb.stick "$@"
