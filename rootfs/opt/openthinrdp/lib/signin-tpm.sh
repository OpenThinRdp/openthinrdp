# The TPM of signing in with a PIN or a badge: what it answers, and the fingerprint key. Sourced by signin-key.sh
# (SD, TPMDEV, TPMSYS; W, its work folder).
tpm_ok() { [ -c "$TPMDEV" ] && [ "$(cat "$TPMSYS/tpm_version_major" 2>/dev/null)" = 2 ] && hash tpm2_hmac 2>/dev/null; }
hex() { od -An -v -tx1 | tr -d ' \n'; }
# the hash bank of the PCRs this TPM keeps: sha256 when it has it
bank() {
  local b
  for b in sha256 sha1; do
    tpm2_pcrread "$b:7" 2>/dev/null | grep -q '7 *: *0x' || continue
    echo "$b"
    return
  done
  return 1
}
# the primary key of the endorsement hierarchy (no password, the same at every start), for the fingerprint key and the
# sealed passwords. The keys of the TPM provider of OpenSSL make their own.
primary() { tpm2_createprimary -Q -C e -g sha256 -G ecc -c "$W/prim.ctx" 2>"$W/err"; }
# the TPM has the endorsement hierarchy with a password set by something else: nothing can be made here
foreign_tpm() { tpm2_getcap properties-variable 2>/dev/null | grep -q 'endorsementAuthSet: *1'; }
lockout_set() { tpm2_getcap properties-variable 2>/dev/null | grep -q 'lockoutAuthSet: *1'; }

# the fingerprint key: an HMAC key under the endorsement primary that answers only under a policy of PCR 7
fp_make() {
  local b
  b=$(bank) || return 1
  tpm2_startauthsession -Q -S "$W/t.ctx" && tpm2_policypcr -Q -S "$W/t.ctx" -l "$b:7" -L "$W/pol" &&
    tpm2_flushcontext "$W/t.ctx" || return 1
  tpm2_create -Q -C "$W/prim.ctx" -G hmac -L "$W/pol" -a 'fixedtpm|fixedparent|sensitivedataorigin|sign' \
    -u "$SD/fp.pub.new" -r "$SD/fp.priv.new" 2>>"$W/err" || return 1
  echo "$b" >"$SD/fp.bank.new"
  mv -f "$SD/fp.pub.new" "$SD/fp.pub"
  mv -f "$SD/fp.priv.new" "$SD/fp.priv"
  mv -f "$SD/fp.bank.new" "$SD/fp.bank"
  ev "sign-in with a PIN or a badge: fingerprint key made in the TPM (PCR 7, $b)"
}
# fingerprint SECRET: its HMAC, in hex. 1 = the TPM failed; 2 = it refused (TPM_RC_POLICY_FAIL, 0x99d: PCR 7 is not the
# one of the key, the start is not the usual one or changed for good)
fingerprint() {
  local b r=0
  read -r b 2>/dev/null <"$SD/fp.bank"
  [ -n "$b" ] || return 1
  tpm2_load -Q -C "$W/prim.ctx" -u "$SD/fp.pub" -r "$SD/fp.priv" -c "$W/fp.ctx" 2>>"$W/err" || return 1
  tpm2_startauthsession -Q --policy-session -S "$W/s.ctx" 2>>"$W/err" || return 1
  if tpm2_policypcr -Q -S "$W/s.ctx" -l "$b:7" 2>>"$W/err"; then
    # from a file: of an input of unknown size tpm2_hmac makes a sequence, which the policy session does not authorize
    (
      umask 077
      printf 'tag\n%s' "$1" >"$W/tag.in"
    ) && tpm2_hmac -Q -c "$W/fp.ctx" -p "session:$W/s.ctx" -g sha256 -o "$W/tag" "$W/tag.in" 2>>"$W/err" || r=1
  else r=1; fi
  tpm2_flushcontext "$W/s.ctx" 2>/dev/null
  [ $r = 1 ] && grep -qi '0x99d' "$W/err" && r=2
  [ $r = 0 ] && hex <"$W/tag"
  return $r
}
# the fingerprint key as status says it: none, ok, broken (refused on this start), unknown (the TPM did not answer)
fp_state() {
  local r=0
  [ -s "$SD/fp.priv" ] || {
    echo none
    return
  }
  tpm_ok && work && primary || {
    echo unknown
    return
  }
  fingerprint probe >/dev/null || r=$?
  case $r in 0) echo ok ;; 2) echo broken ;; *) echo unknown ;; esac
}
# what the TPM answered, for the events
tpm_said() { head -c 200 "$W/err" | tr '\n' ' '; }
tpm_failed() {
  cat "$W/err" >&2
  exit 6
}
