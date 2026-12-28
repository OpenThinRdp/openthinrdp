#!/bin/bash
# The list of the licences in force, made again from the register and signed: active/active.txt with its two
# signatures. In it the serials alone, no names and no sites: those not revoked and not past their last day. A device
# counts a list for 45 days: signed again every day, also with no change.
#   sign-active.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
[ $# = 0 ] || die "too many arguments: $0"
locked
# a register that is not there is a mistake, never "nobody has a licence"
[ -f "$REG" ] || die "$REG is missing: nothing signed"
mkdir -p "$LH/active"
T=$(mktemp -d "$LH/active/.new.XXXXXX")
trap 'rm -rf "$T"' EXIT
{
  echo "OTR-ACTIVE 1"
  echo "signed=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  awk -F'\t' -v today="$(date +%F)" '$6 == "-" && ($5 == "-" || $5 >= today) {print $1}' "$REG" | sort
} >"$T/active.txt"
sign_both "$T/active.txt"
# the text last: a reader in between finds the signatures of the next one and refuses
mv "$T/active.txt.sig" "$T/active.txt.mldsa" "$LH/active/"
mv "$T/active.txt" "$LH/active/"
echo "$(($(wc -l <"$LH/active/active.txt") - 2)) licences in force: $LH/active/active.txt"
