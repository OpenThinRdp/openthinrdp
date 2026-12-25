#!/bin/bash
# Build openthinrdp-x11-tools (xrandr, xset, xhost: inside-deb.sh) for one architecture, in a container of it. A
# minute on amd64; arm64 on a PC runs emulated (qemu-user-binfmt, as image/freerdp/build-debs.sh), a few minutes.
# image/build.sh and image/build-rpi.sh run it when the package is missing; make-update.sh ships what it built.
# Usage: image/x11-tools/build-deb.sh   (ARCH=arm64 for the Raspberry Pi image)
# Result: out/x11-tools/<version>[-arm64]/openthinrdp-x11-tools_*.deb and SHA256SUMS
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
. "$HERE/../common.sh"
. "$HERE/x11-tools.conf"
[ $# = 0 ] || {
  echo "too many arguments: the architecture is ARCH=arm64 image/x11-tools/build-deb.sh"
  exit 2
}
arch_container
OUT=$ROOT/out/x11-tools/$X11T_VERSION$SUF
# built from this recipe: what it is made of, kept with the package (BUILT-FROM), as for FreeRDP
STAMP=$(cd "$HERE" && cat x11-tools.conf inside-deb.sh ../debian-source.sh | sha256sum | cut -c1-64)
if [ -f "$OUT/SHA256SUMS" ] && [ "$(cat "$OUT/BUILT-FROM" 2>/dev/null)" = "$STAMP" ]; then
  echo "Already built: $OUT"
  exit 0
fi
engine_find
rm -rf "$OUT"
mkdir -p "$OUT"
"$ENGINE" run --rm --ulimit nofile=1024:524288 "${PLAT[@]}" ${MIRROR:+-e MIRROR="$MIRROR"} \
  -v "$HERE/../debian-source.sh":/debian-source.sh:ro -v "$HERE/inside-deb.sh":/inside-deb.sh:ro \
  -v "$HERE/x11-tools.conf":/x11-tools.conf:ro -v "$OUT":/out \
  "$IMG" bash /inside-deb.sh || {
    rm -rf "$OUT"
    exit 1
  }
echo "$STAMP" >"$OUT/BUILT-FROM"
echo "Package in $OUT"
