#!/bin/bash
# The post-quantum signature of a file: <file>.mldsa, next to its OpenPGP signature
# (docs/management.md#post-quantum-signatures).
#   sign-mldsa.sh <private key PEM> <file> [<public key PEM it must match>]
# The format is in mldsa.sh; the ML-DSA-65 signature is pure, empty context, 3309 bytes. It is checked again
# with the public half of the key before it is written, and against the public key given (the one the devices have:
# a key that would sign for nobody is refused). Needs OpenSSL 3.5 or later (Debian 13); the key comes from
# make-mldsa-key.sh.
set -euo pipefail
. "$(dirname "$0")/mldsa.sh"
[ $# -le 3 ] || {
  echo "too many arguments: $0 <private key PEM> <file> [<public key PEM>]"
  exit 2
}
K=${1:-}
F=${2:-}
WANT=${3:-}
[ -f "$K" ] && [ -f "$F" ] || {
  echo "usage: $0 <private key PEM> <file> [<public key PEM>]"
  exit 2
}
command -v openssl >/dev/null || {
  echo "openssl is missing"
  exit 2
}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
openssl pkey -in "$K" -pubout -out "$T/pub.pem" 2>/dev/null || {
  echo "not a private key OpenSSL can read: $K (OpenSSL 3.5 or later needed for ML-DSA)"
  exit 2
}
D=$(openssl pkey -pubin -in "$T/pub.pem" -outform DER | od -An -tx1 -v | tr -d ' \n')
[ ${#D} = 3948 ] && [ "${D:0:44}" = 308207b2300b0609608648016503040312038207a100 ] || {
  echo "not an ML-DSA-65 key: $K"
  exit 2
}
if [ -n "$WANT" ]; then
  [ "$(openssl pkey -pubin -in "$WANT" -outform DER 2>/dev/null | od -An -tx1 -v | tr -d ' \n')" = "$D" ] || {
    echo "the key $K is not the one of $WANT: the devices would refuse its signatures"
    exit 1
  }
fi
openssl pkeyutl -sign -inkey "$K" -rawin -in "$F" -out "$T/sig" 2>/dev/null || {
  echo "ML-DSA signature failed"
  exit 1
}
[ "$(stat -c %s "$T/sig")" = 3309 ] || {
  echo "unexpected signature length"
  exit 1
}
{
  echo "$MLDSA_HEADER"
  base64 -w0 "$T/sig"
  echo
} >"$F.mldsa.new"
mldsa_verify "$T/pub.pem" "$F" "$F.mldsa.new" || {
  rm -f "$F.mldsa.new"
  echo "the new signature does not verify"
  exit 1
}
mv -f "$F.mldsa.new" "$F.mldsa"
echo "signed (ML-DSA-65, key $(mldsa_fingerprint "$T/pub.pem")): $F.mldsa"
