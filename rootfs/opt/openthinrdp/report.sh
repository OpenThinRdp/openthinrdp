#!/bin/bash
# Status of this device in the management folder (MGMT_SHARE), and everything that comes back from it.
# Runs as root every 5 minutes, at boot and at every new event (openthinrdp-report.timer / .path).
#   status\<hostname>.txt          status (KEY=value) + last errors and events
#   status\<hostname>-events.log   event log
#   status\SUMMARY.csv             one line per device, rewritten by whoever reports
#   config\common.conf, config\<hostname>.conf, config\authorized_keys   central settings (central-apply.sh)
#   config\branding\, config\branding\<hostname>\   logo and background picture (branding.sh)
#   updates\                       signed updates (auto-update.sh)
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/netif.sh"
. "$OTR/lib/secrets.sh"
. "$OTR/lib/usb.sh"
CRED=$(secret_path smb.cred)
LOG=$OTR_LOG/report.log
OUT=/run/openthinrdp-status.txt
MNT=/run/openthinrdp-share
mkdir -p "$OTR_LOG" "$OTR_LIB"
# one report at a time (a run by hand over SSH can overlap the timer's); the second one leaves at once
exec 8>"$OTR_LIB/report.lock"; flock -n 8 || exit 0

H=$(hostname)
IF=$(main_nic)
# the VPN first: outside the office the management folder is reached through it
[ "$(cfg VPN)" != off ] && "$OTR/vpn.sh" check
RS=$(cfg MGMT_SHARE)
SHARE=$(echo "$RS" | tr '\\' '/')
IPC=$(nic_ipv4 "$IF")
# no address on the main adapter: the one of the default route (the device is reachable there)
if [ -z "$IPC" ]; then R=$(route_nic); [ -n "$R" ] && IPC=$(nic_ipv4 "$R") && [ -n "$IPC" ] && IF=$R; fi
# a remote session open and its user (lib/common.sh otr_session)
INS=0; SU=$(otr_session) && INS=1
# the status file ($OUT): lib/report-status.sh
. "$OTR/lib/report-status.sh"

# event log: keep the last 2000 lines. The same file (its owner, the kiosk, writes it too), under the lock of ev
if [ -f "$OTR_EVENTS" ] && [ "$(wc -l < "$OTR_EVENTS")" -gt 3000 ]; then
  { flock -w 10 9 && tail -n 2000 "$OTR_EVENTS" > "$OTR_EVENTS.tmp" && cat "$OTR_EVENTS.tmp" > "$OTR_EVENTS"; } 9>>"$OTR_EVENTS"
  rm -f "$OTR_EVENTS.tmp"
fi

if [ -z "$RS" ]; then echo "$(date '+%F %T') no management folder: status only in $OUT" > "$LOG"
elif [ ! -f "$CRED" ]; then echo "$(date '+%F %T') no credentials in $CRED: status only in $OUT" > "$LOG"
else
  # root only: the folder holds the Wi-Fi key and the passwords of the site, and the files of every other device
  mkdir -p "$MNT"; mountpoint -q "$MNT" || chmod 700 "$MNT"
  mnt(){ cifs_mount "$SHARE" "$MNT" "$CRED" 2>>"$LOG"; }
  mountpoint -q "$MNT" || mnt
  # Right after boot (the first event starts this) the network may be up before names resolve: wait for the name of
  # the server up to 30 s and try once more, instead of reading the central settings only 5 minutes later
  if ! mountpoint -q "$MNT" && [ "$(cut -d. -f1 /proc/uptime)" -lt 180 ]; then
    sh=${SHARE#//}; sh=${sh%%/*}
    for _ in $(seq 15); do getent hosts "$sh" >/dev/null && break; sleep 2; done
    mnt
  fi
  if mountpoint -q "$MNT"; then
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
    # central settings -> local copies (= last good ones). If the folder answers and a file is gone, those keys are no
    # longer managed centrally. Groups are folders: config\groups\<group>\_group.conf (the settings of the group) and
    # the files of its devices, config\groups\<group>\<hostname>.conf; moving the file of a device to another folder
    # moves it to that group. A device whose file is not in a group folder: its DEVICE_GROUP, else the group named as
    # the account of the management folder, when that folder exists; its own file then in config\<hostname>.conf.
    # Signed central configuration (CONFIG_SIGNED=required, from a signed common.conf): every file needs its .sig, made
    # by the manager with the key of the site this device has (update-key.asc). One without, or with a wrong one, is
    # not taken: its last good copy stays, said once. A missing file does not release its settings either, so deleting
    # a file is no way around the signature: only a signed file changes the settings.
    SIGNED=0; [ "$(cfg CONFIG_SIGNED)" = required ] && SIGNED=1; SK=$OTR_ETC/update-key.asc; MANV=""; declare -A MAN=()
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
    if [ "$MODE" = hold ]; then :
    elif [ -n "$GF" ] || [[ $HF == */groups/* ]]; then echo "$G" > "$OTR_LIB/central-group-name"; else rm -f "$OTR_LIB/central-group-name"; fi
    # SSH keys of the administrators: config\authorized_keys, only well-formed public key lines.
    # Removed from the folder after being used = keys revoked: back to the keys built into the image,
    # kept aside the first time.
    [ -f "$OTR_LIB/authorized_keys.image" ] || { cp "$OTR_ETC/authorized_keys" "$OTR_LIB/authorized_keys.image" 2>/dev/null || : > "$OTR_LIB/authorized_keys.image"; }
    # With signing off, a file missing from the folder may be a partial copy or a mount glitch: the keys go back to the
    # image only when it is missing at two reports in a row.
    if [ -f "$MNT/config/authorized_keys" ]; then rm -f "$OTR_LIB/authorized_keys.gone"; fi
    if [ ! -f "$MNT/config/authorized_keys" ] && [ -f "$OTR_LIB/authorized_keys.central" ] && ! gone_keep config/authorized_keys &&
       [ "${SIGNED-0}" = 0 ] && [ ! -f "$OTR_LIB/authorized_keys.gone" ]; then
      touch "$OTR_LIB/authorized_keys.gone"
      ev "SSH keys of the management folder: config\\authorized_keys is missing, the keys in use are kept until the next report"
    elif [ ! -f "$MNT/config/authorized_keys" ] && [ -f "$OTR_LIB/authorized_keys.central" ] && ! gone_keep config/authorized_keys; then
      rm -f "$OTR_LIB/authorized_keys.gone"
      install -m644 "$OTR_LIB/authorized_keys.image" "$OTR_ETC/authorized_keys"
      mv -f "$OTR_LIB/authorized_keys.central" "$OTR_LIB/authorized_keys.central.old"
      ev "SSH keys of the management folder removed (config\\authorized_keys is gone, as signed or at two reports in a row): back to the keys of the image"; "$OTR/apply.sh" now
    fi
    AK=""; [ ! -f "$MNT/config/authorized_keys" ] || AK=$(take config/authorized_keys) || AK=keep
    if [ "$AK" = keep ]; then :
    elif [ -n "$AK" ] && ! signed_ok "$AK" config/authorized_keys; then unsigned config/authorized_keys
    elif [ -n "$AK" ]; then
      unsigned config/authorized_keys ok
      touch "$OTR_LIB/authorized_keys.central"
      # a file saved as UTF-16 (Windows PowerShell 5.1 Out-File) is read as such
      { case "$(head -c2 "$AK" | od -An -tx1 | tr -d ' \n')" in fffe|feff) iconv -f UTF-16 -t UTF-8 "$AK" 2>/dev/null ;; *) cat "$AK" ;; esac; } |
        sed '1s/^\xEF\xBB\xBF//' | tr -d '\r' | grep -E '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh.com) [A-Za-z0-9+/=]+( .*)?$' > "$OTR_LIB/authorized_keys.new"
      # no valid key line in the signed file: the file in use stays (an empty authorized_keys locks the administrators out)
      if [ ! -s "$OTR_LIB/authorized_keys.new" ]; then ev "SSH keys of the management folder: no valid key line in config\\authorized_keys, the keys in use are kept"
      elif ! cmp -s "$OTR_LIB/authorized_keys.new" "$OTR_ETC/authorized_keys"; then
        install -m644 "$OTR_LIB/authorized_keys.new" "$OTR_ETC/authorized_keys"; ev "SSH keys updated from the management folder ($(wc -l < "$OTR_ETC/authorized_keys"))"
        "$OTR/apply.sh" now
      fi
      rm -f "$OTR_LIB/authorized_keys.new"
    fi
    # the pictures: as the files of config\ (nothing new while no valid manifest holds, the ones in use stay)
    [ "$MODE" = hold ] || OTR_CENTRAL_MODE=$MODE OTR_MANIFEST=$PRIV/manifest.tab OTR_SIGN_KEY=$SK "$OTR/branding.sh" sync "$MNT"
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
    # signed updates in updates\ (copied now, while the folder is mounted; the install runs in the background)
    [ "$(cfg UPDATE_FROM)" = share ] && "$OTR/auto-update.sh" check "$MNT"
    # the signed security notice, copied into updates\notice\ by the manager (a device with a folder never asks GitHub)
    [ "$(cfg UPDATE_FROM)" = off ] || "$OTR/auto-update.sh" check-notice "$MNT"
    umount "$MNT"
  else
    echo "$(date '+%F %T') ERROR: management folder $SHARE not reachable" >> "$LOG"
  fi
fi
# software updates from GitHub (asked at most every 3 hours), or none
case "$(cfg UPDATE_FROM)" in
  github) "$OTR/auto-update.sh" check-github ;;
  off)    mkdir -p "$OTR_LIB/update"; echo "software updates off (UPDATE_FROM=off)" > "$OTR_LIB/update/status" ;;
esac
# the signed security notice of the project (lib/notice.sh): from GitHub on a device without a management folder (which
# only publishes again the notice it has when it has one), not where the updates are off. The folder's own is read above.
[ "$(cfg UPDATE_FROM)" = off ] || "$OTR/auto-update.sh" check-notice
# The anonymous counts in a unit of their own: this script runs as a oneshot service, and when it ends systemd stops
# every process it started (KillMode=control-group), so counts started in the background would never get out.
# Without systemd (tests, a container) they run in the background. $1: the setting decided now
stats_start(){
  if [ -d /run/systemd/system ] && command -v systemd-run >/dev/null 2>&1 &&
     systemd-run --no-block --quiet --collect --unit="openthinrdp-stats-$$-$RANDOM" ${1:+--setenv=OTR_STATS_ANON=$1} "$OTR/stats.sh" >/dev/null 2>&1; then
    return 0
  fi
  OTR_STATS_ANON=$1 setsid "$OTR/stats.sh" < /dev/null > /dev/null 2>&1 8>&- &
}
# a new device (it never sent its counts and never took the central settings): its first anonymous counts with its own
# settings, before those of the site arrive; a device that already has the central settings follows them, also after
# an update (docs/privacy.md says so)
[ -f "$OTR_LIB/stats-sent" ] || [ -f "$OTR_LIB/central-common.conf" ] || stats_start "$(cfg ANON_STATS)"
# apply the central settings (also when the folder does not answer: the last good copy is used). Not while an
# update is installing: with half the files new and half old, a valid setting could be rejected; the next run, at
# most 5 minutes later, applies it.
updating || "$OTR/central-apply.sh"
# boot splash: always the image's own
"$OTR/branding.sh" splash
# anonymous data for the project (ANON_STATS full or errors; stats.sh decides what is due): apart, a slow internet never holds the report
stats_start ""
exit 0
