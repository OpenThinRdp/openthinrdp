#!/bin/bash
# The public key of the site for the software updates (/etc/openthinrdp/update-key.asc), sent by the manager over SSH
# (Vault > Send to the devices): "install" reads it from standard input. Only an OpenPGP public key is accepted (a
# secret key never belongs here); the change is written to the event log. SSH as otradmin is root already: this
# gives nothing more, it only checks what arrives and says what changed.
# Its post-quantum half (ML-DSA-65, /etc/openthinrdp/update-key-mldsa.pem, lib/common.sh pq_check) comes the same way
# with "install-pq": a PEM public key (SubjectPublicKeyInfo) of ML-DSA-65 only. An older device answers "usage" to it
# and keeps working on the OpenPGP key alone.
#   site-key.sh install < update-key.asc
#   site-key.sh install-pq < update-key-mldsa.pem
#   site-key.sh show | show-pq             the fingerprint of the key in place, or "none"
. /opt/openthinrdp/lib/common.sh
K=$OTR_ETC/update-key.asc
case "$1" in
  show) key_fingerprint "$K" || echo none ;;
  show-pq) pq_fingerprint "$OTR_PQ_SITE" || echo none ;;
  install)
    [ "$(id -u)" = 0 ] || { echo "ERROR=run as root"; exit 1; }
    T=$(mktemp); trap 'rm -f "$T"' EXIT
    head -c 65536 > "$T"
    grep -q -- '-----BEGIN PGP PUBLIC KEY BLOCK-----' "$T" || { echo "ERROR=not an armored OpenPGP public key"; exit 1; }
    grep -q -- 'PRIVATE KEY' "$T" && { echo "ERROR=a secret key: never on a device"; exit 1; }
    NEW=$(key_fingerprint "$T") || { echo "ERROR=no version 4 public key in it"; exit 1; }
    OLD=$(key_fingerprint "$K" 2>/dev/null || echo none)
    if [ "$NEW" = "$OLD" ] && cmp -s "$T" "$K"; then echo "OK=$NEW (already in place)"; exit 0; fi
    install -m644 "$T" "$K.new" && mv -f "$K.new" "$K" || { echo "ERROR=cannot write $K"; exit 1; }
    ev "site key of the updates: $NEW (was $OLD), sent by the manager"
    echo "OK=$NEW" ;;
  install-pq)
    [ "$(id -u)" = 0 ] || { echo "ERROR-PQ=run as root"; exit 1; }
    T=$(mktemp); trap 'rm -f "$T" "$T.pem"' EXIT
    head -c 16384 > "$T"
    grep -q -- 'PRIVATE KEY' "$T" && { echo "ERROR-PQ=a secret key: never on a device"; exit 1; }
    grep -q -- '-----BEGIN PUBLIC KEY-----' "$T" || { echo "ERROR-PQ=not a PEM public key"; exit 1; }
    # written again by OpenSSL: only the key itself goes in place, whatever came around it
    openssl pkey -pubin -in "$T" -out "$T.pem" 2>/dev/null && pq_key_ok "$T.pem" || { echo "ERROR-PQ=not an ML-DSA-65 public key"; exit 1; }
    NEW=$(pq_fingerprint "$T.pem"); OLD=$(pq_fingerprint "$OTR_PQ_SITE" 2>/dev/null || echo none)
    if [ "$NEW" = "$OLD" ]; then echo "OK-PQ=$NEW (already in place)"; exit 0; fi
    install -m644 "$T.pem" "$OTR_PQ_SITE.new" && mv -f "$OTR_PQ_SITE.new" "$OTR_PQ_SITE" || { echo "ERROR-PQ=cannot write $OTR_PQ_SITE"; exit 1; }
    ev "post-quantum site key of the updates: $NEW (was $OLD), sent by the manager"
    echo "OK-PQ=$NEW" ;;
  *) echo "usage: $0 install < update-key.asc | install-pq < update-key-mldsa.pem | show | show-pq"; exit 2 ;;
esac
