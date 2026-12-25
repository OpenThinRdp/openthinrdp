#!/bin/bash
# The post-quantum signature of a release's LATEST.txt, for .github/workflows/release-pq-sign.yml:
#   sign-release.sh <tag> <folder with LATEST.txt and LATEST.txt.sig> <private key PEM>
# Signed only when the OpenPGP signature is good with the project key of this repository and the version LATEST.txt
# names is the one of the tag (an older LATEST.txt, signed in its day, attached to a newer release is not signed
# again), and only with the ML-DSA key whose public half is in the repository.
# SIGN_KEYS: another folder of public keys, for the tests.
set -euo pipefail
[ $# -le 3 ] || {
  echo "too many arguments: $0 <tag> <folder of LATEST.txt and .sig> <private key PEM>"
  exit 2
}
TAG=${1:-}
D=${2:-}
K=${3:-}
HERE=$(cd "$(dirname "$0")" && pwd)
KEYS=${SIGN_KEYS:-$HERE/../../rootfs/opt/openthinrdp/keys}
[ -n "$TAG" ] && [ -f "$D/LATEST.txt" ] && [ -f "$D/LATEST.txt.sig" ] && [ -f "$K" ] || {
  echo "usage: $0 <tag> <folder of LATEST.txt and .sig> <private key PEM>"
  exit 2
}
sqv --keyring "$KEYS/openthinrdp-release.asc" "$D/LATEST.txt.sig" "$D/LATEST.txt" >/dev/null ||
  {
    echo "LATEST.txt of the release has no good signature of the project key: not signed"
    exit 1
  }
V=$(sed -n 's/^version=//p' "$D/LATEST.txt" | tr -d '\r')
[ "$V" = "${TAG#v}" ] || {
  echo "LATEST.txt of release $TAG is of version ${V:-(none)}: not signed"
  exit 1
}
bash "$HERE/sign-mldsa.sh" "$K" "$D/LATEST.txt" "$KEYS/openthinrdp-release-mldsa.pem"
