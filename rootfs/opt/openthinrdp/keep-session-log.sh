#!/bin/bash
# At shutdown, before the kiosk stops (openthinrdp-keep-log.service): the log of FreeRDP is in /run and would be gone
# at the next start. Its end is kept as last-session.log, with the one of the attempt before.
# A FreeRDP still running here was switched off in a session instead of signing out: often because the session was
# frozen (the switch is then the only way out, and what FreeRDP was doing would be lost). Its threads and sockets
# go to session-hang.log first, and the event says so.
. /opt/openthinrdp/lib/common.sh
fp=$(pgrep -x xfreerdp3 | head -1)
if [ -n "$fp" ]; then
  hang_report "$fp"
  ev "power off with a session still open (FreeRDP $fp): its threads in session-hang.log, its log in last-session.log"
fi
{
  if [ -s "$OTR_KRUN/kiosk.log.prev" ]; then
    echo "=== the attempt before"
    kread kiosk.log.prev 300000
  fi
  if [ -s "$OTR_KRUN/kiosk.log" ]; then
    echo "=== the last session, until $(date '+%Y-%m-%d %H:%M:%S')"
    kread kiosk.log 2000000
  fi
} >"$OTR_LOG/last-session.log.new" || ev "last session log: could not be written to $OTR_LOG"
# nothing to keep (no session since the start): the one of before stays
if [ -s "$OTR_LOG/last-session.log.new" ]; then
  mv -f "$OTR_LOG/last-session.log.new" "$OTR_LOG/last-session.log"
else rm -f "$OTR_LOG/last-session.log.new"; fi
# a session still open at power off: the whole diagnostics, written here (diag/) and sent to the management folder by
# the next report; it has to fit in the stop time of the unit
[ -n "$fp" ] && { "$OTR/diag-bundle.sh" power-off >/dev/null 2>&1 ||
  ev "diagnostics at power off: the bundle was not finished"; }
exit 0
