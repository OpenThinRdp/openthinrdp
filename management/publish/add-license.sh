#!/bin/bash
# The licence of a site: license.json and its two signatures, made and checked here, where the licence keys are
# (otr/licensing.py reads them on the devices). Sent to the customer by mail.
#   add-license.sh <site id> <module>... [--until YYYY-MM-DD] [--name "<customer>"]
# --until (or --fino): the last day of the licence; without it the licence is for good. A trial is a licence that ends
# soon.
# The site id is the fingerprint of the OpenPGP key of the site, 40 hex digits, with or without spaces (quote it then).
# It works in its own folder, or in LICENSE_HOME, never in a repository: gnupg/ and license-mldsa.key (secret),
# openthinrdp-license.asc and openthinrdp-license-mldsa.pem (public, the ones the devices have). The files go to
# emesse/<date>-<first 8 of the id>/ and a line to registro.tsv. Needs gpg, OpenSSL 3.5 or later, python3, and
# sign-mldsa.sh with mldsa.sh next to it.
set -euo pipefail
export LC_ALL=C.UTF-8
MODULES=" signin "
HERE=$(cd "$(dirname "$0")" && pwd)
LH=${LICENSE_HOME:-$HERE}
export GNUPGHOME="$LH/gnupg"
die() {
  echo "$*" >&2
  exit 2
}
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
PUB="$LH/openthinrdp-license.asc"
PQPUB="$LH/openthinrdp-license-mldsa.pem"
for f in "$PUB" "$PQPUB" "$LH/license-mldsa.key"; do
  [ -f "$f" ] || die "$f is missing"
done
KEY=$(gpg --batch --with-colons --show-keys "$PUB" | awk -F: '/^fpr/ && !n++ {print $10}')
OUT="$LH/emesse/$TODAY-${SITE:0:8}"
n=2
while [ -e "$OUT" ]; do
  OUT="$LH/emesse/$TODAY-${SITE:0:8}-$n"
  n=$((n + 1))
done
# made aside: nothing half done is ever among the issued ones
mkdir -p "$LH/emesse"
T=$(mktemp -d "$LH/emesse/.new.XXXXXX")
trap 'rm -rf "$T"' EXIT
F="$T/license.json"
python3 -I -c 'import json, sys
site, issued, until, name, *modules = sys.argv[1:]
said = {"v": 1, "site": site, "modules": sorted(set(modules)), "issued": issued, "until": until, "name": name}
print(json.dumps({k: v for k, v in said.items() if v != ""}, ensure_ascii=False))' \
  "$SITE" "$TODAY" "$END" "$NAME" "${ASKED[@]}" >"$F"
gpg --batch --yes --local-user "$KEY" --armor --detach-sign -o "$F.sig" "$F"
signer=$(gpg --batch --status-fd 1 --verify "$F.sig" "$F" 2>/dev/null | awk '$2 == "VALIDSIG" {print $NF}')
[ "$signer" = "$KEY" ] || die "the OpenPGP signature does not verify with $PUB"
"$HERE/sign-mldsa.sh" "$LH/license-mldsa.key" "$F" "$PQPUB" >/dev/null || die "the ML-DSA signature failed"
mv "$T" "$OUT"
printf '%s\t%s\t%s\t%s\t%s\n' "$TODAY" "$SITE" "${ASKED[*]}" "${END:--}" "$NAME" >>"$LH/registro.tsv"
SHOWN=$(printf %s "$SITE" | sed 's/.\{4\}/& /g; s/ $//')
echo "licence of the site $SHOWN: ${ASKED[*]}, ${END:+until }${END:-for good}"
echo "signed and checked, to send by mail (the three files):"
printf '  %s\n' "$OUT"/license.json "$OUT"/license.json.sig "$OUT"/license.json.mldsa
