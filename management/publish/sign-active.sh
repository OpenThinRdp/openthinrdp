#!/bin/bash
# The list of the licences in force, made again from the register and signed: active/active.txt with its two
# signatures. After "OTR-ACTIVE 3" only lines of 64 hex digits, sorted: one for each site and module in force,
#   SHA-256("OTR-ACTIVE 3" | 0 | ID of the site | 0 | module)
# the made-up ones of decoys.txt (license-lib.sh), some of which turn every time, and one that says the moment of the
# signature (licenze.py). The list is public: no name, no site and no date is in it. A device counts a list for 30 days:
# signed again every day, also with no change. firmato.txt says the day, the true lines and the made-up ones.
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
python3 -I "$HERE/licenze.py" momento >"$T/moment"
grep -qxE '[0-9a-f]{64}' "$T/moment" || die "the line of the moment was not made: nothing signed"
decoys
cut -d' ' -f1 "$DECOYS" >"$T/made-up"
! grep -qxFf "$T/made-up" "$T/true" || die "a line of $DECOYS is that of a licence: nothing signed"
{
  echo "OTR-ACTIVE 3"
  sort -u "$T/true" "$T/made-up" "$T/moment"
} >"$T/active.txt"
sign_both "$T/active.txt"
# the text last: a reader in between finds the signatures of the next one and refuses
mv "$T/active.txt.sig" "$T/active.txt.mldsa" "$LH/active/"
mv "$T/active.txt" "$LH/active/"
echo "$(date +%F) $(wc -l <"$T/true") $(wc -l <"$T/made-up")" >"$LH/firmato.txt"
echo "$(wc -l <"$T/true") lines in force: $LH/active/active.txt"
