#!/bin/bash
# The licence of a site: license.json and its two signatures (otr/licensing.py reads them on the devices), sent to the
# customer by mail, and its line in the register (license-lib.sh). It counts once its serial is in the list of the
# licences in force: publish-active.sh.
#   add-license.sh <site id> <module>... [--until YYYY-MM-DD] [--name "<customer>"]
# The site id is the fingerprint of the OpenPGP key of the site, 40 hex digits, with or without spaces (quote it then).
# --until (or --fino): the last day the licence stays in the list; without it, until revoked. A trial is a licence that
# ends soon. The day stays in the register: the file of the customer does not say it.
set -euo pipefail
MODULES=" signin "
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
SITE=""
NAME=""
END=""
ASKED=()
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
    -*) die "unknown option $1" ;;
    *) if [ -z "$SITE" ]; then SITE=$1; else ASKED+=("$1"); fi ;;
  esac
  shift
done
SITE=$(printf %s "$SITE" | tr -d ' -' | tr 'a-f' 'A-F')
[[ $SITE =~ ^[0-9A-F]{40}$ ]] && [ ${#ASKED[@]} -gt 0 ] ||
  die "usage: $0 <site id: 40 hex digits> <module>... [--until YYYY-MM-DD] [--name \"<customer>\"]"
for m in "${ASKED[@]}"; do
  [[ $MODULES == *" $m "* ]] || die "unknown module $m (known:$MODULES)"
done
[[ $NAME != *[[:cntrl:]]* ]] && [ ${#NAME} -le 100 ] || die "--name: one line, at most 100 characters"
TODAY=$(date +%F)
if [ -n "$END" ]; then
  # a day of the calendar, not already past
  [[ $END =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && [ "$(date -d "$END" +%F 2>/dev/null)" = "$END" ] &&
    [[ ! $END < $TODAY ]] || die "--until: a day YYYY-MM-DD, today or later"
fi
SERIAL=$(openssl rand -hex 16)
OUT="$LH/emesse/$TODAY-${SITE:0:8}-${SERIAL:0:8}"
# made aside: nothing half done is ever among the issued ones
mkdir -p "$LH/emesse"
T=$(mktemp -d "$LH/emesse/.new.XXXXXX")
trap 'rm -rf "$T"' EXIT
F="$T/license.json"
python3 -I -c 'import json, sys
serial, site, issued, name, *modules = sys.argv[1:]
said = {"v": 1, "serial": serial, "site": site, "modules": sorted(set(modules)), "issued": issued, "name": name}
print(json.dumps({k: v for k, v in said.items() if v != ""}, ensure_ascii=False))' \
  "$SERIAL" "$SITE" "$TODAY" "$NAME" "${ASKED[@]}" >"$F"
locked
sign_both "$F"
mv "$T" "$OUT"
printf '%s\t%s\t%s\t%s\t%s\t-\t%s\n' "$SERIAL" "$TODAY" "$SITE" "${ASKED[*]}" "${END:--}" "${NAME:--}" >>"$REG"
SHOWN=$(printf %s "$SITE" | sed 's/.\{4\}/& /g; s/ $//')
echo "licence $SERIAL of the site $SHOWN: ${ASKED[*]}, ${END:+until }${END:-until revoked}"
echo "signed and checked, to send by mail (the three files):"
printf '  %s\n' "$OUT"/license.json "$OUT"/license.json.sig "$OUT"/license.json.mldsa
echo "the devices take it once the list is published: publish-active.sh"
