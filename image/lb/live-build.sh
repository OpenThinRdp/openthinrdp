#!/bin/bash
# live-build at one version, checked by its SHA-256 (from Debian's archive while trixie has it, else from
# snapshot.debian.org): the same source tree builds the same image, and live-build.patch (next to this script) applies
# to exactly that version (the SHA-256 of the .deb selects it; patch only checks the context of each hunk, and a dry run
# first leaves the tree untouched when a hunk fails). Run as root in a debian:trixie container: by image/lb/inside.sh
# before a build, by the tests to check that the patch still applies. MIRROR: a Debian mirror to try first.
set -euo pipefail
LBV=20250505+deb13u1
LBSUM=58e09779881cbcc631c49ceb703413e0247a87db01823e597b2a1c40a2afd8f4
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq --no-install-recommends curl ca-certificates patch >/dev/null
D=$(mktemp -d); trap 'rm -rf "$D"' EXIT
for u in "${MIRROR:-https://deb.debian.org/debian}" https://snapshot.debian.org/archive/debian/20250823T024047Z; do
  curl -fsSL --retry 3 -o "$D/live-build.deb" "$u/pool/main/l/live-build/live-build_${LBV}_all.deb" \
    && echo "$LBSUM  $D/live-build.deb" | sha256sum -c --quiet - && break
  rm -f "$D/live-build.deb"
done
[ -f "$D/live-build.deb" ] || { echo "live-build $LBV not found with its SHA-256"; exit 1; }
apt-get install -y -qq "$D/live-build.deb" >/dev/null
P="$(dirname "$0")/live-build.patch"
patch -s -p1 -d /usr/lib/live/build --dry-run < "$P"
patch -s -p1 -d /usr/lib/live/build --no-backup-if-mismatch < "$P"
echo "live-build $LBV with live-build.patch"
