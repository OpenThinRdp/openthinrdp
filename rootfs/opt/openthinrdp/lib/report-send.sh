# The status of this device and its diagnostics, put into the management folder (report.sh, with the folder mounted):
# status\<hostname>.txt, the event log, and the diagnostics asked by the manager (diag-bundle.sh).
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_send.
report_send(){
    mkdir -p "$MNT/status" 2>/dev/null
    # renamed from the settings: remove the files with the old name
    OLD=$(cat "$OTR_LIB/share-name" 2>/dev/null)
    [ -n "$OLD" ] && [ "$OLD" != "$H" ] && rm -f "$MNT/status/$OLD.txt" "$MNT/status/$OLD-events.log"
    # whole files only, the manager reads them at any moment: a copy under another name, put in place with one rename
    put(){ cp "$1" "$2.new" && mv -f "$2.new" "$2" || { rm -f "$2.new"; return 1; }; }
    # The status file goes at every run (the manager takes its time as "last seen"). The event log only when it changed
    # since the last copy to this folder, or the copy there is missing or of another size (a copy at every run would
    # change its time, and the manager would read it again every time). The stamp: the folder and the hash of the log sent.
    events_put(){ local d=$MNT/status/$H-events.log s
      [ -f "$OTR_EVENTS" ] || return 0
      s="$RS $(sha256sum < "$OTR_EVENTS" | cut -c1-64)"
      [ "$(cat "$OTR_LIB/events-sent" 2>/dev/null)" = "$s" ] && [ "$(stat -c %s "$d" 2>/dev/null)" = "$(stat -c %s "$OTR_EVENTS")" ] && return 0
      put "$OTR_EVENTS" "$d" && echo "$s" > "$OTR_LIB/events-sent"; }
    put "$OUT" "$MNT/status/$H.txt" && { events_put; echo "$H" > "$OTR_LIB/share-name"
      echo "$(date '+%F %T') sent to $RS" > "$LOG"; }
    # diagnostics (diag-bundle.sh): asked by the manager (diag\<hostname>.request newer than the last one answered),
    # then every file waiting here goes to diag\ of the folder (the 3 last sent stay on the device)
    if [ -f "$MNT/diag/$H.request" ] && [ "$MNT/diag/$H.request" -nt "$OTR_LIB/diag-request-done" ]; then
      # marked done only when the bundle was made; a failure is said once and the next report tries again
      if "$OTR/diag-bundle.sh" requested >/dev/null 2>&1; then touch "$OTR_LIB/diag-request-done"; rm -f "$OTR_LIB/diag-request-failed"
      elif [ ! -f "$OTR_LIB/diag-request-failed" ]; then touch "$OTR_LIB/diag-request-failed"; ev "diagnostics asked by the manager: the bundle could not be made, tried again at the next report"; fi
    fi
    for f in "$OTR_LIB"/diag/*.tar.gz; do
      [ -f "$f" ] || continue
      mkdir -p "$MNT/diag" "$OTR_LIB/diag/sent" 2>/dev/null
      if cp "$f" "$MNT/diag/" 2>/dev/null; then
        mv -f "$f" "$OTR_LIB/diag/sent/"; ls -t "$OTR_LIB"/diag/sent/*.tar.gz 2>/dev/null | tail -n +4 | xargs -r rm -f
        ev "diagnostics in the management folder: diag\\$(basename "$f")"
      fi
    done
}
