# Sourced by the scripts of the post-quantum signature (make-mldsa-key.sh, sign-mldsa.sh, check-release.sh).
# mldsa_fingerprint PUBLIC_PEM: the SHA-256 of the public key, upper case
mldsa_fingerprint() { openssl pkey -pubin -in "$1" -outform DER | sha256sum | cut -c1-64 | tr 'a-f' 'A-F'; }
# The signature of a file next to it, <file>.mldsa (checked by the devices with otr/signed.py): this line, then the
# signature of the exact bytes of the file in base64 on one line
MLDSA_HEADER="OTR-MLDSA65 1"
# mldsa_verify PUBLIC_PEM FILE SIGNATURE: SIGNATURE, in that format, is good for FILE
mldsa_verify() {
  local raw ok=1
  raw=$(mktemp)
  [ "$(head -1 "$3" | tr -d '\r')" = "$MLDSA_HEADER" ] && sed -n 2p "$3" | tr -d '\r' | base64 -d >"$raw" &&
    openssl pkeyutl -verify -pubin -inkey "$1" -rawin -in "$2" -sigfile "$raw" >/dev/null 2>&1 && ok=0
  rm -f "$raw"
  return "$ok"
}
