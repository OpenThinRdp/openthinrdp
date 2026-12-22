#!/bin/bash
# The VPN (otr/net/vpn.py):   vpn.sh apply | check | status | pubkey | profile | auth | psk | openvpn-run|up|down
. /opt/openthinrdp/lib/common.sh
otr_py net.vpn "$@"
