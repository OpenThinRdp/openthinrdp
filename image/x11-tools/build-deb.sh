#!/bin/bash
# Build openthinrdp-x11-tools (xrandr, xset, xhost: inside-deb.sh) for one architecture, in a container of it. A
# minute on amd64; arm64 on a PC runs emulated (qemu-user-binfmt, as image/freerdp/build-debs.sh), a few minutes.
# image/build.sh and image/build-rpi.sh run it when the package is missing; make-update.sh ships what it built.
# Usage: image/x11-tools/build-deb.sh   (ARCH=arm64 for the Raspberry Pi image)
# Result: out/x11-tools/<version>[-arm64]/openthinrdp-x11-tools_*.deb and SHA256SUMS
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${ARCH:-amd64}
case $ARCH in
  amd64)
    SUF=""
    IMG=debian:trixie
    PLAT=()
    ;;
  arm64)
    SUF=-arm64
    IMG=arm64v8/debian:trixie
    PLAT=(--platform linux/arm64)
    ;;
  *)
    echo "ARCH must be amd64 or arm64"; exit 2
    ;;
esac
OUT=$ROOT/out/x11-tools/$(sed -n 's/^VER=//p' "$HERE/inside-deb.sh")$SUF
[ -f "$OUT/SHA256SUMS" ] && {
  echo "Already built: $OUT"; exit 0
}
ENGINE=$(command -v docker || command -v podman) || {
  echo "Docker or Podman needed"; exit 1
}
rm -rf "$OUT"
mkdir -p "$OUT"
"$ENGINE" run --rm --ulimit nofile=1024:524288 "${PLAT[@]}" ${MIRROR:+-e MIRROR="$MIRROR"} \
  -v "$HERE/inside-deb.sh":/inside-deb.sh:ro -v "$OUT":/out \
  "$IMG" bash /inside-deb.sh || {
    rm -rf "$OUT"; exit 1
  }
echo "Package in $OUT"
