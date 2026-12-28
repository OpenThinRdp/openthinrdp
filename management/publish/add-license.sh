#!/bin/bash
# The licence of a site: license.json and its two signatures (otr/licensing.py reads them on the devices), sent to the
# customer by mail, and its line in the register (license-lib.sh). It counts once it is in the list of the licences in
# force: publish-active.sh.
#   add-license.sh <request file> [--until YYYY-MM-DD] [--name "<customer>"] [--modules a,b]
# The request is the one the manager of the customer writes (its form and its checks: license-request.py, next to this
# script). The licence is for the modules it asks for, or for those of them given with --modules (or --moduli), with the
# key of each wrapped for that site: <id>.key in modules/ next to the keys, or in OTR_MODULE_KEYS.
# --until (or --fino): the last day the licence stays in the list; without it, until revoked. A trial is a licence that
# ends soon. The day stays in the register: the file of the customer does not say it.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
USAGE="usage: $0 <request file> [--until YYYY-MM-DD] [--name \"<customer>\"] [--modules a,b]"
REQUEST=""
NAME=""
END=""
ONLY=()
while [ $# -gt 0 ]; do
  case $1 in
    --name | --nome)
      [ $# -ge 2 ] || die "$1 needs a name"
      NAME=$2
      shift
      ;;
    --until | --fino)
      [ -n "${2:-}" ] || die "$1 needs a day"
      END=$2
      shift
      ;;
    --modules | --moduli)
      [ -n "${2:-}" ] || die "$1 needs the ids of the modules"
      ONLY=(--only="$2")
      shift
      ;;
    -*) die "unknown option $1" ;;
    *)
      [ -z "$REQUEST" ] || die "$USAGE"
      REQUEST=$1
      ;;
  esac
  shift
done
[ -n "$REQUEST" ] || die "$USAGE"
[ -f "$REQUEST" ] || die "no request file $REQUEST"
[[ $NAME != *[[:cntrl:]]* ]] && [ ${#NAME} -le 100 ] || die "--name: one line, at most 100 characters"
TODAY=$(date +%F)
if [ -n "$END" ]; then
  # a day of the calendar, not already past
  [[ $END =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && [ "$(date -d "$END" +%F 2>/dev/null)" = "$END" ] &&
    [[ ! $END < $TODAY ]] || die "--until: a day YYYY-MM-DD, today or later"
fi
SERIAL=$(openssl rand -hex 16)
# made aside: nothing half done is ever among the issued ones
mkdir -p "$LH/emesse"
T=$(mktemp -d "$LH/emesse/.new.XXXXXX")
trap 'rm -rf "$T"' EXIT
F="$T/license.json"
MADE=$(python3 -I "$HERE/license-request.py" --request "$REQUEST" --keys "${OTR_MODULE_KEYS:-$LH/modules}" \
  --serial "$SERIAL" --issued "$TODAY" --name="$NAME" "${ONLY[@]}" --out "$F")
read -r SITE MODULES <<<"$MADE"
OUT="$LH/emesse/$TODAY-${SITE:0:8}-${SERIAL:0:8}"
locked
sign_both "$F"
mv "$T" "$OUT"
printf '%s\t%s\t%s\t%s\t%s\t-\t%s\n' "$SERIAL" "$TODAY" "$SITE" "$MODULES" "${END:--}" "${NAME:--}" >>"$REG"
decoys turn
SHOWN=$(printf %s "$SITE" | sed 's/.\{4\}/& /g; s/ $//')
echo "licence $SERIAL of the site $SHOWN: $MODULES, ${END:+until }${END:-until revoked}"
echo "signed and checked, to send by mail (the three files):"
printf '  %s\n' "$OUT"/license.json "$OUT"/license.json.sig "$OUT"/license.json.mldsa
echo "the devices take it once the list is published: publish-active.sh"
