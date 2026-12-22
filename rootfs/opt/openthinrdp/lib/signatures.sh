# The signatures and the fingerprints of the keys of the updates and of the central configuration. Part of
# lib/common.sh, sourced by it: whoever sources common.sh has these too.

# sig_verify <file.sig> <file> <key>...: 0 = a good OpenPGP signature of the file by one of the keys (public key files;
# a missing or empty one is left out). sqv ships with Debian 13 (apt uses it); gpgv only where it is missing
sig_verify(){ local s=$1 f=$2 k; local -a a=(); shift 2
  for k; do [ -s "$k" ] && a+=(--keyring "$k"); done
  [ ${#a[@]} -gt 0 ] && [ -f "$s" ] || return 1
  if command -v sqv >/dev/null; then sqv "${a[@]}" "$s" "$f" >/dev/null 2>&1
  elif command -v gpgv >/dev/null; then gpgv "${a[@]}" "$s" "$f" >/dev/null 2>&1
  else return 1; fi; }

# the fingerprint of the first key in an OpenPGP public key file (armored or binary), upper case, as the manager
# shows it; fails when the file is missing or holds no version 4 key
key_fingerprint(){
  [ -s "$1" ] || return 1
  python3 - "$1" <<'PY'
import sys, base64, hashlib
d = open(sys.argv[1], 'rb').read()
if b'-----BEGIN PGP' in d:
    t = d.decode('ascii', 'replace').replace('\r', '').split('\n')
    i = next(n for n, l in enumerate(t) if l.startswith('-----BEGIN PGP'))
    while t[i].strip(): i += 1
    b = ''
    for l in t[i + 1:]:
        if l.startswith('-----END') or (l.startswith('=') and len(l.strip()) == 5): break
        b += l.strip()
    d = base64.b64decode(b)
c = d[0]
if c & 0x40:
    tag, o = c & 0x3f, d[1]
    if o < 192: n, s = o, 2
    elif o < 224: n, s = ((o - 192) << 8) + d[2] + 192, 3
    else: n, s = int.from_bytes(d[2:6], 'big'), 6
else:
    tag, lt = (c >> 2) & 0xf, c & 3
    w = [1, 2, 4][lt]; n, s = int.from_bytes(d[1:1 + w], 'big'), 1 + w
body = d[s:s + n]
if tag != 6 or body[0] != 4: sys.exit(1)
print(hashlib.sha1(b'\x99' + len(body).to_bytes(2, 'big') + body).hexdigest().upper())
PY
}

# ---- Post-quantum signatures: ML-DSA-65 (FIPS 204) next to the OpenPGP Ed25519 ones, so that a forgery needs both
# broken. <file>.mldsa holds two lines: "OTR-MLDSA65 1", then the signature of the exact bytes of <file> (pure
# ML-DSA-65, empty context, 3309 bytes) in base64 on one line. The public keys are PEM files (SubjectPublicKeyInfo,
# what "openssl pkey -pubout" writes): the project one in the image, the one of the site sent by the manager over SSH
# (site-key.sh install-pq) or built into the image. Without a key here a .mldsa is not checked: the device works on
# the OpenPGP signature alone, as before. OpenSSL 3.5 (Debian 13) checks them.
OTR_PQ_PROJECT=$OTR/keys/openthinrdp-release-mldsa.pem
OTR_PQ_SITE=$OTR_ETC/update-key-mldsa.pem
# pq_key_ok <PEM>: an ML-DSA-65 public key (its DER: the 22 bytes of the header with the OID 2.16.840.1.101.3.4.3.18,
# then 1952 bytes of key)
pq_key_ok(){ local d
  [ -s "$1" ] || return 1
  d=$(openssl pkey -pubin -in "$1" -outform DER 2>/dev/null | od -An -tx1 -v | tr -d ' \n')
  [ ${#d} = 3948 ] && [ "${d:0:44}" = 308207b2300b0609608648016503040312038207a100 ]; }
# pq_fingerprint <PEM>: the SHA-256 of the DER of the key, upper case (the manager shows the same)
pq_fingerprint(){ pq_key_ok "$1" || return 1
  openssl pkey -pubin -in "$1" -outform DER 2>/dev/null | sha256sum | cut -c1-64 | tr 'a-f' 'A-F'; }
# pq_verify <file> <file.mldsa> <PEM>...: 0 = a good signature of the file by one of the keys
pq_verify(){ local f=$1 s=$2 h="" b="" k t rc=1; shift 2
  [ -f "$f" ] && [ -f "$s" ] && [ "$(stat -c %s "$s")" -le 8192 ] || return 1
  { IFS= read -r h; IFS= read -r b; } < "$s"; h=${h%$'\r'}; b=${b%$'\r'}
  # (the length apart: the regex of Git Bash, where check-release.sh runs, refuses a count over 255)
  [ "$h" = "OTR-MLDSA65 1" ] && [ ${#b} -eq 4412 ] && [[ $b =~ ^[A-Za-z0-9+/]+$ ]] || return 1
  t=$(mktemp) || return 1
  if printf '%s' "$b" | base64 -d > "$t" 2>/dev/null && [ "$(stat -c %s "$t")" = 3309 ]; then
    for k; do
      pq_key_ok "$k" || continue
      openssl pkeyutl -verify -pubin -inkey "$k" -rawin -in "$f" -sigfile "$t" >/dev/null 2>&1 && { rc=0; break; }
    done
  fi
  rm -f "$t"; return $rc; }
# pq_check <channel> <file> <PEM>...: whether the file may be taken as far as ML-DSA goes, after its OpenPGP
# signature was found good (PQWHY says why not). Channels: github, share (the updates), config (the central
# configuration), notice (the security notice, lib/notice.sh). With none of the keys on this device: yes, as before
# (SIGN_PQ=required: no). A .mldsa next to the
# file must be good. Without one: yes only while this channel never brought a good one (SIGN_PQ=auto); a good one makes
# it required from then on ($OTR_LIB/pq-required.<channel>, sticky: taking the .mldsa files away is no way back to
# the OpenPGP signature alone); SIGN_PQ=required asks for it always.
# By design a device that has never seen a good .mldsa of a channel accepts an index without one (a release made before
# the key existed, a folder not yet signed). The window is narrow: GitHub answering with anything but "not there" for the
# .mldsa (blocked, rate limited, a server error) ends the check (auto-update.sh), and the first good one closes it for
# good. A site that wants no window sets SIGN_PQ=required.
pq_check(){ local ch=$1 f=$2 k n=0 m; shift 2; PQWHY=""
  m=$(cfg SIGN_PQ); [ "$m" = required ] || m=auto
  for k; do pq_key_ok "$k" && n=$((n + 1)); done
  if [ $n = 0 ]; then
    [ $m = required ] && { PQWHY="SIGN_PQ=required but this device has no post-quantum key"; return 1; }
    return 0
  fi
  if [ -f "$f.mldsa" ]; then
    pq_verify "$f" "$f.mldsa" "$@" || { PQWHY="its post-quantum signature (.mldsa) is not good"; return 1; }
    [ -f "$OTR_LIB/pq-required.$ch" ] || { mkdir -p "$OTR_LIB"; touch "$OTR_LIB/pq-required.$ch"
      ev "post-quantum signature ($ch): a good one found, required from now on"; }
    return 0
  fi
  [ $m = required ] && { PQWHY="no post-quantum signature (.mldsa), SIGN_PQ=required"; return 1; }
  [ -f "$OTR_LIB/pq-required.$ch" ] && { PQWHY="no post-quantum signature (.mldsa), and this device has had good ones"; return 1; }
  return 0; }
# the channels whose post-quantum signature is required now (for the status file)
pq_required(){ local c r=""; for c in github share available config notice; do [ -f "$OTR_LIB/pq-required.$c" ] && r="$r $c"; done; echo "${r# }"; }
