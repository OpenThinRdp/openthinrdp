# The signed security notice: a small file the project publishes on GitHub, in the release tagged "notice" (so it can
# change without a release), to tell the devices of a version below the one that fixes a security problem. Part of
# auto-update.sh (check-notice), sourced by it after lib/common.sh and lib/update-fetch.sh. A device without a
# management folder reads it from GitHub; a device with one never contacts GitHub for it: the manager copies the three
# files into updates\notice\ of the folder, and the device reads them there (report.sh, while the folder is mounted).
#   NOTICE.txt        id=<id> / severity=security / fixed_in=<version> / text_en=... (text_<lang>=... optional, English
#                     is the fallback) / url=https://... (optional)
#   NOTICE.txt.sig    detached OpenPGP signature, as LATEST.txt has; NOTICE.txt.mldsa its post-quantum signature
# Only a notice that verifies with the project key is ever used. The last good one is kept in $OTR_LIB/notice.txt; for
# a device below fixed_in, /run/openthinrdp-notice (readable by the kiosk, which shows it above the sign-in screen)
# holds what to show: id, text in the language of the device, url, and managed=yes|no (a device with a management folder
# is updated by the manager, the screen only says so).
NOTICE_KEPT=$OTR_LIB/notice.txt
NOTICE_RUN=/run/openthinrdp-notice

# notice_publish: /run/openthinrdp-notice from the notice kept, for this device and the version it runs
notice_publish(){
  local id fx cur l t u re='^https://[A-Za-z0-9./_~%?=&#:+-]{1,200}$'
  rm -f "$NOTICE_RUN"
  [ -s "$NOTICE_KEPT" ] || return 0
  id=$(kv id "$NOTICE_KEPT"); fx=$(kv fixed_in "$NOTICE_KEPT"); cur=$(cat "$OTR/VERSION" 2>/dev/null)
  [ -n "$id" ] && [ -n "$fx" ] && [ -n "$cur" ] || return 0
  # at or above the version that fixes it: not affected
  ver_le "$cur" "$fx" && [ "$cur" != "$fx" ] || return 0
  l=$(cfg LANGUAGE | tr 'A-Z' 'a-z'); [[ $l =~ ^[a-z]{2}$ ]] || l=en
  t=$(kv "text_$l" "$NOTICE_KEPT"); [ -n "$t" ] || t=$(kv text_en "$NOTICE_KEPT")
  # cut by characters (a byte-wise cut would split a multibyte character of zh or de in half)
  t=$(printf '%s' "$t" | tr -d '\000-\037\177' | python3 -c 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read().decode("utf-8", "replace")[:400].encode("utf-8"))'); [ -n "$t" ] || return 0
  u=$(kv url "$NOTICE_KEPT" | tr -d '\000-\037\177 '); [[ $u =~ $re ]] || u=""
  { echo "id=$id"; echo "text=$t"; echo "url=$u"; echo "managed=$(managed && echo yes || echo no)"; echo "fixed_in=$fx"; } > "$NOTICE_RUN.new"
  chmod 644 "$NOTICE_RUN.new"; mv -f "$NOTICE_RUN.new" "$NOTICE_RUN"
}

# notice_get <name> <destination>: one file of the notice, from the management folder when notice_check was given
# its mount point, otherwise from GitHub. Like upd_http: 0 = got it, 3 = it is not there, 1 = no answer.
notice_get(){
  if [ -n "$NOTICE_DIR" ]; then
    [ -f "$NOTICE_DIR/$1" ] || return 3
    cp "$NOTICE_DIR/$1" "$2" 2>/dev/null || return 1
  else upd_http "$NOTICE_BASE/$1" "$2"; fi
}

# notice_check [<mount point of the management folder>]: with the folder, reads updates/notice/ in it; without, asks
# GitHub (at most every 3 hours, once it answered) and never on a device with a management folder, which only has
# its kept notice published again. Takes the notice only when it verifies, and publishes it. Without an answer, or
# with a notice that does not verify, the last good one stays.
notice_check(){
  local repo d rc k stamp=$OTR_LIB/update/notice-checked keys=("$OTR/keys/openthinrdp-release.asc") pq=("$OTR_PQ_PROJECT") s id fx
  NOTICE_DIR=""
  if [ -n "${1:-}" ]; then NOTICE_DIR=$1/updates/notice; stamp=""
  elif managed; then notice_publish; return 0; fi
  repo=$(cfg UPDATE_GITHUB); [ -n "$repo" ] || repo=OpenThinRdp/openthinrdp
  NOTICE_BASE=${OTR_UPDATE_NOTICE_URL:-https://github.com/$repo/releases/download/notice}
  mkdir -p "$OTR_LIB/update"
  if [ -n "$stamp" ] && [ -z "${OTR_UPDATE_NOW-}" ] && [ -f "$stamp" ] && [ $(( $(date +%s) - $(stat -c %Y "$stamp") )) -lt 10800 ]; then notice_publish; return 0; fi
  d=$(mktemp -d)
  notice_get NOTICE.txt "$d/NOTICE.txt"; rc=$?
  case $rc in
    # no notice (any more): the kept one goes at the second "not there" in a row (a release upload that replaces the
    # files can answer 404 for a moment)
    3) if [ -f "$OTR_LIB/update/notice-gone" ]; then rm -f "$NOTICE_KEPT" "$OTR_LIB/update/notice-gone"; else touch "$OTR_LIB/update/notice-gone"; fi
       [ -z "$stamp" ] || touch "$stamp"; notice_publish; rm -rf "$d"; return 0 ;;
    0) rm -f "$OTR_LIB/update/notice-gone" ;;
    *) notice_publish; rm -rf "$d"; return 0 ;;                                           # no answer: tried again at the next run
  esac
  notice_get NOTICE.txt.sig "$d/NOTICE.txt.sig" || : > "$d/NOTICE.txt.sig"
  for k in "${pq[@]}"; do pq_key_ok "$k" || continue
    notice_get NOTICE.txt.mldsa "$d/NOTICE.txt.mldsa"; rc=$?
    # no answer is not "there is none": the check ends, tried again at the next run
    [ $rc != 1 ] || { notice_publish; rm -rf "$d"; return 0; }
    [ $rc = 0 ] || rm -f "$d/NOTICE.txt.mldsa"
    break; done
  id=$(kv id "$d/NOTICE.txt"); fx=$(kv fixed_in "$d/NOTICE.txt")
  if sig_verify "$d/NOTICE.txt.sig" "$d/NOTICE.txt" "${keys[@]}" && pq_check notice "$d/NOTICE.txt" "${pq[@]}" &&
     [[ $id =~ ^[A-Za-z0-9._-]{1,40}$ ]] && [ "$(kv severity "$d/NOTICE.txt")" = security ] && [[ $fx =~ ^[0-9A-Za-z._-]{1,30}$ ]] && [ -n "$(kv text_en "$d/NOTICE.txt")" ]; then
    cp "$d/NOTICE.txt" "$NOTICE_KEPT.new" && mv -f "$NOTICE_KEPT.new" "$NOTICE_KEPT"
  else
    s=$(md5sum < "$d/NOTICE.txt" | cut -c1-32)
    [ "$(cat "$OTR_LIB/update/bad-notice" 2>/dev/null)" = "$s" ] || { echo "$s" > "$OTR_LIB/update/bad-notice"; ev "security notice ignored: it does not verify (signature or content)"; }
  fi
  [ -z "$stamp" ] || touch "$stamp"; notice_publish; rm -rf "$d"
}
