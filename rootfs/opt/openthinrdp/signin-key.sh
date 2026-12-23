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
tpm_ok() { [ -c "$TPMDEV" ] && [ "$(cat "$TPMSYS/tpm_version_major" 2>/dev/null)" = 2 ] && hash tpm2_hmac 2>/dev/null; }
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
hex() { od -An -v -tx1 | tr -d ' \n'; }
# the hash bank of the PCRs this TPM keeps: sha256 when it has it
bank() {
  local b
  for b in sha256 sha1; do tpm2_pcrread "$b:7" 2>/dev/null | grep -q '7 *: *0x' && {
    echo "$b"; return
  }; done; return 1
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
  [ $r = 0 ] && hex <"$W/tag"; return $r
}
# the fingerprint key as status says it: none, ok, broken (refused on this start), unknown (the TPM did not answer)
fp_state() {
  local r=0
  [ -s "$SD/fp.priv" ] || {
    echo none; return
  }
  tpm_ok && work && primary || {
    echo unknown; return
  }
  fingerprint probe >/dev/null || r=$?
  case $r in 0) echo ok ;; 2) echo broken ;; *) echo unknown ;; esac
}

# the count of wrong secrets: a line "N UNTIL" (the time the wait ends), then the name each was tried for, in small
# letters, "-" for none; fails_add NAME counts one more, FW = the wait it brings
fails_read() {
  FN=0 FU=0
  { read -r FN FU <"$FAILS"; } 2>/dev/null
  [[ $FN =~ ^[0-9]{1,4}$ ]] || FN=0
  [[ $FU =~ ^[0-9]{1,12}$ ]] || FU=0
}
fails_add() {
  local now
  now=$(date +%s)
  FN=$((FN + 1))
  FW=0
  [ "$FN" -ge $WAIT_FROM ] && [ "$FN" -lt $BLOCK_AT ] && {
    FW=$((60 << (FN - WAIT_FROM)))
    [ $FW -le 86400 ] || FW=86400
  }
  FU=$((now + FW))
  mkdir -p "$OTR_LIB"
  local name=${1:--}
  (
    umask 077
    {
      echo "$FN $FU"
      tail -n +2 "$FAILS" 2>/dev/null
      echo "${name,,}"
    } >"$FAILS.new" && mv "$FAILS.new" "$FAILS"
  )
}
# fails_forget USER, who got in: forgotten are the wrong ones for that name and those that could open nobody (a name
# nobody here has). Those for no name are forgotten too where a badge has to be held, as a bad reading cannot be told
# from a guess; with a PIN alone they could open anybody's, and stay until the manager unblocks the device
fails_forget() {
  local me=${1,,} enrolled name left=()
  enrolled=$(people | cut -d' ' -f3)
  enrolled=${enrolled,,}
  while read -r name; do
    if [ "$name" = - ]; then
      [ "$(cfg SIGNIN)" = pin ] || continue
    elif [ "$name" = "$me" ] || ! grep -qxF -- "$name" <<<"$enrolled"; then continue; fi
    left+=("$name")
  done < <(tail -n +2 "$FAILS" 2>/dev/null)
  if [ ${#left[@]} = 0 ]; then
    rm -f "$FAILS"
    return
  fi
  (
    umask 077
    printf '%s\n' "${#left[@]} 0" "${left[@]}" >"$FAILS"
  )
}

# the people enrolled here: ID KIND USER DATE
people() {
  local d k u t
  for d in "$SD"/p/*/; do
    [[ $d == *.new/ ]] && continue
    [ -s "$d/user" ] && [ -s "$d/tag" ] || continue
    k=password
    [ -s "$d/cert.pem" ] && k=cert
    [ -s "$d/key.tss" ] || [ -s "$d/pw.priv" ] || continue
    read -r u <"$d/user"
    t=$(date -r "$d/tag" '+%Y-%m-%dT%H:%M' 2>/dev/null)
    echo "$(basename "$d") $k $u $t"
  done 2>/dev/null
}
# public key of a certificate request or a certificate, to compare them
pub_of() {
  case "$1" in
    req) openssl req -in "$2" -noout -pubkey ;;
    x509) openssl x509 -in "$2" -noout -pubkey ;;
  esac 2>/dev/null | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1
}
# the person ID: a folder made new (.new), moved in place by done_person
person_new() {
  rm -rf "$SD/p/$1.new"
  install -d -m 755 "$SD" "$SD/p" "$SD/p/$1.new"
}
person_done() {
  rm -rf "$SD/p/$1"
  mv "$SD/p/$1.new" "$SD/p/$1"
}

# --- the commands -----------------------------------------------------------------------------------------------------
case "${1-}" in
  status)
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
    w=$((FU > now ? FU - now : 0))
    echo "fails=$FN"
    echo "wait=$w"
    [ "$FN" -ge $BLOCK_AT ] && echo blocked=yes || echo blocked=no
    people | sed 's/^/person=/'
    ;;

  enroll)
    id=$2 kind=$3 user=$4
    valid_id "$id" && valid_user "$user" && { [ "$kind" = cert ] || [ "$kind" = password ]; } || {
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
    primary || {
      cat "$W/err" >&2; exit 6
    }
    install -d -m 755 "$SD"
    [ -s "$SD/fp.priv" ] || fp_make || {
      cat "$W/err" >&2; exit 6
    }
    tag=$(fingerprint "$s")
    r=$?
    [ $r = 2 ] && {
      why="the fingerprint key of this device answers no more on this start (PCR 7 changed: Secure Boot or its keys)"
      echo "$why: forget all, then enrol everybody again" >&2
      exit 6
    }
    [ $r = 0 ] || {
      cat "$W/err" >&2; exit 6
    }
    # another person of this device with the same secret, enrolled or waiting for the certificate: the fingerprint would
    # not tell them apart. The person's own folders are made again (a new enrolment, or one tried again)
    for d in "$SD"/p/*/; do
      b=$(basename "$d")
      [ "${b%.new}" != "$id" ] && [ -s "$d/tag" ] && [ "$(cat "$d/tag")" = "$tag" ] &&
        {
          echo "another person of this device has the same secret" >&2; exit 8
        }
    done
    person_new "$id"
    if [ "$kind" = password ]; then
      (
        umask 077
        pw=$(line)
        [ -n "$pw" ] && printf '%s' "$pw" >"$W/pw"
      ) || {
        echo "no password" >&2; exit 2
      }
      tpm2_create -Q -C "$W/prim.ctx" -i "$W/pw" -p "file:$W/auth" \
        -u "$SD/p/$id.new/pw.pub" -r "$SD/p/$id.new/pw.priv" 2>"$W/err" ||
        {
          cat "$W/err" >&2
          rm -rf "$SD/p/$id.new"; exit 6
        }
      chmod 600 "$SD/p/$id.new"/pw.*
      echo "$user" >"$SD/p/$id.new/user"
      echo "$tag" >"$SD/p/$id.new/tag"
      person_done "$id"
      ev "sign-in with a PIN or a badge: $id enrolled for $user (password sealed in the TPM)"
    else
      # the key is made by the TPM, its authorization read on stdin (never an argument a process list would show)
      python3 "$OTR/lib/signin-keygen.py" "$SD/p/$id.new/key.tss" <"$W/auth" 2>"$W/err" || {
        cat "$W/err" >&2
        rm -rf "$SD/p/$id.new"; exit 6
      }
      # the name in the request does not matter: the certificate authority takes the user's name from the directory
      openssl req "${PROV[@]}" -new -key "$SD/p/$id.new/key.tss" -passin "file:$W/auth" \
        -subj "/CN=$id" -out "$W/req.pem" 2>"$W/err" ||
        {
          cat "$W/err" >&2
          rm -rf "$SD/p/$id.new"; exit 6
        }
      echo "$user" >"$SD/p/$id.new/user"
      echo "$tag" >"$SD/p/$id.new/tag"
      pub_of req "$W/req.pem" >"$SD/p/$id.new/req.pub"
      # FreeRDP of the kiosk reads it: root and the kiosk's group only, not every account (keygen made it 0600)
      chgrp "$(id -gn "$OTR_KIOSK_USER")" "$SD/p/$id.new/key.tss"
      chmod 640 "$SD/p/$id.new/key.tss"
      cat "$W/req.pem"
      ev "sign-in with a PIN or a badge: key made in the TPM for $id ($user), certificate request ready"
    fi
    ;;

  install)
    id=$2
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
    ;;

  forget)
    if [ "${2-}" = all ]; then
      [ -d "$SD/p" ] || [ -e "$SD/fp.priv" ] || exit 0
      rm -rf "$SD/p" "$SD"/fp.*
      ev "sign-in with a PIN or a badge: every person and the fingerprint key removed from this device"
    else
      valid_id "${2-}" || exit 2
      [ -d "$SD/p/$2" ] || [ -d "$SD/p/$2.new" ] || exit 0
      rm -rf "$SD/p/$2" "$SD/p/$2.new"
      ev "sign-in with a PIN or a badge: $2 removed from this device"
    fi
    ;;

  lockout)
    tpm_ok || exit 7
    work
    (
      umask 077
      line >"$W/la"
    )
    [ "$(wc -c <"$W/la")" -ge 16 ] || {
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
    ;;

  unlock)
    rm -f "$FAILS"
    ev "sign-in with a PIN or a badge: unblocked by the manager"
    work
    (
      umask 077
      line >"$W/la"
    )
    [ "$(wc -c <"$W/la")" -ge 16 ] && tpm_ok && [ -f "$SD/lockout" ] && lockout_set || exit 0
    tpm2_dictionarylockout -Q -c -p "file:$W/la" 2>"$W/err" || {
      cat "$W/err" >&2; exit 6
    }
    ev "sign-in with a PIN or a badge: the counter of the TPM back to zero"
    ;;

  find)
    [ "$(id -u)" = 0 ] && [ $# -le 2 ] || exit 2 # at most the name typed
    tpm_ok && [ -s "$SD/fp.priv" ] && [ -n "$(people)" ] || exit 7
    want=${2-}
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
    fails_read
    now=$(date +%s)
    [ "$FN" -ge $BLOCK_AT ] && exit 5
    [ "$FU" -gt "$now" ] && {
      echo $((FU - now)); exit 4
    }
    work
    s=$(line)
    valid_secret "$s" || s=""
    primary || {
      ev "sign-in with a PIN or a badge: the TPM did not answer ($(head -c 200 "$W/err" | tr '\n' ' '))"; exit 6
    }
    tag=""
    [ -n "$s" ] && { tag=$(fingerprint "$s") || {
      r=$?
      if [ $r = 2 ]; then
        gone="the fingerprint key answers no more on this start (PCR 7 changed: Secure Boot or its keys)"
        ev "sign-in with a PIN or a badge: $gone; the manager enrols everybody again"
      else ev "sign-in with a PIN or a badge: the TPM made no fingerprint ($(head -c 200 "$W/err" | tr '\n' ' '))"; fi
      exit 6
    }; }
    hit=""
    if [ -n "$tag" ]; then
      while read -r pid kind user _; do
        [ "$(cat "$SD/p/$pid/tag")" = "$tag" ] || continue
        [ -z "$want" ] || [ "${user,,}" = "${want,,}" ] || continue
        hit="$pid $kind $user"; break
      done < <(people)
    fi
    if [ -z "$hit" ]; then
      fails_add "$want"
      ev "sign-in with a PIN or a badge: secret of nobody for ${want:-a badge} ($FN wrong in a row)"
      [ "$FN" -ge $BLOCK_AT ] && {
        why="this device takes no more until the manager unblocks it"
        ev "sign-in with a PIN or a badge: $BLOCK_AT wrong in a row, $why"
        exit 5
      }
      echo "$FW"; exit 3
    fi
    read -r pid kind user <<<"$hit"
    (
      umask 077
      auth_of "$s" >"$W/auth"
    )
    if [ "$kind" = password ]; then
      tpm2_load -Q -C "$W/prim.ctx" -u "$SD/p/$pid/pw.pub" -r "$SD/p/$pid/pw.priv" -c "$W/pw.ctx" 2>"$W/err" &&
        tpm2_unseal -Q -c "$W/pw.ctx" -p "file:$W/auth" -o "$W/pw" 2>>"$W/err" ||
        {
          ev "sign-in with a PIN or a badge: the TPM did not open the password of $pid ($(head -c 200 "$W/err" |
            tr '\n' ' '))"; exit 6
        }
      fails_forget "$user"
      printf 'password %s %s\n' "$pid" "$user"
      cat "$W/pw"
      echo
    else
      fails_forget "$user"
      printf 'cert %s %s\n' "$pid" "$user"
      cat "$W/auth"
      echo
    fi
    ev "sign-in with a PIN or a badge: $pid for $user"
    ;;

  *)
    use="status | enroll ID cert|password USER | install ID | forget ID|all | lockout | unlock | find [USER]"
    echo "usage: signin-key.sh $use" >&2
    exit 2
    ;;
esac
