#!/bin/bash
# The list of the licences in force, made again from the register and signed with the licence key: active/active.txt
# with its two signatures. It is signed only when its true lines changed (a licence issued, renewed, revoked or past);
# active/true.txt keeps those of the last one. After "OTR-ACTIVE 4" only lines of 64 hex digits, sorted: one for each
# site and module in force,
#   SHA-256("OTR-ACTIVE 4" | 0 | ID of the site | 0 | module)
# the made-up ones of decoys.txt (license-lib.sh), some of which turn every time, and one with the number of the list
# (licenze.py). The list is public: no name and no site is in it. The devices count it only with the lines of the second
# pair of signatures (seal.py), added where the list is served. firmato.txt says the day, the true lines and the made-up
# ones.
#   sign-active.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
[ $# = 0 ] || die "too many arguments: $0"
locked
mkdir -p "$LH/active"
T=$(mktemp -d "$LH/active/.new.XXXXXX")
trap 'rm -rf "$T"' EXIT
python3 -I "$HERE/licenze.py" righe >"$T/lines" || die "the register cannot be read: nothing signed: $(cat "$T/lines")"
sort -u "$T/lines" >"$T/true"
A=$LH/active/active.txt
if cmp -s "$T/true" "$LH/active/true.txt" && [ -f "$A.sig" ] && [ -f "$A.mldsa" ] &&
  [ "$(head -n 1 "$A" 2>/dev/null)" = "OTR-ACTIVE 4" ]; then
  echo "nothing changed: not signed again"
  exit 0
fi
python3 -I "$HERE/licenze.py" numero >"$T/number"
grep -qxE '[0-9a-f]{64}' "$T/number" || die "the line of the number was not made: nothing signed"
decoys
cut -d' ' -f1 "$DECOYS" >"$T/made-up"
! grep -qxFf "$T/made-up" "$T/true" || die "a line of $DECOYS is that of a licence: nothing signed"
{
  echo "OTR-ACTIVE 4"
  sort -u "$T/true" "$T/made-up" "$T/number"
} >"$T/active.txt"
sign_both "$T/active.txt"
# the text last: a reader in between finds the signatures of the next one and refuses
mv "$T/active.txt.sig" "$T/active.txt.mldsa" "$LH/active/"
mv "$T/active.txt" "$LH/active/"
cp "$T/true" "$LH/active/true.txt"
echo "$(date +%F) $(wc -l <"$T/true") $(wc -l <"$T/made-up")" >"$LH/firmato.txt"
echo "$(wc -l <"$T/true") lines in force: $LH/active/active.txt"
