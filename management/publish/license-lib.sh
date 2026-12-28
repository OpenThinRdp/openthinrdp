# Sourced by the scripts of the licences (add-license.sh, revoke-license.sh, sign-active.sh, publish-active.sh), run
# where the licence keys are. Their folder, or LICENSE_HOME, never a repository: gnupg/ and license-mldsa.key (secret),
# openthinrdp-license.asc and openthinrdp-license-mldsa.pem (public, the ones the devices have), registro.tsv (a line a
# licence: serial, day of issue, site, modules (spaces between them), last day, day revoked, name; "-" for none; tabs
# between the columns), decoys.txt (decoys() below) and emesse/. The scripts need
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
# ones would be those that do not change). With "turn", at every licence issued or revoked, 1 to 3 of them go and 1 to 3
# new ones come, so the change of that day points at none. Never fewer than DECOYS_LEAST. Call it locked.
DECOYS="$LH/decoys.txt"
DECOYS_FIRST=200
DECOYS_LEAST=150
# made_up N: N new lines, 64 hex digits
made_up() {
  local i
  for ((i = 0; i < $1; i++)); do openssl rand -hex 32; done
}
decoys() {
  local have=0 new=0 gone=0
  if [ -f "$DECOYS" ]; then
    ! grep -qvxE '[0-9a-f]{64}' "$DECOYS" || die "$DECOYS: a line is not 64 hex digits"
    have=$(wc -l <"$DECOYS")
  fi
  if [ "$have" = 0 ]; then
    new=$DECOYS_FIRST
  elif [ "${1:-}" = turn ]; then
    gone=$(shuf -i 1-3 -n 1)
    new=$(shuf -i 1-3 -n 1)
  fi
  [ $((have - gone + new)) -ge $DECOYS_LEAST ] || new=$((DECOYS_LEAST - have + gone))
  [ $((new + gone)) -gt 0 ] || return 0
  (
    umask 077
    {
      [ "$have" = 0 ] || shuf "$DECOYS" | tail -n +$((gone + 1))
      made_up "$new"
    } | sort >"$DECOYS.new"
  )
  mv "$DECOYS.new" "$DECOYS"
}
