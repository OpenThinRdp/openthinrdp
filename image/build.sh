#!/bin/bash
# Build the OpenThinRDP installer ISO. Needs Docker or Podman (privileged containers) and ~15 GB of disk.
# Usage: image/build.sh [site folder]    default: image/site, or image/site.example if it does not exist
# Result: out/openthinrdp-<version>.iso (+ .sha256)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
. "$HERE/common.sh"
[ $# -le 1 ] || {
  echo "too many arguments: image/build.sh [site folder]"
  exit 2
}
build_start "${1:-}"
# our FreeRDP, see image/freerdp/freerdp.conf
freerdp_debs amd64
# xrandr, xset and xhost without the rest of x11-xserver-utils (image/x11-tools)
"$HERE/x11-tools/build-deb.sh"
image_run iso/inside.sh -e COMMIT="$(bash "$HERE/commit.sh")"
