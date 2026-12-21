# The central settings of the management folder (common.conf, the group, the file of this device) copied as the last good
# ones, the group it names, and the scheduled jobs (config\jobs.conf).
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_settings.
report_settings(){
    # the group folder that holds the file of this device: with a manifest in force, only one it lists (a copy of the
    # file put in the folder of another group does not move the device there)
    if [ "$MODE" = manifest ]; then HF=""
      for k in "${!MAN[@]}"; do [[ $k =~ ^config/groups/[^/]+/[^/]+$ ]] && [ "${k##*/}" = "$H.conf" ] && [ -f "$MNT/$k" ] && { HF=$MNT/$k; break; }; done
    else HF=$(ls "$MNT"/config/groups/*/"$H.conf" 2>/dev/null | head -1); fi
    if [ -n "$HF" ]; then G=$(basename "$(dirname "$HF")")
    else HF=$MNT/config/$H.conf; G=$(cfg DEVICE_GROUP)
      [ -n "$G" ] || G=$(kv username "$CRED" | tr 'A-Z' 'a-z'); fi
    GF=""; [[ $G =~ ^[A-Za-z0-9._-]{1,64}$ ]] && otr_name_ok "$G" && [ -f "$MNT/config/groups/$G/_group.conf" ] && GF=$MNT/config/groups/$G/_group.conf
    for p in "common:config/common.conf" "group:${GF#$MNT/}" "host:${HF#$MNT/}"; do
      n=${p%%:*}; r=${p#*:}; f=""
      if [ -n "$r" ] && [ -f "$MNT/$r" ]; then f=$(take "$r") || continue; fi
      if [ -n "$f" ] && ! signed_ok "$f" "$r"; then unsigned "$r"
      elif [ -n "$f" ]; then
        unsigned "$r" ok
        # 600: they may contain the Wi-Fi key
        ( umask 077; cp "$f" "$OTR_LIB/central-$n.conf.new" ) && mv -f "$OTR_LIB/central-$n.conf.new" "$OTR_LIB/central-$n.conf"
        [ $n = host ] && rm -f "$OTR_LIB/central-host.missing"
        # before any manifest: signing goes off only with a common.conf signed with the key of the site that says so
        # (a signed file of a device put in the place of common.conf, with no CONFIG_SIGNED line, leaves it on)
        [ $n = common ] && [ "$MCS" != off ] && csreq "$f" && touch "$OTR_LIB/signed.required"
        if [ $n = common ] && [ -f "$OTR_LIB/signed.required" ] && [ ! -f "$OTR_LIB/manifest.seen" ] && sig_ok "$f" &&
           tr -d '\r' < "$f" | grep -qiE '^[[:space:]]*CONFIG_SIGNED[[:space:]]*=[[:space:]]*off[[:space:]]*$'; then
          rm -f "$OTR_LIB/signed.required"; ev "central configuration: signing turned off by the signed common.conf"
        fi
      elif gone_keep "$r" && [ -f "$OTR_LIB/central-$n.conf" ]; then :
      elif [ $n = host ] && [ -f "$OTR_LIB/central-host.conf" ]; then
        # The file of this device was there and is not any more (moved by hand, a folder copied in part, a group
        # this version does not know): its last settings stay, said once. No exceptions = an EMPTY file (the manager
        # writes one), never a missing one: a missing file must not drop a default user or a kiosk.
        [ -f "$OTR_LIB/central-host.missing" ] || { ev "central configuration: no file of this device in the folder ($H.conf), its last settings kept"; touch "$OTR_LIB/central-host.missing"; }
      else rm -f "$OTR_LIB/central-$n.conf"; fi
    done
    central_keys_write
    # a language of the central settings with no file here: the device speaks English (save-config.sh), said once
    CL=$(cat "$OTR_LIB/central-common.conf" "$OTR_LIB/central-group.conf" "$OTR_LIB/central-host.conf" 2>/dev/null | tr -d '\r' | sed -n 's/^[[:space:]]*LANGUAGE[[:space:]]*=[[:space:]]*//p' | tail -1 | tr 'A-Z' 'a-z')
    if [[ $CL =~ ^[a-z]{2}$ ]] && ! otr_lang_file "$CL" >/dev/null; then
      once lang-missing "language $CL of the central settings: no file on this device (not in the image, not in config\\lang of the management folder), English used"
    else once lang-missing ""; fi
    # scheduled jobs (config\jobs.conf, schedule.sh runs them): signed as the settings are; gone from the folder = none
    JF=""; [ ! -f "$MNT/config/jobs.conf" ] || JF=$(take config/jobs.conf) || JF=keep
    if [ "$JF" = keep ]; then :
    elif [ -n "$JF" ] && ! signed_ok "$JF" config/jobs.conf; then unsigned config/jobs.conf
    elif [ -n "$JF" ]; then unsigned config/jobs.conf ok; cp "$JF" "$OTR_LIB/jobs.conf.new" && mv -f "$OTR_LIB/jobs.conf.new" "$OTR_LIB/jobs.conf"
    elif ! gone_keep config/jobs.conf; then rm -f "$OTR_LIB/jobs.conf"; fi
    if [ "$MODE" = hold ]; then :
    elif [ -n "$GF" ] || [[ $HF == */groups/* ]]; then echo "$G" > "$OTR_LIB/central-group-name"; else rm -f "$OTR_LIB/central-group-name"; fi
}
