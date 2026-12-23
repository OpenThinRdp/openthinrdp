#!/bin/bash
# The Wi-Fi page of the kiosk, as root through otrd (otr/net/wifi_page.py):   wifi.sh scan | connect | known | forget
exec /opt/openthinrdp/run net.wifi_page "$@"
