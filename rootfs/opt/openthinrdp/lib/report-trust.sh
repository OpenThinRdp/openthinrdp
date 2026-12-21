# What the device takes from config\ of the management folder, and on what terms: the signature helpers (sig_ok, signed_ok,
# gone_keep, take, once...), the signed manifest and the mode (free, sig, manifest or hold) the other report_* parts work in.
# Part of report.sh, sourced by it: the code is run as report.sh runs it (same variables), by calling report_trust.
report_trust(){
    # central settings -> local copies (= last good ones). If the folder answers and a file is gone, those keys are no
    # longer managed centrally. Groups are folders: config\groups\<group>\_group.conf (the settings of the group) and
    # the files of its devices, config\groups\<group>\<hostname>.conf; moving the file of a device to another folder
    # moves it to that group. A device whose file is not in a group folder: its DEVICE_GROUP, else the group named as
    # the account of the management folder, when that folder exists; its own file then in config\<hostname>.conf.
    # Signed central configuration (CONFIG_SIGNED=required, from a signed common.conf): every file needs its .sig, made
    # by the manager with the key of the site this device has (update-key.asc). One without, or with a wrong one, is
    # not taken: its last good copy stays, said once. A missing file does not release its settings either, so deleting
    # a file is no way around the signature: only a signed file changes the settings.
    SIGNED=0; [ "$(cfg CONFIG_SIGNED)" = required ] && SIGNED=1; SK=$OTR_ETC/update-key.asc; MANV=""; declare -gA MAN=()
    # sig_ok: really signed with the key of the site; site_signed: that, or the very file a valid manifest lists;
    # signed_ok <copy> <path in the folder>: as the settings want it (anything without CONFIG_SIGNED), WHY says why not
    # (and its post-quantum signature, <file>.mldsa, as lib/common.sh pq_check wants it: once this device has the
    # post-quantum key of the site, and always once the folder brought a good one)
    sig_ok(){ sig_verify "$1.sig" "$1" "$SK" || { PQWHY=""; return 1; }
      pq_check config "$1" "$OTR_PQ_SITE"; }
    listed_ok(){ [ -n "${MANV-}" ] && [ -n "${2-}" ] && [ -n "${MAN[$2]-}" ] && [ "${MAN[$2]}" = "$(sha256sum < "$1" | cut -c1-64)" ]; }
    site_signed(){ sig_ok "$1" || listed_ok "$1" "${2-}"; }
    signed_ok(){ [ $SIGNED = 0 ] && return 0
      if [ -z "${MANV-}" ]; then WHY="is not signed with the site key"; sig_ok "$1" && return 0; [ -z "${PQWHY-}" ] || WHY="is signed, but $PQWHY"; return 1; fi
      listed_ok "$1" "${2-}" && return 0
      if [ -n "${2-}" ] && [ -n "${MAN[$2]-}" ]; then WHY="is not the file the signed manifest lists (another sha256)"
      else WHY="is not in the signed manifest"; fi; return 1; }
    # a file gone from the folder: its last copy stays with signing on, unless a valid manifest leaves it out (a file
    # removed by the manager); one the manifest lists but the folder lacks is a folder copied in part: kept
    gone_keep(){ [ $SIGNED = 1 ] || return 1; [ -n "${MANV-}" ] || return 0; [ -n "${1-}" ] && [ -n "${MAN[$1]-}" ]; }
    unsigned(){ local m t; m=$OTR_LIB/unsigned-$(printf '%s' "$1" | md5sum | cut -c1-8)
      if [ "${2-}" = ok ]; then rm -f "$m"; return 0; fi
      t="central configuration: $1 ${WHY:-is not signed with the site key}: not taken, the last good settings stay"
      [ "$(cat "$m" 2>/dev/null)" = "$t" ] || { printf '%s\n' "$t" > "$m"; ev "$t"; }; }
    # said once until the message changes (every report would repeat it); once <key> "" forgets it
    once(){ local m; m=$OTR_LIB/said-$(printf '%s' "$1" | md5sum | cut -c1-8)
      if [ -z "$2" ]; then rm -f "$m"; return 0; fi
      [ "$(cat "$m" 2>/dev/null)" = "$2" ] || { printf '%s\n' "$2" > "$m"; ev "$2"; }; }
    # Every file taken from the folder is copied first into a directory of root, and checked and used there: a file
    # checked on the share and read again from it could be another one by then. take <path in the folder> prints the
    # copy (its .sig next to it); 1 when it cannot be copied (the last good one stays).
    PRIV=$(mktemp -d /run/openthinrdp-take.XXXXXX); chmod 700 "$PRIV"; trap 'umount "$MNT" 2>/dev/null; rm -rf "$PRIV"' EXIT
    take(){ local d; d=$PRIV/$(printf '%s' "$1" | tr '/' '_'); rm -f "$d" "$d.sig" "$d.mldsa"
      cp "$MNT/$1" "$d" 2>/dev/null || return 1; [ ! -f "$MNT/$1.sig" ] || cp "$MNT/$1.sig" "$d.sig" 2>/dev/null; [ ! -f "$MNT/$1.mldsa" ] || cp "$MNT/$1.mldsa" "$d.mldsa" 2>/dev/null; echo "$d"; }
    # The signed manifest (config\MANIFEST.conf and its .sig): every file of config\ with its sha256,
    # signed together with the key of the site, and a SERIAL that only grows. With signing required and a valid
    # manifest, a file is taken only as the manifest lists it (path and sha256), and one the manifest leaves out is
    # removed; an older manifest is never taken again. Signing required is sticky (signed.required): only a valid
    # manifest saying off, or, before any manifest was taken, a common.conf signed with the key of the site that says
    # CONFIG_SIGNED=off, turns it off. A device that took a manifest once and finds none valid takes nothing of
    # config\: every last good copy stays. A device that never took one checks the .sig of every file as before.
    man_read(){ local f=$1 line n=0 fmt="" ser="" cs="" last re_f='^FILE ([0-9a-f]{64}) (config/[A-Za-z0-9._/-]+)$'
      [ "$(stat -c %s "$f")" -le 1048576 ] || { MWHY="larger than 1 MB"; return 1; }
      sig_ok "$f" || { MWHY=${PQWHY:-not signed with the key of the site}; return 1; }
      while IFS= read -r line || [ -n "$line" ]; do
        n=$((n + 1)); line=${line%$'\r'}
        case $line in ''|'#'*) continue ;; FORMAT=*) fmt=${line#FORMAT=} ;; SERIAL=*) ser=${line#SERIAL=} ;; CONFIG_SIGNED=*) cs=${line#CONFIG_SIGNED=} ;;
          FILE\ *) [[ $line =~ $re_f ]] && [[ /${BASH_REMATCH[2]}/ != */../* ]] || { MWHY="line $n not understood"; return 1; }
                   MAN[${BASH_REMATCH[2]}]=${BASH_REMATCH[1]} ;;
          *) MWHY="line $n not understood"; return 1 ;;
        esac
      done < "$f"
      [ "$fmt" = 1 ] || { MWHY="format ${fmt:-missing} not known by this version"; return 1; }
      [[ $ser =~ ^[0-9]{1,15}$ ]] || { MWHY="SERIAL missing or not a number"; return 1; }
      [[ $cs =~ ^(required|off)$ ]] || { MWHY="CONFIG_SIGNED missing or not required/off"; return 1; }
      last=$(cat "$OTR_LIB/manifest.serial" 2>/dev/null); [[ $last =~ ^[0-9]{1,15}$ ]] || last=0
      [ $((10#$ser)) -ge $((10#$last)) ] || { MWHY="older than the one already taken (SERIAL $((10#$ser)) < $((10#$last)))"; return 1; }
      MSER=$((10#$ser)); MCS=$cs; }
    MCS=""; MSER=""; MWHY="it cannot be copied"
    if [ -f "$MNT/config/MANIFEST.conf" ]; then
      if mf=$(take config/MANIFEST.conf) && man_read "$mf"; then
        MANV=1; echo "$MSER" > "$OTR_LIB/manifest.serial"; touch "$OTR_LIB/manifest.seen"
        if [ "$MCS" = required ]; then touch "$OTR_LIB/signed.required"; else rm -f "$OTR_LIB/signed.required"; fi
        for k in "${!MAN[@]}"; do printf '%s %s\n' "${MAN[$k]}" "$k"; done > "$PRIV/manifest.tab"
        once manifest ""
      else MAN=(); once manifest "central configuration: the manifest of the folder (config\\MANIFEST.conf) not taken: $MWHY"; fi
    fi
    # signing required: the sticky mark, or the central settings (a manifest saying off is not undone by the settings
    # it is about to replace)
    csreq(){ tr -d '\r' < "$1" 2>/dev/null | grep -qiE '^[[:space:]]*CONFIG_SIGNED[[:space:]]*=[[:space:]]*required[[:space:]]*$'; }
    CSR=0; { [ "$(cfg CONFIG_SIGNED)" = required ] || csreq "$OTR_LIB/central-common.conf"; } && CSR=1
    [ $CSR = 1 ] && [ "$MCS" != off ] && touch "$OTR_LIB/signed.required"
    SIGNED=$CSR; [ -f "$OTR_LIB/signed.required" ] && SIGNED=1
    MODE=free; [ $SIGNED = 1 ] && MODE=sig; [ $SIGNED = 1 ] && [ -n "${MANV-}" ] && MODE=manifest
    if [ $SIGNED = 1 ] && [ -z "${MANV-}" ] && [ -f "$OTR_LIB/manifest.seen" ]; then
      MODE=hold; take(){ return 1; }
      once manifest-hold "central configuration: signing required and no valid manifest in the folder: nothing taken, the last good settings stay"
    else once manifest-hold ""; fi
    if [ "$MODE" = manifest ]; then
      miss=$(for k in "${!MAN[@]}"; do [ -f "$MNT/$k" ] || echo "$k"; done | sort | head -5 | tr '\n' ' ')
      once manifest-missing "${miss:+central configuration: in the signed manifest but not in the folder, their last copies kept: $miss}"
    fi
}
