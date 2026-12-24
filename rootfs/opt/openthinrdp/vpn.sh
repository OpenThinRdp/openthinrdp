#!/bin/sh
# The VPN (otr/net/vpn.py), for the manager: it runs this path over SSH
case ${1-} in
  psk) ;; # the manager looks for this very line before it sends a pre-shared key: without it, "too old"
esac
exec /opt/openthinrdp/run net.vpn "$@"
