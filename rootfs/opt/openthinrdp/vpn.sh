#!/bin/sh
# The manager runs this path over SSH (the VPN, otr/net/vpn.py).
case ${1-} in
  psk) ;; # the manager looks for this very line before it sends a pre-shared key: without it, "too old"
esac
exec /opt/openthinrdp/run net.vpn "$@"
