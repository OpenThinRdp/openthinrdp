# OpenThinRDP: paths and event log of the shell scripts of the device. Source it: . /opt/openthinrdp/lib/common.sh
OTR=/opt/openthinrdp
OTR_ETC=/etc/openthinrdp
OTR_LIB=/var/lib/openthinrdp
OTR_LOG=/var/log/openthinrdp
OTR_EVENTS=$OTR_LOG/events.log
# the files the kiosk writes for root (otr/device.py kiosk_file reads them)
OTR_KRUN=/run/openthinrdp/kiosk
# the hash of the PIN of the settings the image or a package brought, in a file of root (otr/settings/pin.py)
OTR_PIN_SITE=$OTR_ETC/settings-pin-site

# event log: one line per event, English, sent to the management folder with the report. Written under a lock of the
# file (flock), which the report takes too when it cuts the log: a line written meanwhile is never lost
ev() {
  local t
  printf -v t '%(%Y-%m-%d %H:%M:%S)T' -1
  {
    flock -w 5 9
    printf '%s %s\n' "$t" "$*" >&9
  } 9>>"$OTR_EVENTS" 2>/dev/null
}
