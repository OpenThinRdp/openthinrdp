#!/bin/bash
# The list of the licences in force, made again from the register and signed: active/active.txt with its two
# signatures. In it a line for each licence and module in force (not revoked, not past its last day), a fingerprint that
# does not turn back and counts for that site and that module alone:
#   SHA-256("OTR-ACTIVE 2" | 0 | serial | 0 | ID of the site | 0 | module), 64 hex digits, sorted
# The list is public: no name, no site and no serial is in it (otr/licensing.py and the manager make the same line).
# Among these lines, sorted with them, the made-up ones of decoys.txt (license-lib.sh), made here when it is missing.
# The true ones signed are kept in true-lines.txt: when they are others the next time (a licence past its last day, or
# whatever else), some made-up ones turn too.
# A device counts a list for 45 days: signed again every day, also with no change.
#   sign-active.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
[ $# = 0 ] || die "too many arguments: $0"
locked
# a register that is not there is a mistake, never "nobody has a licence"
[ -f "$REG" ] || die "$REG is missing: nothing signed"
# every line whole, those out of force too: a register without the site or the modules signs nothing
BAD=$(awk -F'\t' 'NF != 7 || $1 !~ /^[0-9a-f]+$/ || length($1) != 32 || $3 !~ /^[0-9A-F]+$/ || length($3) != 40 ||
  $4 !~ /^[a-z][a-z0-9-]*( [a-z][a-z0-9-]*)*$/ {print NR; exit}' "$REG")
[ -z "$BAD" ] || die "$REG line $BAD: not serial, day, site, modules, last day, revoked, name: nothing signed"
mkdir -p "$LH/active"
T=$(mktemp -d "$LH/active/.new.XXXXXX")
trap 'rm -rf "$T"' EXIT
awk -F'\t' -v today="$(date +%F)" '$6 == "-" && ($5 == "-" || $5 >= today) {print $1, $3, $4}' "$REG" >"$T/in-force"
# printf is of the shell: no serial is ever on the command line of a program
while read -r serial site modules; do
  read -ra each <<<"$modules"
  for module in "${each[@]}"; do
    printf 'OTR-ACTIVE 2\0%s\0%s\0%s' "$serial" "$site" "$module" | sha256sum | cut -c1-64
  done
done <"$T/in-force" >"$T/lines"
sort -u "$T/lines" >"$T/true"
LAST="$LH/true-lines.txt"
if [ -f "$LAST" ] && ! cmp -s "$T/true" "$LAST"; then
  decoys turn
else
  decoys
fi
cut -d' ' -f1 "$DECOYS" >"$T/made-up"
! grep -qxFf "$T/made-up" "$T/true" || die "a line of $DECOYS is that of a licence: nothing signed"
{
  echo "OTR-ACTIVE 2"
  echo "signed=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  sort -u "$T/true" "$T/made-up"
} >"$T/active.txt"
sign_both "$T/active.txt"
# the text last: a reader in between finds the signatures of the next one and refuses
mv "$T/active.txt.sig" "$T/active.txt.mldsa" "$LH/active/"
mv "$T/active.txt" "$LH/active/"
chmod 600 "$T/true"
mv "$T/true" "$LAST"
echo "$(wc -l <"$T/in-force") licences in force: $LH/active/active.txt"
