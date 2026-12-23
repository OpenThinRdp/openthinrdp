#!/bin/bash
# Signing in with a PIN or a badge (SIGNIN=pin, badge, badge-pin): what the person types or shows, the "secret", opens a
# credential kept in the TPM 2.0 of this device for the Windows user it is meant for. The manager enrols every person on
# every device where they may sign in (over SSH, as root); the kiosk only asks otrd ("find").
#
# Two kinds of credential, chosen by the manager:
#   cert      a smart card sign-in: a private key made by the TPM, which never leaves it (its parent is the
#             endorsement hierarchy, see lib/signin-keygen.py), and the certificate the company's certificate
#             authority issued for it. FreeRDP uses the key through the TPM provider of OpenSSL; Windows gets the
#             "PIN" of the card.
#   password  without a certificate authority (or a domain): the Windows password, sealed in the TPM under the secret.
# The TPM opens either only with the secret, and counts the wrong ones (dictionary attack protection).
#
# Whose secret is it: a fingerprint of it (HMAC) made by a key that lives in the TPM and works only while the device
# started as it always does (PCR 7, the state of Secure Boot): another system started from a stick, or the disk read
# elsewhere, cannot make it. The fingerprint finds the person; their key is tried once. A secret that matches nobody
# never reaches the keys: the TPM counts nothing, this script does (below). When the start changes for good (Secure
# Boot switched, its keys or its list of revoked ones updated) the key answers no more: status says fp=broken, and the
# manager takes everybody away with the key ("forget all") and enrols them again under a new one.
#
# The secret, one rule for the manager and the device: a PIN is 4 to 12 digits; a badge 4 to 64 digits and lower case
# letters, as otr/kiosk/badge.py reads it (a reader types as a US keyboard, its letters without Shift); with
# SIGNIN=badge-pin the badge, a + and the PIN.
#
# The wrong secrets of this device in a row (whatever the person): from 5 on a wait of 1 minute that doubles at every
# new one, at 20 the device stops taking secrets until the manager unblocks it ("unlock"). Who gets in takes away only
# the ones tried for the own name, else one's own PIN would pay for guesses at a colleague's. The TPM keeps its own
# limit below that: the manager gives its lockout a password of its own ("lockout"), so nobody on the device can clear
# its counter.
#
#   signin-key.sh status                 tpm=yes|no|foreign, lockout=ours|open|foreign, fp=none|ok|broken|unknown (the
#                                        fingerprint key: none made yet, it answers, refused on this start, the TPM did
#                                        not answer now), fails=N, wait=S, blocked=yes|no, then one line per person:
#                                        person=ID KIND USER ENROLLED-AT
#   signin-key.sh enroll ID KIND USER    stdin: the secret; for KIND=password a second line, the Windows password.
#                                        cert: a key made in the TPM and its certificate request (PEM) on stdout;
#                                        password: sealed at once
#   signin-key.sh install ID             stdin: the certificate (PEM) issued for the request of "enroll ID cert"
#   signin-key.sh forget ID|all          the credentials of a person go; all: of everybody, and the fingerprint key with
#                                        them (fp=broken: the next enrolment makes a new one)
#   signin-key.sh lockout                stdin: a password for the lockout of the TPM, given while it has none
#   signin-key.sh unlock                 the counter of this script back to zero; stdin: the password of the lockout,
#                                        which brings the counter of the TPM back to zero too, or an empty line when the
#                                        manager has none (anything shorter than a lockout password is not tried: a
#                                        wrong one locks the lockout of the TPM for a day). 6 = the TPM refused it (the
#                                        counter of this script is back to zero all the same)
#   signin-key.sh find [USER]            (the kiosk) stdin: the secret. Exit 0 and on stdout "KIND ID USER" then the
#                                        credential (the PIN of the key, or the password); 3 nobody's (counted);
#                                        4 wait, the seconds on stdout; 5 blocked; 6 the TPM failed;
#                                        7 not on this device
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/signin-tpm.sh"
. "$OTR/lib/signin-count.sh"
. "$OTR/lib/signin-people.sh"
# root's alone, all it writes: the fingerprint key, the fingerprints, the users, the sealed passwords, the counts. Only
# what FreeRDP of the kiosk reads is made readable on purpose (the folders, key.tss for its group, cert.pem: of use only
# in this TPM, with the secret): the kiosk account is in the group tss, and with the fingerprint key it could try every
# PIN.
umask 077
SD=$OTR_ETC/signin
FAILS=$OTR_LIB/signin-fails
# the TPM (the tests give a stand-in: OTR_TPM_DEV, OTR_TPM_SYS)
TPMDEV=${OTR_TPM_DEV:-/dev/tpmrm0} TPMSYS=${OTR_TPM_SYS:-/sys/class/tpm/tpm0}
export OPENSSL_CONF=$OTR/lib/openssl-tpm2.cnf TPM2OPENSSL_TCTI=device:$TPMDEV TPM2TOOLS_TCTI=device:$TPMDEV
PROV=(-provider tpm2 -provider default)
# wrong secrets in a row: from the 5th each one makes the next wait (1 minute, doubled each time, at most a day); at
# 20 the device takes no more until the manager unblocks it
WAIT_FROM=5 BLOCK_AT=20

# --- small parts ------------------------------------------------------------------------------------------------------
# a work folder in memory, root's only, gone at exit
W=""
work() { W=$(mktemp -d /run/signin.XXXXXX) && chmod 700 "$W" && trap 'rm -rf "$W"' EXIT; }
line() {
  local l
  IFS= read -r l || true
  printf '%s' "${l%$'\r'}"
}
valid_id() { [[ $1 =~ ^[a-z0-9]{1,32}$ ]]; }
valid_user() { [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._@\\-]{0,103}$ ]]; }
# a secret: a PIN, a badge, or the badge + the PIN (above)
valid_secret() { [[ $1 =~ ^[0-9a-z]{4,64}(\+[0-9]{4,12})?$ ]]; }
# the authorization of the credentials: never the secret itself (Windows gets it as the PIN of the smart card), 32
# characters of its SHA-256, the most a TPM takes
auth_of() { printf 'openthinrdp-signin\n%s' "$1" | sha256sum | cut -c1-32 | tr -d '\n'; }
# --- the commands -----------------------------------------------------------------------------------------------------
cmd_status() {
  local now wait
  if ! tpm_ok; then
    echo tpm=no
  elif foreign_tpm; then
    echo tpm=foreign
  else echo tpm=yes; fi
  if [ -f "$SD/lockout" ] && lockout_set; then
    echo lockout=ours
  elif lockout_set; then
    echo lockout=foreign
  else echo lockout=open; fi
  echo "fp=$(fp_state)"
  fails_read
  now=$(date +%s)
  wait=$((FU > now ? FU - now : 0))
  echo "fails=$FN"
  echo "wait=$wait"
  [ "$FN" -ge $BLOCK_AT ] && echo blocked=yes || echo blocked=no
  people | sed 's/^/person=/'
}

# enroll_check ID KIND USER: the arguments and the TPM, else the reason and the end
enroll_check() {
  valid_id "$1" && valid_user "$3" && { [ "$2" = cert ] || [ "$2" = password ]; } || {
    echo "usage: enroll ID cert|password USER" >&2; exit 2
  }
  tpm_ok || {
    echo "no TPM 2.0 on this device: no sign-in with a PIN or a badge" >&2; exit 7
  }
  foreign_tpm && {
    why="the endorsement hierarchy of the TPM has a password set by another system"
    echo "$why: clear the TPM in the firmware setup" >&2
    exit 7
  }
}

# enroll_tag SECRET: TAG, its fingerprint, the fingerprint key made when there is none
enroll_tag() {
  local r
  primary || {
    cat "$W/err" >&2; exit 6
  }
  install -d -m 755 "$SD"
  [ -s "$SD/fp.priv" ] || fp_make || {
    cat "$W/err" >&2; exit 6
  }
  TAG=$(fingerprint "$1")
  r=$?
  [ $r = 2 ] && {
    why="the fingerprint key of this device answers no more on this start (PCR 7 changed: Secure Boot or its keys)"
    echo "$why: forget all, then enrol everybody again" >&2
    exit 6
  }
  [ $r = 0 ] || {
    cat "$W/err" >&2; exit 6
  }
}

# enroll_alone ID: another person of this device with the same secret (TAG), enrolled or waiting for the certificate,
# would not be told apart by the fingerprint. The person's own folders are made again (a new enrolment, or one tried
# again)
enroll_alone() {
  local d b
  for d in "$SD"/p/*/; do
    b=$(basename "$d")
    [ "${b%.new}" != "$1" ] && [ -s "$d/tag" ] && [ "$(cat "$d/tag")" = "$TAG" ] &&
      {
        echo "another person of this device has the same secret" >&2; exit 8
      }
  done
}

# enroll_failed ID: the reason said, nothing left
enroll_failed() {
  cat "$W/err" >&2
  rm -rf "$SD/p/$1.new"
  exit 6
}

# enroll_password ID USER, stdin the Windows password
enroll_password() {
  local id=$1
  (
    umask 077
    pw=$(line)
    [ -n "$pw" ] && printf '%s' "$pw" >"$W/pw"
  ) || {
    echo "no password" >&2; exit 2
  }
  tpm2_create -Q -C "$W/prim.ctx" -i "$W/pw" -p "file:$W/auth" \
    -u "$SD/p/$id.new/pw.pub" -r "$SD/p/$id.new/pw.priv" 2>"$W/err" || enroll_failed "$id"
  chmod 600 "$SD/p/$id.new"/pw.*
  enroll_named "$id" "$2"
  person_done "$id"
  ev "sign-in with a PIN or a badge: $id enrolled for $2 (password sealed in the TPM)"
}

# enroll_cert ID USER: the key, and its certificate request on stdout
enroll_cert() {
  local id=$1
  # the key is made by the TPM, its authorization read on stdin (never an argument a process list would show)
  python3 "$OTR/lib/signin-keygen.py" "$SD/p/$id.new/key.tss" <"$W/auth" 2>"$W/err" || enroll_failed "$id"
  # the name in the request does not matter: the certificate authority takes the user's name from the directory
  openssl req "${PROV[@]}" -new -key "$SD/p/$id.new/key.tss" -passin "file:$W/auth" \
    -subj "/CN=$id" -out "$W/req.pem" 2>"$W/err" || enroll_failed "$id"
  enroll_named "$id" "$2"
  pub_of req "$W/req.pem" >"$SD/p/$id.new/req.pub"
  # FreeRDP of the kiosk reads it: root and the kiosk's group only, not every account (keygen made it 0600)
  chgrp "$(id -gn "$OTR_KIOSK_USER")" "$SD/p/$id.new/key.tss"
  chmod 640 "$SD/p/$id.new/key.tss"
  cat "$W/req.pem"
  ev "sign-in with a PIN or a badge: key made in the TPM for $id ($2), certificate request ready"
}

cmd_enroll() {
  local id=$1 kind=$2 user=$3 s
  enroll_check "$id" "$kind" "$user"
  work
  s=$(line)
  valid_secret "$s" || {
    pin="a PIN of 4 to 12 digits"
    badge="a badge of 4 to 64 digits and lower case letters"
    echo "the secret is $pin, $badge, or a badge, a + and a PIN" >&2
    exit 2
  }
  (
    umask 077
    auth_of "$s" >"$W/auth"
  )
  enroll_tag "$s"
  enroll_alone "$id"
  person_new "$id"
  "enroll_$kind" "$id" "$user"
}

cmd_install() {
  local id=$1 a ends
  valid_id "$id" || exit 2
  [ -s "$SD/p/$id.new/req.pub" ] || {
    echo "no request pending for $id" >&2; exit 5
  }
  work
  head -c 65536 >"$W/cert.pem"
  a=$(pub_of x509 "$W/cert.pem")
  [ -n "$a" ] && [ "$a" = "$(cat "$SD/p/$id.new/req.pub")" ] || {
    echo "the certificate is not the one of the request" >&2; exit 2
  }
  # readable by the kiosk (FreeRDP reads both): the key as the TPM wraps it is of use only in this TPM, with the
  # secret
  install -m 644 "$W/cert.pem" "$SD/p/$id.new/cert.pem"
  rm -f "$SD/p/$id.new/req.pub"
  person_done "$id"
  ends=$(openssl x509 -in "$SD/p/$id/cert.pem" -noout -enddate | cut -d= -f2)
  ev "sign-in with a PIN or a badge: certificate of $id installed (valid until $ends)"
}

# cmd_forget ID|all
cmd_forget() {
  if [ "$1" = all ]; then
    [ -d "$SD/p" ] || [ -e "$SD/fp.priv" ] || exit 0
    rm -rf "$SD/p" "$SD"/fp.*
    ev "sign-in with a PIN or a badge: every person and the fingerprint key removed from this device"
  else
    valid_id "$1" || exit 2
    [ -d "$SD/p/$1" ] || [ -d "$SD/p/$1.new" ] || exit 0
    rm -rf "$SD/p/$1" "$SD/p/$1.new"
    ev "sign-in with a PIN or a badge: $1 removed from this device"
  fi
}

# lockout_password: stdin, the password of the lockout, kept in the work folder; 1 = too short to be one
lockout_password() {
  (
    umask 077
    line >"$W/la"
  )
  [ "$(wc -c <"$W/la")" -ge 16 ]
}

cmd_lockout() {
  tpm_ok || exit 7
  work
  lockout_password || {
    echo "a password of 16 characters at least" >&2; exit 2
  }
  if lockout_set; then
    [ -f "$SD/lockout" ] && {
      echo "the lockout of the TPM already has the password of the manager" >&2; exit 0
    }
    why="the lockout of the TPM has a password set by another system"
    echo "$why: clear the TPM in the firmware setup" >&2
    exit 7
  fi
  # the limits of the TPM above the ones of this script: 32 wrong in a row, one more every 2 hours, the lockout itself
  # again after a day. Then the password: the TPM's counter can no longer be cleared without it
  tpm2_dictionarylockout -Q -s -n 32 -t 7200 -l 86400 2>"$W/err" &&
    tpm2_changeauth -Q -c l "file:$W/la" 2>>"$W/err" ||
    {
      cat "$W/err" >&2; exit 6
    }
  install -d -m 755 "$SD"
  : >"$SD/lockout"
  ev "sign-in with a PIN or a badge: the lockout of the TPM has the password of the manager"
}

cmd_unlock() {
  rm -f "$FAILS"
  ev "sign-in with a PIN or a badge: unblocked by the manager"
  work
  lockout_password && tpm_ok && [ -f "$SD/lockout" ] && lockout_set || exit 0
  tpm2_dictionarylockout -Q -c -p "file:$W/la" 2>"$W/err" || {
    cat "$W/err" >&2; exit 6
  }
  ev "sign-in with a PIN or a badge: the counter of the TPM back to zero"
}

# find_may: the end when this device takes no secret now (5 blocked, 4 wait)
find_may() {
  local now
  fails_read
  now=$(date +%s)
  [ "$FN" -ge $BLOCK_AT ] && exit 5
  [ "$FU" -gt "$now" ] && {
    echo $((FU - now)); exit 4
  }
}

# find_tag SECRET: TAG, its fingerprint; empty for what is no secret
find_tag() {
  local r
  primary || {
    ev "sign-in with a PIN or a badge: the TPM did not answer ($(head -c 200 "$W/err" | tr '\n' ' '))"; exit 6
  }
  TAG=""
  [ -n "$1" ] || return 0
  TAG=$(fingerprint "$1") || {
    r=$?
    if [ $r = 2 ]; then
      gone="the fingerprint key answers no more on this start (PCR 7 changed: Secure Boot or its keys)"
      ev "sign-in with a PIN or a badge: $gone; the manager enrols everybody again"
    else ev "sign-in with a PIN or a badge: the TPM made no fingerprint ($(head -c 200 "$W/err" | tr '\n' ' '))"; fi
    exit 6
  }
}

# find_refused USER: a secret of nobody, counted
find_refused() {
  fails_add "$1"
  ev "sign-in with a PIN or a badge: secret of nobody for ${1:-a badge} ($FN wrong in a row)"
  [ "$FN" -ge $BLOCK_AT ] && {
    why="this device takes no more until the manager unblocks it"
    ev "sign-in with a PIN or a badge: $BLOCK_AT wrong in a row, $why"
    exit 5
  }
  echo "$FW"
  exit 3
}

# find_open ID KIND USER: the credential on stdout, opened with the authorization of the work folder
find_open() {
  local pid=$1 kind=$2 user=$3 secret=$W/auth
  if [ "$kind" = password ]; then
    secret=$W/pw
    tpm2_load -Q -C "$W/prim.ctx" -u "$SD/p/$pid/pw.pub" -r "$SD/p/$pid/pw.priv" -c "$W/pw.ctx" 2>"$W/err" &&
      tpm2_unseal -Q -c "$W/pw.ctx" -p "file:$W/auth" -o "$W/pw" 2>>"$W/err" ||
      {
        ev "sign-in with a PIN or a badge: the TPM did not open the password of $pid ($(head -c 200 "$W/err" |
          tr '\n' ' '))"; exit 6
      }
  fi
  fails_forget "$user"
  printf '%s %s %s\n' "$kind" "$pid" "$user"
  cat "$secret"
  echo
  ev "sign-in with a PIN or a badge: $pid for $user"
}

# cmd_find [USER]
cmd_find() {
  local want=$1 s hit
  [ "$(id -u)" = 0 ] || exit 2
  tpm_ok && [ -s "$SD/fp.priv" ] && [ -n "$(people)" ] || exit 7
  [ -z "$want" ] || valid_user "$want" || exit 2
  # station: only the user of the station (DEFAULT_USER), whatever the kiosk asks; personal: the user typed, or with
  # a badge alone nobody named (the badge says who)
  if [ "$(cfg SIGNIN_DESKTOP)" != personal ]; then
    want=$(cfg DEFAULT_USER)
    [ -n "$want" ] || exit 7
  fi
  # the count is read here and written at the end of a wrong try, the TPM answering in between: under a lock, or tries
  # in parallel would each count one more from the same number and the limits of 5 and 20 (the only ones: the
  # fingerprint needs no authorization of the TPM) would never be reached
  exec 9>/run/openthinrdp-signin.lock
  flock -w "${OTR_LOCK_WAIT:-30}" 9 || exit 6
  find_may
  work
  s=$(line)
  valid_secret "$s" || s=""
  find_tag "$s"
  hit=$(find_person "$want")
  [ -n "$hit" ] || find_refused "$want"
  (
    umask 077
    auth_of "$s" >"$W/auth"
  )
  find_open $hit
}

case "${1-}" in
  status) cmd_status ;;
  enroll) cmd_enroll "${2-}" "${3-}" "${4-}" ;;
  install) cmd_install "${2-}" ;;
  forget) cmd_forget "${2-}" ;;
  lockout) cmd_lockout ;;
  unlock) cmd_unlock ;;
  find)
    [ $# -le 2 ] || exit 2 # at most the name typed
    cmd_find "${2-}"
    ;;
  *)
    use="status | enroll ID cert|password USER | install ID | forget ID|all | lockout | unlock | find [USER]"
    echo "usage: signin-key.sh $use" >&2
    exit 2
    ;;
esac
