# Sourced by the scripts of the licences (add-license.sh, revoke-license.sh, sign-active.sh, publish-active.sh), run
# where the licence keys are. Their folder, or LICENSE_HOME, never a repository: gnupg/ and license-mldsa.key (secret),
# openthinrdp-license.asc and openthinrdp-license-mldsa.pem (public, the ones the devices have), registro.tsv (a line a
# licence: serial, day of issue, site, modules (spaces between them), last day, day revoked, name; "-" for none; tabs
# between the columns), decoys.txt (decoys() below), true-lines.txt (sign-active.sh) and emesse/. The scripts need
# gpg, OpenSSL 3.5 or later, python3, flock, and sign-mldsa.sh with mldsa.sh next to them.
export LC_ALL=C.UTF-8
LH=${LICENSE_HOME:-$HERE}
REG="$LH/registro.tsv"
export GNUPGHOME="$LH/gnupg"
die() {
  echo "$*" >&2
  exit 2
}
# one at a time on the register, until the script ends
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
# fixed ones never go: however long the lists are kept, not every line that lasts is a licence. With "turn" 1 to 3 of
# the others go and 1 to 3 new ones come: at every licence issued or revoked, and when the true lines are not those of
# the last list (sign-active.sh), so a change points at none. Never fewer than DECOYS_LEAST in all. Call it locked.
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
# decoys_put: stdin, sorted, as decoys.txt
decoys_put() {
  (
    umask 077
    sort >"$DECOYS.new"
  )
  mv "$DECOYS.new" "$DECOYS"
}
decoys() {
  local have=0 fixed=0 new=0 gone=0
  if [ -s "$DECOYS" ]; then
    # a file of before the two kinds, once: those that stay drawn by lot (it is sorted: the first ones are the lowest)
    if ! grep -qvxE '[0-9a-f]{64}' "$DECOYS"; then
      shuf "$DECOYS" | awk -v n=$DECOYS_FIXED '{print $0, (NR <= n ? "fixed" : "turn")}' | decoys_put
    fi
    ! grep -qvxE '[0-9a-f]{64} (fixed|turn)' "$DECOYS" || die "$DECOYS: a line is not 64 hex digits and fixed or turn"
    have=$(wc -l <"$DECOYS")
    if [ "${1:-}" = turn ]; then
      gone=$(shuf -i 1-3 -n 1)
      new=$(shuf -i 1-3 -n 1)
    fi
  else
    fixed=$DECOYS_FIXED
    new=$((DECOYS_FIRST - DECOYS_FIXED))
  fi
  [ $((have + fixed - gone + new)) -ge $DECOYS_LEAST ] || new=$((DECOYS_LEAST - have - fixed + gone))
  [ $((fixed + new + gone)) -gt 0 ] || return 0
  {
    if [ "$have" != 0 ]; then
      grep ' fixed$' "$DECOYS" || true
      { grep ' turn$' "$DECOYS" || true; } | shuf | tail -n +$((gone + 1))
    fi
    made_up "$fixed" fixed
    made_up "$new" turn
  } | decoys_put
}
