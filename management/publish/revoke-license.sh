#!/bin/bash
# A licence taken out of the list of those in force, from the next list on (publish-active.sh). Devices that no longer
# get a list lose it too, when theirs is too old.
#   revoke-license.sh <serial>
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/license-lib.sh"
[ $# = 1 ] && [[ $1 =~ ^[0-9a-f]{32}$ ]] || die "usage: $0 <serial: 32 hex digits, see $REG>"
locked
[ -f "$REG" ] && grep -q "^$1"$'\t' "$REG" || die "no licence $1 in $REG"
awk -F'\t' -v OFS='\t' -v s="$1" -v d="$(date +%F)" '$1 == s && $6 == "-" {$6 = d} {print}' "$REG" >"$REG.new"
mv "$REG.new" "$REG"
decoys turn
grep "^$1"$'\t' "$REG"
echo "revoked: now publish the list (publish-active.sh)"
