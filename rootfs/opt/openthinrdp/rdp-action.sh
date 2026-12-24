#!/bin/sh
# FreeRDP's action script (otr/rdp_action.py): it takes a program, not one with arguments of its own.
exec /opt/openthinrdp/run rdp_action "$@"
