#!/bin/bash
# The second pair of keys of the list of the licences (seal.py): Ed25519 and ML-DSA-65, made in the folder of the
# licence keys (LICENSE_HOME, else the folder of this file), the private halves readable by their owner alone. Never
# printed, never made again over one that is there. Needs OpenSSL 3.5 or later.
#   make-license-key2.sh
set -euo pipefail
umask 077
[ $# = 0 ] || {
  echo "too many arguments: $0" >&2
  exit 2
}
D=${LICENSE_HOME:-$(cd "$(dirname "$0")" && pwd)}
for f in license-2.key license-2-mldsa.key openthinrdp-license-2.pem openthinrdp-license-2-mldsa.pem; do
  [ ! -e "$D/$f" ] || {
    echo "$D/$f is there already" >&2
    exit 1
  }
done
openssl genpkey -algorithm ed25519 -out "$D/license-2.key"
openssl pkey -in "$D/license-2.key" -pubout -out "$D/openthinrdp-license-2.pem"
openssl genpkey -algorithm ML-DSA-65 -out "$D/license-2-mldsa.key"
openssl pkey -in "$D/license-2-mldsa.key" -pubout -out "$D/openthinrdp-license-2-mldsa.pem"
echo "made in $D"
