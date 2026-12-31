# A licence for the sign-in with a PIN or a badge on the VM of a scenario, with throw-away keys: the list the project
# signs (management/publish/sign-active.sh and seal.py), with the keys of this scenario in place of those of the
# licence on the device and the key of a site. Sourced after update.sh (throwaway_key).

# licence_make_keys: the keys of the licence of this scenario, in $S/licence
licence_make_keys() {
  local h=$S/licence
  mkdir -m 700 "$h"
  GNUPGHOME=$h gpg --batch --quiet --passphrase '' --quick-gen-key licence@example.invalid rsa3072 sign never \
    2>/dev/null || notrun "no test key"
  GNUPGHOME=$h gpg --batch --armor --export licence@example.invalid >"$h/openthinrdp-license.asc"
  openssl genpkey -algorithm ML-DSA-65 -out "$h/mldsa.key" 2>/dev/null &&
    openssl pkey -in "$h/mldsa.key" -pubout -out "$h/openthinrdp-license-mldsa.pem" &&
    LICENSE_HOME=$h "$ROOT/management/publish/make-license-key2.sh" >/dev/null || notrun "no ML-DSA key (OpenSSL 3.5)"
}
# licence_keys: those keys (made now unless already there), their public halves on the device, and the key of its site
licence_keys() {
  local h=$S/licence f
  throwaway_key
  [ -d "$h" ] || licence_make_keys
  for f in openthinrdp-license.asc openthinrdp-license-mldsa.pem openthinrdp-license-2.pem \
    openthinrdp-license-2-mldsa.pem; do
    vm_ssh "sudo -n tee /opt/openthinrdp/keys/$f >/dev/null" <"$h/$f"
  done
  vm_ssh "sudo -n tee /etc/openthinrdp/update-key.asc >/dev/null" <"$S/key.asc"
}
# licence_make yes|no: a list signed now, with the line of its site (yes) or without it, in $S/licence
licence_make() {
  local h=$S/licence site
  site=$(GNUPGHOME=$S/gpg gpg --batch --with-colons --fingerprint suite@example.invalid |
    awk -F: '/^fpr/ && !n++ {print $10}')
  {
    echo "OTR-ACTIVE 4"
    {
      [ "$1" = no ] || printf 'OTR-ACTIVE 4\0%s\0signin' "$site" | sha256sum | cut -c1-64
      printf 'made up' | sha256sum | cut -c1-64
      LICENSE_HOME=$h python3 -I "$ROOT/management/publish/licenze.py" numero
    } | sort
  } >"$h/active.txt"
  rm -f "$h/active.txt.sig"
  GNUPGHOME=$h gpg --batch --yes --local-user licence@example.invalid --armor --detach-sign -o "$h/active.txt.sig" \
    "$h/active.txt"
  "$ROOT/management/publish/sign-mldsa.sh" "$h/mldsa.key" "$h/active.txt" "$h/openthinrdp-license-mldsa.pem" \
    >/dev/null && python3 -I "$ROOT/management/publish/seal.py" "$h" "$h" || fail "the list could not be signed"
}
# licence_list yes|no: such a list put on the device
licence_list() {
  local h=$S/licence f
  licence_make "$1"
  for f in active.txt active.txt.sig active.txt.mldsa; do
    vm_ssh "sudo -n install -d -m 755 /etc/openthinrdp/license &&
      sudo -n tee /etc/openthinrdp/license/$f >/dev/null" <"$h/$f"
  done
}
# licence_web FOLDER: such a list on the website of the scenario, as openthinrdp.com/licenses has it
licence_web() {
  licence_make yes
  mkdir -p "$1"
  cp "$S"/licence/active.txt "$S"/licence/active.txt.sig "$S"/licence/active.txt.mldsa "$1"/
}
# promise over|on: the free sign-in of the promise (FREE_BEFORE) taken away on the device, or as the version has it
promise() {
  local at=0
  [ "$1" = over ] || at=$(sed -n 's/^FREE_BEFORE = //p' "$ROOT/rootfs/opt/openthinrdp/otr/licensing.py")
  vm_ssh "sudo -n sed -i 's/^FREE_BEFORE = .*/FREE_BEFORE = $at/' /opt/openthinrdp/otr/licensing.py" ||
    fail "the promise could not be set"
}
licence_is() { gssh "sudo -n /opt/openthinrdp/signin-key.sh status" | grep -qx "license=$1"; }
