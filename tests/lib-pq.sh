# Throw-away post-quantum keys (ML-DSA-65) of OpenSSL in $PQ: project, site, stranger, and an Ed25519 one that is not.
# pq_keys is idempotent.
pq_keys() {
  [ -n "${PQ-}" ] && return 0
  local n
  PQ=$(mktemp -d)
  for n in project site stranger; do
    openssl genpkey -algorithm ML-DSA-65 -out "$PQ/$n.key" 2>/dev/null
    openssl pkey -in "$PQ/$n.key" -pubout -out "$PQ/$n.pem" 2>/dev/null
  done
  openssl genpkey -algorithm ed25519 -out "$PQ/ed.key" 2>/dev/null
  openssl pkey -in "$PQ/ed.key" -pubout -out "$PQ/ed.pem" 2>/dev/null
}
# sign FILE with KEY: FILE.mldsa next to it
pqs() { bash /src/management/publish/sign-mldsa.sh "$1" "$2" >/dev/null 2>&1; }
