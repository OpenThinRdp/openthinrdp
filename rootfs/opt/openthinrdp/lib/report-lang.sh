# The languages of the management folder (config\lang\xx.txt), checked and copied for the device.
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_lang.
report_lang(){
    # Languages of the management folder (config\lang\xx.txt: the one file of a language, as translations/ has
    # it), before the settings that may choose one: for the language list and LANGUAGE, read as text and never run
    # (lib/common.sh). Taken only when otr_lang_check finds nothing but texts (the reason in the events otherwise, and a
    # copy taken before goes); with CONFIG_SIGNED=required only signed ones. A language of the image is replaced only by
    # a file signed with the key of the site (or the same text): whoever can write in the folder must not change the
    # words of the device's own languages. Without CR and BOM, so a copy of an image's file is "signed". A file gone
    # from the folder goes from the device too (back to the image's language, or English), but not with
    # CONFIG_SIGNED=required: only a signed file changes it then.
    # Copies of the old form (xx.sh, KEY="text") are not read, and are removed.
    mkdir -p "$OTR_LANG_USER"; rm -f "$OTR_LANG_USER"/*.sh
    for f in "$MNT"/config/lang/*.txt; do
      [ -f "$f" ] || continue; c=$(basename "$f" .txt)
      [[ $c =~ ^[a-z]{2}$ ]] && [ "$c" != en ] || continue
      lf=$(take "config/lang/$c.txt") || continue
      if ! signed_ok "$lf" "config/lang/$c.txt"; then unsigned "config/lang/$c.txt"; continue; fi
      unsigned "config/lang/$c.txt" ok
      sed '1s/^\xEF\xBB\xBF//' "$lf" | tr -d '\r' > "$OTR_LANG_USER/.$c.new"
      if [ -f "$OTR/lang/$c.txt" ] && ! site_signed "$lf" "config/lang/$c.txt" && ! cmp -s "$OTR_LANG_USER/.$c.new" "$OTR/lang/$c.txt"; then
        rm -f "$OTR_LANG_USER/.$c.new" "$OTR_LANG_USER/$c.txt"; once "lang-$c" "language $c: a language of the image is replaced only by a signed file"; continue
      fi
      if ! why=$(otr_lang_check "$lf" "$c"); then
        rm -f "$OTR_LANG_USER/.$c.new" "$OTR_LANG_USER/$c.txt"; once "lang-$c" "language $c from the management folder refused: $why"; continue
      fi
      once "lang-$c" ""
      if cmp -s "$OTR_LANG_USER/.$c.new" "$OTR_LANG_USER/$c.txt"; then rm -f "$OTR_LANG_USER/.$c.new"
      else chmod 644 "$OTR_LANG_USER/.$c.new"; mv -f "$OTR_LANG_USER/.$c.new" "$OTR_LANG_USER/$c.txt"
        ev "language $c from the management folder$(otr_lang_signed "$c" || site_signed "$lf" "config/lang/$c.txt" || echo ' (not signed)')"
        [ -z "$why" ] || ev "language $c: ${why//$'\n'/; }"
      fi
    done
    for f in "$OTR_LANG_USER"/*.txt; do
      [ -f "$f" ] || continue; c=$(basename "$f" .txt)
      [ -f "$MNT/config/lang/$c.txt" ] || gone_keep "config/lang/$c.txt" || { rm -f "$f"; ev "language $c removed from the management folder"; }
    done
}
