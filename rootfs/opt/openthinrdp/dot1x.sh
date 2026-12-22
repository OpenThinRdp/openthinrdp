#!/bin/bash
# 802.1X on the cable (otr/net/dot1x.py):   dot1x.sh run IF | apply | status | password | client | wait IF | stop IF
exec /opt/openthinrdp/run net.dot1x "$@"
