# Sourced by the scripts of the licences (sign-active.sh, publish-active.sh), run where the licence keys are. Their
# folder, or LICENSE_HOME, never a repository: gnupg/ and license-mldsa.key (secret), openthinrdp-license.asc and
# openthinrdp-license-mldsa.pem (public, the ones the devices have), the second pair (make-license-key2.sh),
# registro.json, clienti.json and numero.txt (licenze.py), decoys.txt (decoys() below) and active/. The scripts need
# gpg, OpenSSL 3.5 or later, sqv, python3, flock, and seal.py and sign-mldsa.sh with mldsa.sh next to them.
export LC_ALL=C.UTF-8
LH=${LICENSE_HOME:-$HERE}
export LICENSE_HOME="$LH"
export GNUPGHOME="$LH/gnupg"
die() {
  echo "$*" >&2
  exit 2
}
# one at a time on the register and the decoys, until the script ends
locked() {
  exec 9>"$LH/.lock"
  flock -w 60 9 || die "another script of the licences is running"
}
# sign_both FILE: FILE.sig and FILE.mldsa, each checked against the public key of the devices
sign_both() {
  local pub="$LH/openthinrdp-license.asc" pq="$LH/openthinrdp-license-mldsa.pem" key signer f
  for f in "$pub" "$pq" "$LH/license-mldsa.key"; do
    [ -f "$f" ] || die "$f is missing"
  done
  key=$(gpg --batch --with-colons --show-keys "$pub" | awk -F: '/^fpr/ && !n++ {print $10}')
  gpg --batch --yes --local-user "$key" --armor --detach-sign -o "$1.sig" "$1"
  signer=$(gpg --batch --status-fd 1 --verify "$1.sig" "$1" 2>/dev/null | awk '$2 == "VALIDSIG" {print $NF}')
  [ "$signer" = "$key" ] || die "the OpenPGP signature does not verify with $pub"
  "$HERE/sign-mldsa.sh" "$LH/license-mldsa.key" "$1" "$pq" >/dev/null || die "the ML-DSA signature failed"
}
# The made-up lines of the list, which look like the true ones: with them nobody can tell how many licences there are,
# nor which lines they are. They are kept in decoys.txt and stay from a day to the next (made again each time, the true
# ones would be those that do not change), a line "<64 hex> fixed" or "<64 hex> turn"; the list has the hex alone. The
# fixed ones never go: however long the lists are kept, not every line that lasts is a licence. At every signature 1 to
# 3 of the others go and 1 to 3 new ones come, so that a change points at none, not even at the line of the number.
# Never fewer than DECOYS_LEAST in all. The file is never made again while it is there. Call it locked.
DECOYS="$LH/decoys.txt"
DECOYS_FIRST=200
DECOYS_FIXED=100
DECOYS_LEAST=150
# made_up N KIND: N new lines of that kind
made_up() {
  local i hex
  for ((i = 0; i < $1; i++)); do
    hex=$(openssl rand -hex 32)
    echo "$hex $2"
  done
}
decoys() {
  local have=0 fixed=0 new=0 gone=0
  if [ -s "$DECOYS" ]; then
    ! grep -qvxE '[0-9a-f]{64} (fixed|turn)' "$DECOYS" || die "$DECOYS: a line is not 64 hex digits and fixed or turn"
    have=$(wc -l <"$DECOYS")
    gone=$(shuf -i 1-3 -n 1)
    new=$(shuf -i 1-3 -n 1)
  else
    fixed=$DECOYS_FIXED
    new=$((DECOYS_FIRST - DECOYS_FIXED))
  fi
  [ $((have + fixed - gone + new)) -ge $DECOYS_LEAST ] || new=$((DECOYS_LEAST - have - fixed + gone))
  {
    if [ "$have" != 0 ]; then
      grep ' fixed$' "$DECOYS" || true
      { grep ' turn$' "$DECOYS" || true; } | shuf | tail -n +$((gone + 1))
    fi
    made_up "$fixed" fixed
    made_up "$new" turn
  } | (
    umask 077
    sort >"$DECOYS.new"
  )
  mv "$DECOYS.new" "$DECOYS"
}
