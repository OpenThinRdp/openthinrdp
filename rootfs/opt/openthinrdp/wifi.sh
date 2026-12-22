#!/bin/bash
# The Wi-Fi page of the kiosk, root through sudo (otr/net/wifi.py):   wifi.sh scan | connect | known | forget
. /opt/openthinrdp/lib/common.sh
otr_py net.wifi "$@"
