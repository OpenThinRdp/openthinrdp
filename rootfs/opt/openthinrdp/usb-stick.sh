#!/bin/sh
# The stick of a site written on a USB stick of this device (otr/usb/stick.py), for the manager: it runs this path over
# SSH
exec /opt/openthinrdp/run usb.stick "$@"
