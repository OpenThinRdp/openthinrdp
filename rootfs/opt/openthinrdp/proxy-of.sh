#!/bin/sh
# apt asks, for every address, whether to go through the proxy (PROXY): 55openthinrdp-proxy in apt.conf.d
exec /opt/openthinrdp/run proxy "$1"
