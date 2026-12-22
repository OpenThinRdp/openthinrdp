#!/bin/bash
# 802.1X on the cable (otr/net/dot1x.py):   dot1x.sh run IF | apply | status | password | client | wait IF | stop IF
. /opt/openthinrdp/lib/common.sh
otr_py net.dot1x "$@"
