#!/bin/bash
# Build the FreeRDP packages of OpenThinRDP (see freerdp.conf). Needs Docker or Podman, ~6 GB of disk (and up to
# 10 GB more for the cache of each architecture), and 15-40 minutes the first time; again after a small change, a few
# minutes. The image build runs it on its own when the packages are missing.
# Usage: image/freerdp/build-debs.sh                 packages for amd64 (the PC image)
#        ARCH=arm64 image/freerdp/build-debs.sh      packages for arm64 (the Raspberry Pi image, docs/arm.md)
# Result: out/freerdp/<commit>/*.deb (the packages a thin client needs), debug/*.deb (debug symbols), SHA256SUMS;
# for arm64 the same in out/freerdp/<commit>-arm64/.
# arm64 is built in an arm64 debian:trixie container: on a PC that needs the qemu-user emulation of the kernel
# (Debian: apt install qemu-user-binfmt, the binfmt entry must have the F flag), and takes a few hours.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
. "$HERE/freerdp.conf"
. "$HERE/../common.sh"
arch_container
OUT=$ROOT/out/freerdp/$FREERDP_COMMIT$SUF
STAMP=$(freerdp_stamp "$HERE")
if [ "$(cat "$OUT/BUILT-FROM" 2>/dev/null)" != "$STAMP" ]; then
  rm -rf "$OUT" # of another recipe: its packages would be taken along with the new ones
elif [ -f "$OUT/SHA256SUMS" ]; then
  echo "Already built: $OUT"
  exit 0
fi
engine_find
if [ "$ARCH" != amd64 ] && [ "$(uname -m)" != aarch64 ]; then
  "$ENGINE" run --rm "${PLAT[@]}" "$IMG" true 2>/dev/null ||
    {
      echo "this machine cannot run $ARCH containers: install the qemu-user emulation (Debian: qemu-user-binfmt)"
      exit 1
    }
fi
mkdir -p "$OUT"
# what stays from one build to the next, out of the folder of the packages (FREERDP_BUILD_CACHE): the packages of
# Debian already downloaded and what the compiler made (ccache), each of its architecture: a build again after a small
# change takes minutes, under emulation too
CACHE=${FREERDP_BUILD_CACHE:-$ROOT/out/cache}/$ARCH
mkdir -p "$CACHE/apt" "$CACHE/ccache"
KEEP=(-v "$CACHE/apt":/var/cache/apt/archives -e KEEP_APT=1)
# a build whose check failed is kept (SHA256SUMS.unchecked) and only checked again
if [ -f "$OUT/SHA256SUMS.unchecked" ]; then
  echo "Built earlier, not checked yet: $OUT"
else
  # first what signing in with a PIN or a badge needs, the provider of the TPM (inside-tpm2-openssl.sh) and Kerberos
  # (inside-krb5.sh), each in a clean container of its own: their build dependencies do not mix with the ones of
  # FreeRDP, which come from trixie-backports. Their packages land in the same folder
  SOURCE=(-v "$HERE/../debian-source.sh":/debian-source.sh:ro)
  JOBS_ENV=()
  [ -z "${JOBS:-}" ] || JOBS_ENV=(-e JOBS="$JOBS")
  RETRY=() # an emulated build is tried again
  [ ${#PLAT[@]} = 0 ] || RETRY=(-e RETRIES=3)
  "$ENGINE" run --rm "${PLAT[@]}" "${KEEP[@]}" "${SOURCE[@]}" \
    -v "$HERE/inside-tpm2-openssl.sh":/inside-tpm2-openssl.sh:ro \
    -v "$HERE/tpm2-openssl-endorsement-parent.patch":/tpm2-openssl-endorsement-parent.patch:ro \
    -v "$OUT":/out "$IMG" bash /inside-tpm2-openssl.sh
  "$ENGINE" run --rm "${PLAT[@]}" "${KEEP[@]}" "${JOBS_ENV[@]}" "${SOURCE[@]}" \
    -v "$HERE/inside-krb5.sh":/inside-krb5.sh:ro -v "$OUT":/out "$IMG" bash /inside-krb5.sh
  "$ENGINE" run --rm "${PLAT[@]}" -e FREERDP_REPO="$FREERDP_REPO" -e FREERDP_COMMIT="$FREERDP_COMMIT" \
    -e FREERDP_REQUIRED="$FREERDP_REQUIRED" \
    -e FREERDP_VERSION_BASE="$FREERDP_VERSION_BASE" -e FREERDP_OTR_REVISION="$FREERDP_OTR_REVISION" \
    "${JOBS_ENV[@]}" "${RETRY[@]}" "${KEEP[@]}" -v "$CACHE/ccache":/ccache \
    -v "$HERE/inside-debs.sh":/inside-debs.sh:ro \
    -v "$OUT":/out "$IMG" bash /inside-debs.sh
  mv "$OUT/SHA256SUMS" "$OUT/SHA256SUMS.unchecked"
  echo "$STAMP" >"$OUT/BUILT-FROM"
fi
# the build is checked where it will run: the packages are of its architecture, they install together on a plain
# Debian 13 of it (with trixie-backports, where some of their libraries are, as in the images), and the client is there
# by the name the kiosk calls, xfreerdp3, with the UDP transport. Until then SHA256SUMS is SHA256SUMS.unchecked: no
# image and no update package takes the build.
"$ENGINE" run --rm "${PLAT[@]}" -e ARCH="$ARCH" -v "$HERE/inside-check.sh":/inside-check.sh:ro \
  -v "$OUT":/out:ro "$IMG" bash /inside-check.sh || {
  echo "the $ARCH packages in $OUT failed their check (kept: run again to check them again)"
  exit 1
}
mv "$OUT/SHA256SUMS.unchecked" "$OUT/SHA256SUMS"
# one archive to attach to a release (package names have "~" and "+", which release asset names do not keep)
TAR=openthinrdp-freerdp-${FREERDP_COMMIT:0:9}$SUF.tar
(cd "$OUT" && tar -cf "../$TAR" *.deb SHA256SUMS)
echo "Packages in $OUT, release archive out/freerdp/$TAR"
SUMS=SHA256SUMS${SUF/-/.}
echo "Its line for image/freerdp/$SUMS: $(cd "$OUT/.." && sha256sum "$TAR")"
