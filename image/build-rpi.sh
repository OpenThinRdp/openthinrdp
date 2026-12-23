#!/bin/bash
# Build the OpenThinRDP SD card image for the Raspberry Pi 4 (arm64), see docs/arm.md. Needs Docker or Podman
# (privileged containers), the qemu-user emulation of arm64 on a PC (Debian: qemu-user-binfmt) and ~10 GB of disk.
# Usage: image/build-rpi.sh [site folder]    default: image/site, or image/site.example if it does not exist
# Result: out/openthinrdp-<version>-rpi-arm64.img.xz (+ .sha256): write it to an SD card and boot, nothing to install.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
. "$HERE/common.sh"
build_start "${1:-}"
# the packages of the image are configured by their own (arm64) maintainer scripts: on a PC through qemu-user
if [ "$(uname -m)" != aarch64 ] && ! grep -qs '^flags:.*F' /proc/sys/fs/binfmt_misc/qemu-aarch64; then
  echo "This machine cannot run arm64 programs: install the qemu-user emulation (Debian: apt install qemu-user-binfmt)"
  exit 1
fi
# FREERDP_FROM=openthinrdp (default): the arm64 build of the FreeRDP of image/freerdp/freerdp.conf
freerdp_debs arm64
# xrandr, xset and xhost without the rest of x11-xserver-utils (image/x11-tools), built for arm64
ARCH=arm64 "$HERE/x11-tools/build-deb.sh"
# an amd64 container that builds an arm64 system (mmdebstrap --arch=arm64): only the maintainer scripts of the
# packages run emulated, downloads and compression run at full speed
"$ENGINE" run --rm --privileged --ulimit nofile=1024:524288 \
  -v "$ROOT/rootfs":/build/rootfs:ro -v "$HERE":/build/image:ro -v "$SITE":/build/site:ro \
  -v "$ROOT/translations":/build/translations:ro \
  -v "$ROOT/VERSION":/build/VERSION:ro -v "$ROOT/out":/out \
  debian:trixie bash /build/image/rpi/inside.sh
