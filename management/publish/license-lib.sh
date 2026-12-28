# Sourced by the scripts of the licences (add-license.sh, revoke-license.sh, sign-active.sh, publish-active.sh), run
# where the licence keys are. Their folder, or LICENSE_HOME, never a repository: gnupg/ and license-mldsa.key (secret),
# openthinrdp-license.asc and openthinrdp-license-mldsa.pem (public, the ones the devices have), registro.tsv (a line a
# licence: serial, day of issue, site, modules (spaces between them), last day, day revoked, name; "-" for none; tabs
# between the columns) and emesse/. The scripts need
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
