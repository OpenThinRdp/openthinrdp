# status\SUMMARY.csv (one line per device) and the sessions open on the other devices, for the kiosk.
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_summary.
report_summary(){
    # status\SUMMARY.csv: one line per device, rewritten by whoever reports (atomic write). In status\ because
    # that is the only folder the devices need to write to (docs/management.md#account)
    NOW=$(date +%s)
    {
      printf '\xEF\xBB\xBF'
      echo "STATE;HOSTNAME;IP;MAC;NETWORK;DEFAULT_USER;SESSION;UPDATED;TIME_SYNC;MONITORS;FAILED_UNITS;SOFTWARE;FREERDP;CENTRAL_CONFIG"
      # every cell quoted, and one that starts with = + - @ gets an apostrophe (a spreadsheet would read a formula)
      cell(){ local v=$1; case $v in [=+@-]*) v="'$v" ;; esac; printf '"%s"' "${v//\"/\"\"}"; }
      for f in "$MNT"/status/*.txt; do
        [ -f "$f" ] || continue
        g(){ kv "$1" "$f" | tr -d ';'; }
        A=$(g UPDATED); T=$(date -d "$A" +%s 2>/dev/null || echo 0); MIN=$(( (NOW - T) / 60 ))
        FS=$(g FAILED_UNITS)
        if [ $MIN -gt 15 ]; then S="NOT UPDATED for $MIN min (off or offline)"
        elif [ -n "$FS" ] && [ "$FS" != none ]; then S="FAILED units"
        else S="ok"; fi
        l=""; for v in "$S" "$(g HOSTNAME)" "$(g IP)" "$(g MAC)" "$(g NETWORK)" "$(g DEFAULT_USER)" "$(g SESSION)" "$A" "$(g TIME_SYNC)" "$(g MONITORS)" "$FS" "$(g SOFTWARE)" "$(g FREERDP)" "$(g CENTRAL_CONFIG)"; do l+=";$(cell "$v")"; done
        echo "${l#;}"
      done
    } > "$MNT/status/.SUMMARY.$H.tmp" && mv -f "$MNT/status/.SUMMARY.$H.tmp" "$MNT/status/SUMMARY.csv"
    # sessions open on the OTHER devices, for the "already active" warning of the kiosk:
    # user (lowercase, no domain)|hostname|IP, only from reports sent in the last 10 minutes (a device
    # switched off abruptly does not block anybody). The kiosk reads it locally: no wait for the share.
    for f in "$MNT"/status/*.txt; do
      [ -f "$f" ] || continue
      g(){ kv "$1" "$f"; }
      [ "$(g HOSTNAME)" = "$H" ] && continue
      T=$(date -d "$(g UPDATED)" +%s 2>/dev/null || echo 0); [ $(( (NOW - T) / 60 )) -le 10 ] || continue
      u=$(g SESSION | sed -n 's/^active (\(.*\))$/\1/p' | tr 'A-Z' 'a-z' | sed 's/^.*\\//; s/@.*//')
      [ -n "$u" ] && echo "$u|$(g HOSTNAME)|$(g IP | cut -d/ -f1)"
    done > "$OTR_LIB/sessions-elsewhere.new" && chmod 644 "$OTR_LIB/sessions-elsewhere.new" &&
      mv -f "$OTR_LIB/sessions-elsewhere.new" "$OTR_LIB/sessions-elsewhere"
}
