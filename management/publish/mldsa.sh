# Sourced by the scripts of the post-quantum signature (make-mldsa-key.sh, sign-mldsa.sh).
# mldsa_fingerprint PUBLIC_PEM: the SHA-256 of the public key, upper case
mldsa_fingerprint() { openssl pkey -pubin -in "$1" -outform DER | sha256sum | cut -c1-64 | tr 'a-f' 'A-F'; }
