# The certificates of the CAs the manager sends (config\ca\*.crt) into the trust store of the device.
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_ca.
report_ca(){
    # the certificates of the CAs the manager sends (config\ca\*.crt, Security > Enterprise CA; signed as the
    # settings): into the trust store of the system next to the ones of the image, as $OTR_ETC/ca/mgmt-*.crt, for
    # RDP_CERT=verify, 802.1X and the kiosk browser; gone from the folder = gone from the device
    # (one that cannot be copied or is not taken keeps the whole set as it is, as one the manifest lists and the
    # folder lacks: never fewer authorities because of a file that did not arrive)
    CANEW=""; CAKEEP=0; for c in "$MNT"/config/ca/*.crt; do [ -f "$c" ] || continue; cl=$(take "config/ca/${c##*/}") || { CAKEEP=1; continue; }
      if ! signed_ok "$cl" "config/ca/${c##*/}"; then unsigned "config/ca/${c##*/}"; CAKEEP=1; continue; fi; unsigned "config/ca/${c##*/}" ok
      openssl x509 -in "$cl" -noout 2>/dev/null && CANEW="$CANEW $cl"; done
    for k in "${!MAN[@]}"; do [[ $k == config/ca/*.crt ]] && [ ! -f "$MNT/$k" ] && [ $SIGNED = 1 ] && CAKEEP=1; done
    [ "$MODE" = hold ] && CAKEEP=1
    CAH=$(for c in $CANEW; do sha256sum < "$c"; done | sha256sum | cut -c1-64)
    if [ $CAKEEP = 0 ] && [ "$CAH" != "$(cat "$OTR_LIB/central-ca.hash" 2>/dev/null)" ]; then
      mkdir -p "$OTR_ETC/ca"; rm -f "$OTR_ETC"/ca/mgmt-*.crt
      for c in $CANEW; do n=${c##*/}; cp "$c" "$OTR_ETC/ca/mgmt-${n#config_ca_}"; done
      ca_trust "$(echo $CANEW | wc -w) from the manager"
      echo "$CAH" > "$OTR_LIB/central-ca.hash"
    fi
}
