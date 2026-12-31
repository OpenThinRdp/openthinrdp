#!/bin/bash
# The .deb files of Debian that an update package carries, so that a device without Internet (a management folder) gets
# everything the version needs: what apt would download to install the packages of the image and ours on a device of
# each release in baseline/ (the dpkg status of its image, gzipped: a new release adds its own, one below FROM_MIN of
# management/publish/install.sh goes). Needs Docker or Podman and the Internet; ours built before
# (image/freerdp/build-debs.sh, image/x11-tools/build-deb.sh).
# Usage: image/offline-debs/build.sh [-f]     -f: again, with what the Debian mirrors have now
# Result: out/offline-debs/<arch>/*.deb, Packages, SHA256SUMS, BUILT-FROM
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
. "$HERE/../common.sh"
. "$HERE/../freerdp/freerdp.conf"
. "$HERE/../x11-tools/x11-tools.conf"
[ $# = 0 ] || [ "$*" = -f ] || {
  echo "usage: image/offline-debs/build.sh [-f]"
  exit 2
}
engine_find
for arch in amd64 arm64; do
  suf=""
  [ $arch = amd64 ] || suf=-arm64
  ours=("$ROOT/out/freerdp/$FREERDP_COMMIT$suf" "$ROOT/out/x11-tools/$X11T_VERSION$suf")
  [ -f "${ours[0]}/SHA256SUMS" ] || {
    echo "no $arch FreeRDP packages in ${ours[0]}: no $arch .deb of Debian either"
    [ $arch = amd64 ] && exit 2
    continue
  }
  out=$ROOT/out/offline-debs/$arch
  stamp=$(offline_stamp "$ROOT" $arch)
  if [ "${1:-}" != -f ] && [ "$(cat "$out/BUILT-FROM" 2>/dev/null)" = "$stamp" ]; then
    echo "Already built: $out"
    continue
  fi
  rm -rf "$out"
  mkdir -p "$out"
  all=$(mktemp -d)
  for d in "${ours[@]}"; do
    [ ! -d "$d" ] || cp "$d"/*.deb "$all/"
  done
  mirrors=()
  [ -z "${MIRROR:-}" ] || mirrors+=(-e MIRROR="$MIRROR")
  [ -z "${MIRROR_SECURITY:-}" ] || mirrors+=(-e MIRROR_SECURITY="$MIRROR_SECURITY")
  "$ENGINE" run --rm --ulimit nofile=1024:524288 -e ARCH=$arch "${mirrors[@]}" \
    -v "$HERE/inside.sh":/inside.sh:ro -v "$HERE/../common.sh":/common.sh:ro -v "$HERE/../packages.list":/list:ro \
    -v "$HERE/baseline":/baseline:ro -v "$all":/ours:ro -v "$out":/out debian:trixie bash /inside.sh || {
    rm -rf "$out" "$all"
    exit 1
  }
  rm -rf "$all"
  (cd "$out" &&
    find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum >SHA256SUMS)
  echo "$stamp" >"$out/BUILT-FROM"
done
