#!/bin/bash
# A new ML-DSA-65 key pair for the post-quantum signatures (docs/management.md#post-quantum-signatures), made with
# OpenSSL 3.5 or later (Debian 13). Run it once, on a machine you trust; nothing is sent anywhere.
#   make-mldsa-key.sh <folder>      writes <folder>/mldsa-private.pem (secret) and <folder>/mldsa-public.pem
set -euo pipefail
. "$(dirname "$0")/mldsa.sh"
[ $# -le 1 ] || {
  echo "too many arguments: $0 <folder for the two files>"
  exit 2
}
O=${1:-}
[ -n "$O" ] || {
  echo "usage: $0 <folder for the two files>"
  exit 2
}
command -v openssl >/dev/null || {
  echo "openssl is missing"
  exit 2
}
# (a folder that is there keeps its modes: it may be the home, or one shared with others; the key is 600 anyway)
[ -d "$O" ] || (umask 077 && mkdir -p "$O")
[ ! -e "$O/mldsa-private.pem" ] || {
  echo "$O/mldsa-private.pem exists already: not overwritten"
  exit 1
}
# written under a temporary name and moved into place on success: a failure leaves no empty key behind
T=$(mktemp "$O/.mldsa-private.XXXXXX")
trap 'rm -f "$T"' EXIT
ERR=$(
  umask 077
  openssl genpkey -algorithm ML-DSA-65 -out "$T" 2>&1
) || {
  echo "OpenSSL cannot make ML-DSA-65 keys (3.5 or later needed): $(openssl version)"
  echo "$ERR"
  exit 2
}
chmod 600 "$T"
# the public half first: once the private one is in place this script does not run on this folder again
openssl pkey -in "$T" -pubout -out "$O/mldsa-public.pem"
mv "$T" "$O/mldsa-private.pem"
[ "$(stat -c %a "$O/mldsa-private.pem" 2>/dev/null || echo 600)" = 600 ] ||
  echo "WARNING: $O/mldsa-private.pem is not mode 600"
FP=$(mldsa_fingerprint "$O/mldsa-public.pem")
cat <<TXT
ML-DSA-65 key made, fingerprint (SHA-256 of the public key) $FP

$O/mldsa-public.pem (public, nothing secret):
  the project key: rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem in this repository, and
                   management/windows/openthinrdp-release-mldsa.pem in the repository of the manager
  your own key:    update-key-mldsa.pem in the site folder of your image (image/site), or sent by the manager
$O/mldsa-private.pem (SECRET, never in a repository, never on a device):
  release signing on the build machine: make-update.sh -q $O/mldsa-private.pem
  the signing workflow of the releases: the repository secret MLDSA_PRIVATE_KEY_PEM
                   (gh secret set MLDSA_PRIVATE_KEY_PEM < $O/mldsa-private.pem)
  the vault of the manager: Vault > Import the post-quantum key...
  keep a copy offline; then delete the files you no longer need.
  NOTE: the private key file has NO passphrase, its only protection is the file mode 600 and where you keep it:
  keep the copy offline in an encrypted place
  (for example: openssl pkey -in mldsa-private.pem -aes-256-cbc -out <file>).
TXT
