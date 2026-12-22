# --- sign-in with a PIN or a badge (signin-key.sh, lib/kiosk-signin.sh, lib/badge.py, ui.py). Sourced by run-tests.sh.
# The container has no TPM: a stand-in of tpm2-tools (below) seals and opens with the authorization as a TPM does,
# makes the HMAC with a key of its own, and answers 0x98e to a wrong authorization. The key made by the TPM provider of
# OpenSSL (a sign-in with a certificate) cannot be stood in for: its request and its certificate are tested apart.
SK=$OTR/signin-key.sh
TS=/tmp/tpmstub; rm -rf $TS; mkdir -p $TS/bin $TS/sys
echo 2 > $TS/sys/tpm_version_major
# the stand-in: every tpm2_* the script uses. -p file:F is the authorization; a sealed object is "AUTH\nDATA"
cat > $TS/bin/tpm2stub <<'EOF'
#!/bin/bash
cmd=${0##*/}; declare -A o; a=()
while [ $# -gt 0 ]; do case "$1" in -Q|--policy-session|-s|-c) if [ "$1" = -c ] && [ "$cmd" != tpm2_dictionarylockout ]; then o[c]=$2; shift; fi; [ "$1" = -s ] && o[s]=1 ;;
  -C|-g|-G|-u|-r|-i|-p|-L|-l|-a|-S|-o|-n|-t) o[${1#-}]=$2; shift ;; *) a+=("$1") ;; esac; shift; done
auth(){ case "$1" in file:*) cat "${1#file:}" ;; *) printf '%s' "$1" ;; esac; }
case $cmd in
  tpm2_createprimary|tpm2_startauthsession|tpm2_policypcr|tpm2_flushcontext) [ -n "${o[c]-}${o[S]-}" ] && : > "${o[c]:-${o[S]}}"; [ -n "${o[L]-}" ] && : > "${o[L]}"; exit 0 ;;
  tpm2_pcrread) echo "sha256:"; echo "  7 : 0x0000"; exit 0 ;;
  tpm2_getcap) echo "  lockoutAuthSet: $([ -f /tmp/tpmstub/lockout ] && echo 1 || echo 0)"; echo "  endorsementAuthSet: 0"; exit 0 ;;
  tpm2_create)
    if [ -n "${o[i]-}" ]; then { auth "${o[p]}"; printf '\n'; cat "${o[i]}"; } > "${o[r]}"; else echo hmackey > "${o[r]}"; fi; echo pub > "${o[u]}" ;;
  tpm2_load) printf '%s' "${o[r]}" > "${o[c]}" ;;
  tpm2_unseal) f=$(cat "${o[c]}"); [ "$(head -1 "$f")" = "$(auth "${o[p]}")" ] || { echo "ERROR: 0x98e authorization failure, DA counter incremented" >&2; exit 1; }
    tail -n +2 "$f" > "${o[o]}" ;;
  tpm2_hmac) [ -f /tmp/tpmstub/pcrbad ] && { echo "ERROR: 0x99d policy check failed" >&2; exit 1; }
    { printf 'stand-in key'; cat; } | sha256sum | cut -c1-64 | python3 -c 'import sys; sys.stdout.buffer.write(bytes.fromhex(sys.stdin.read().strip()))' > "${o[o]}" ;;
  tpm2_dictionarylockout) if [ "${o[s]-}" = 1 ]; then echo "${o[n]} ${o[t]}" > /tmp/tpmstub/da; else [ "$(auth "${o[p]}")" = "$(cat /tmp/tpmstub/lockout)" ] || exit 1; echo cleared > /tmp/tpmstub/da; fi ;;
  tpm2_changeauth) auth "${a[0]}" > /tmp/tpmstub/lockout ;;
esac
EOF
chmod +x $TS/bin/tpm2stub; sed -i "s#/tmp/tpmstub#$TS#g" $TS/bin/tpm2stub
for c in createprimary startauthsession policypcr flushcontext pcrread getcap create load unseal hmac dictionarylockout changeauth; do ln -sf tpm2stub $TS/bin/tpm2_$c; done
# signin-key.sh with the stand-in: its TPM device is /dev/null (a character device), its sysfs the folder above
skey(){ OTR_TPM_DEV=/dev/null OTR_TPM_SYS=$TS/sys PATH=$TS/bin:$PATH $SK "$@"; }
SDIR=/etc/openthinrdp/signin
rm -rf $SDIR /var/lib/openthinrdp/signin-fails $TS/lockout
cp $OTR_CONF /tmp/signin.conf.save
printf 'SIGNIN=pin\nSIGNIN_DESKTOP=station\nDEFAULT_USER=PESA-1\n' > $OTR_CONF

ok "sign-in key: without a TPM 2.0 nothing is enrolled and nothing found (7), status says so" '[ "$($SK status | head -1)" = tpm=no ] &&
  { echo 1234 | $SK enroll p1 password PESA-1 >/dev/null 2>&1; [ $? = 7 ]; } && { echo 1234 | $SK find >/dev/null 2>&1; [ $? = 7 ]; }'
ok "sign-in key: a secret refused says the rule valid_secret holds (PIN 4-12 digits, badge 4-64 digits and letters, badge+PIN), not another one" 'm=$(echo 12 | skey enroll p1 password u 2>&1); [ "$(echo "$m" | wc -l)" = 1 ] && grep -q "PIN of 4 to 12 digits, a badge of 4 to 64" <<< "$m" && ! grep -q "128" <<< "$m"'
ok "sign-in key: an id is letters and digits, a user a user name, a secret a PIN, a badge (digits, lower case letters) or badge+PIN" '{ echo 1234 | skey enroll ../x password u >/dev/null 2>&1; [ $? = 2 ]; } &&
  { echo 1234 | skey enroll p1 password "a b" >/dev/null 2>&1; [ $? = 2 ]; } && { printf "123\npw\n" | skey enroll p1 password u >/dev/null 2>&1; [ $? = 2 ]; } &&
  { echo 1234 | skey enroll p1 other u >/dev/null 2>&1; [ $? = 2 ]; } &&
  ( for b in 04A1B2C3 "04a1 b2" "04a1b2+12ab" "04a1b2+123" "#1234" ""; do printf "%s\npw\n" "$b" | skey enroll p1 password u >/dev/null 2>&1; [ $? = 2 ] || exit 1; done ) && [ ! -d $SDIR/p/p1 ]'
printf '482691735204\nPassword.Pesa1\n' | skey enroll mario password PESA-1 > /tmp/en1.out 2>&1; EN1=$?
printf '7731\nPassword.Pesa1\n' | skey enroll anna password PESA-1 > /tmp/en2.out 2>&1; EN2=$?
printf '482691735204\nAltra\n' | skey enroll luca password PESA-1 > /tmp/en3.out 2>&1; EN3=$?
ok "sign-in key: two people enrolled for the station, their passwords sealed; a third with the same PIN refused (8)" '[ $EN1 = 0 ] && [ $EN2 = 0 ] && [ $EN3 = 8 ] && [ ! -d $SDIR/p/luca ] &&
  skey status | grep -qx "person=mario password PESA-1 .*" && skey status | grep -qx "person=anna password PESA-1 .*"'
# a person waiting for the certificate (a folder .new): another with the same secret refused, the person herself enrolled again
cp -r $SDIR/p/anna $SDIR/p/zeta.new; printf '7731\nAltra\n' | skey enroll luca password PESA-1 >/dev/null 2>&1; EP1=$?; rm -rf $SDIR/p/zeta.new
cp -r $SDIR/p/anna $SDIR/p/anna.new; printf '7731\nPassword.Pesa1\n' | skey enroll anna password PESA-1 >/dev/null 2>&1; EP2=$?
printf 'SIGNIN=badge-pin\n' > $OTR_CONF; printf '04a1b2c3+2468\nPw\n' | skey enroll bea password PESA-1 >/dev/null 2>&1; EP3=$?; skey forget bea
printf 'SIGNIN=pin\nSIGNIN_DESKTOP=station\nDEFAULT_USER=PESA-1\n' > $OTR_CONF
ok "sign-in key: the same secret as a person waiting for the certificate is refused; a person enrolled again is not refused by her own last try; badge+PIN taken" '[ $EP1 = 8 ] &&
  [ ! -d $SDIR/p/luca ] && [ $EP2 = 0 ] && [ ! -d $SDIR/p/anna.new ] && [ -d $SDIR/p/anna ] && [ $EP3 = 0 ]'
ok "sign-in key: the fingerprint key, the fingerprints, the users and the sealed passwords are root s alone; the folders listed for the kiosk" '[ "$(stat -c %a $SDIR/fp.priv)" = 600 ] &&
  [ "$(stat -c %a $SDIR/p/mario/tag)" = 600 ] && [ "$(stat -c %a $SDIR/p/mario/user)" = 600 ] && [ "$(stat -c %a $SDIR/p/mario/pw.priv)" = 600 ] && [ "$(stat -c %a $SDIR/p/mario)" = 755 ] &&
  [ "$(stat -c %a $SDIR/p)" = 755 ]'
ok "sign-in key: the secret is in no file, not even its hash; what the TPM gets is its authorization (32 characters)" '! grep -rq 482691735204 $SDIR &&
  ! grep -rq "$(printf 482691735204 | sha256sum | cut -c1-64)" $SDIR && [ "$(head -1 $SDIR/p/mario/pw.priv | tr -d "\n" | wc -c)" = 32 ]'
F1=$(echo 7731 | skey find PESA-1); FR1=$?
ok "sign-in key: the PIN finds its person, the password of the station comes out" '[ $FR1 = 0 ] && [ "$F1" = "$(printf "password anna PESA-1\nPassword.Pesa1")" ]'
F2=$(echo 7731 | skey find SOMEONE-ELSE); FR2=$?
ok "sign-in key: on the desktop of a station the user is always DEFAULT_USER, whatever the kiosk asks" '[ $FR2 = 0 ] && [ "$(echo "$F2" | head -1)" = "password anna PESA-1" ]'
# the same at the same time: four wrong secrets are four in the count; a lock not given in time is a failure (6), nothing counted
rm -f /var/lib/openthinrdp/signin-fails; for i in 1 2 3 4; do ( echo 0000 | skey find >/dev/null 2>&1 ) & done; wait; PAR=$(cut -d" " -f1 /var/lib/openthinrdp/signin-fails)
rm -f /var/lib/openthinrdp/signin-fails; flock /run/openthinrdp-signin.lock sleep 4 & sleep 0.5; echo 0000 | OTR_LOCK_WAIT=1 skey find >/dev/null 2>&1; LKR=$?; wait
ok "sign-in key: wrong secrets tried at the same time are all counted; with the lock held and not let go the answer is 6 and nothing is counted" '[ "$PAR" = 4 ] && [ $LKR = 6 ] && [ ! -e /var/lib/openthinrdp/signin-fails ]'
rm -f /var/lib/openthinrdp/signin-fails
for i in 1 2 3 4; do echo 0000 | skey find >/dev/null 2>&1; done; echo 0000 | skey find > /tmp/w5.out 2>&1; W5=$?
echo 7731 | skey find > /tmp/w6.out 2>&1; W6=$?
ok "sign-in key: 4 wrong PINs are only counted; the 5th brings a minute of wait, in which even the right PIN waits (4, the seconds)" '[ $W5 = 3 ] && [ "$(cat /tmp/w5.out)" = 60 ] && [ $W6 = 4 ] &&
  [ "$(cat /tmp/w6.out)" -gt 50 ] && [ "$(cat /tmp/w6.out)" -le 60 ] && skey status | grep -qx fails=5'
echo "19 0" > /var/lib/openthinrdp/signin-fails; echo 0000 | skey find >/dev/null 2>&1; B20=$?; echo 7731 | skey find >/dev/null 2>&1; B21=$?
ok "sign-in key: at 20 wrong in a row the device takes no more PINs (5), the right one neither, until the manager unblocks it" '[ $B20 = 5 ] && [ $B21 = 5 ] && skey status | grep -qx blocked=yes &&
  grep -q "20 wrong in a row, this device takes no more" /var/log/openthinrdp/events.log'
echo whatever | skey unlock >/dev/null 2>&1; UL=$?; echo 482691735204 | skey find > /tmp/ul.out 2>&1; UF=$?
ok "sign-in key: unlock brings the count back to zero; the right PIN works again and a success clears the count" '[ $UL = 0 ] && [ $UF = 0 ] && [ "$(head -1 /tmp/ul.out)" = "password mario PESA-1" ] && [ ! -e /var/lib/openthinrdp/signin-fails ]'
FPOK=$(skey status | grep ^fp=)
: > $TS/pcrbad; echo 482691735204 | skey find >/dev/null 2>&1; PB=$?; FPB=$(skey status | grep ^fp=); printf '9999\npw\n' | skey enroll eva password PESA-1 > /tmp/pb.out 2>&1; PBE=$?; rm -f $TS/pcrbad
ok "sign-in key: when the TPM makes no fingerprint (another start: PCR 7 changed) nothing is found and nothing counted (6); status says fp=broken, enroll asks for forget all" '[ $PB = 6 ] &&
  [ ! -e /var/lib/openthinrdp/signin-fails ] && [ "$FPOK" = fp=ok ] && [ "$FPB" = fp=broken ] && [ $PBE = 6 ] && grep -q "forget all, then enrol everybody again" /tmp/pb.out && [ ! -d $SDIR/p/eva ] &&
  grep -q "fingerprint key answers no more on this start" /var/log/openthinrdp/events.log'
echo short | skey lockout >/dev/null 2>&1; LS=$?; echo 0123456789abcdef0123 | skey lockout >/dev/null 2>&1; LO=$?
ok "sign-in key: the lockout of the TPM gets the password of the manager (16 characters at least) and its limits above ours" '[ $LS = 2 ] && [ $LO = 0 ] &&
  [ "$(cat $TS/lockout)" = 0123456789abcdef0123 ] && [ "$(cat $TS/da)" = "32 7200" ] && skey status | grep -qx lockout=ours'
echo "3 0" > /var/lib/openthinrdp/signin-fails; echo - | skey unlock >/dev/null 2>&1; UN=$?; UNDA=$(cat $TS/da); UNF=$([ -e /var/lib/openthinrdp/signin-fails ] && echo kept || echo cleared)
echo "3 0" > /var/lib/openthinrdp/signin-fails; echo wrongpassword123456 | skey unlock >/dev/null 2>&1; UW=$?; UWF=$([ -e /var/lib/openthinrdp/signin-fails ] && echo kept || echo cleared)
echo 0123456789abcdef0123 | skey unlock >/dev/null 2>&1; UR=$?
ok "sign-in key: unlocking the TPM needs that password; without one (- or empty) the TPM is not tried, and the count of the device goes back to zero in any case" '[ $UN = 0 ] &&
  [ "$UNDA" = "32 7200" ] && [ $UNF = cleared ] && [ $UW = 6 ] && [ $UWF = cleared ] && [ $UR = 0 ] && [ "$(cat $TS/da)" = cleared ]'
rm -f $SDIR/lockout; LF=$(skey status | grep ^lockout=)
ok "sign-in key: a lockout password set by another system is said (foreign), and no new one taken over it" '[ "$LF" = lockout=foreign ] && { echo 0123456789abcdef0123 | skey lockout >/dev/null 2>&1; [ $? = 7 ]; }'
rm -f $TS/lockout $TS/da
printf 'SIGNIN=pin\nSIGNIN_DESKTOP=personal\n' > $OTR_CONF
printf '5555\nPw.Of.Rossi\n' | skey enroll rossi password ROSSI > /dev/null 2>&1
P1=$(echo 5555 | skey find rossi); P2=$(echo 5555 | skey find BIANCHI); P2R=$?; P3=$(echo 5555 | skey find)
ok "sign-in key: a personal desktop: the PIN opens only the user typed (any case); with nobody named (a badge) the secret says who" '[ "$(echo "$P1" | head -1)" = "password rossi ROSSI" ] &&
  [ $P2R = 3 ] && [ "$(echo "$P3" | head -1)" = "password rossi ROSSI" ]'
# canaries outside the person's folder, one beside the sign-in folder and one inside it, named by a path: both must still be there
CAN=$(dirname $SDIR)/otr-canary; mkdir -p $CAN $SDIR/canary-in; touch $CAN/f $SDIR/canary-in/f
skey forget anna; skey forget ../../otr-canary >/dev/null 2>&1; skey forget ../canary-in >/dev/null 2>&1; skey forget /etc >/dev/null 2>&1
ok "sign-in key: forget takes one person away, a name that is a path nothing (canaries beside and inside the folder stay)" '[ ! -d $SDIR/p/anna ] && [ -d $SDIR/p/mario ] && [ -f $CAN/f ] && [ -f $SDIR/canary-in/f ] && [ -d /etc/openthinrdp ]; r=$?; rm -rf $CAN $SDIR/canary-in; [ $r = 0 ]'
# a certificate: the request of enroll (here a key of OpenSSL, the TPM cannot be stood in for), the certificate of it
mkdir -p $SDIR/p/cert1.new && openssl req -x509 -newkey rsa:2048 -nodes -keyout /tmp/c1.key -subj /CN=cert1 -days 2 -out /tmp/c1.pem >/dev/null 2>&1 \
  && { set -o pipefail; openssl x509 -in /tmp/c1.pem -noout -pubkey | openssl pkey -pubin -outform DER | sha256sum | cut -d" " -f1 > $SDIR/p/cert1.new/req.pub; r=$?; set +o pipefail; [ $r = 0 ] && [ -s $SDIR/p/cert1.new/req.pub ]; } \
  && echo PESA-1 > $SDIR/p/cert1.new/user && echo deadbeef > $SDIR/p/cert1.new/tag && echo key > $SDIR/p/cert1.new/key.tss
openssl req -x509 -newkey rsa:2048 -nodes -keyout /tmp/c2.key -subj /CN=other -days 2 -out /tmp/c2.pem >/dev/null 2>&1
skey install cert1 < /tmp/c2.pem >/dev/null 2>&1; CI1=$?; HALF=$(skey status | grep -c "^person=cert1")
skey install cert1 < /tmp/c1.pem >/dev/null 2>&1; CI2=$?
ok "sign-in key: a person waiting for the certificate is not listed; only the certificate of the request is installed, readable by the kiosk" '[ $HALF = 0 ] && [ $CI1 = 2 ] && [ $CI2 = 0 ] &&
  [ -s $SDIR/p/cert1/cert.pem ] && [ "$(stat -c %a $SDIR/p/cert1/cert.pem)" = 644 ] && skey status | grep -q "^person=cert1 cert PESA-1 "'
RS=$(sed -n '/^  SST=\$("\$OTR\/signin-key.sh" status/,/^  echo "SIGNIN_PEOPLE=/p' $OTR/lib/report-status.sh)
( export OTR_TPM_DEV=/dev/null OTR_TPM_SYS=$TS/sys PATH=$TS/bin:$PATH; eval "$RS" ) > /tmp/rs.out 2>&1
ok "report: the sign-in of the device for the manager: the TPM, its lockout, the fingerprint key, the wrong ones, blocked, who is enrolled (id, kind, user only)" '[ "$(echo "$RS" | wc -l)" = 3 ] &&
  grep -qx SIGNIN_TPM=yes /tmp/rs.out && grep -qx SIGNIN_FP=ok /tmp/rs.out && grep -qx SIGNIN_LOCKOUT=open /tmp/rs.out && grep -qx SIGNIN_FAILS=0 /tmp/rs.out &&
  grep -qx SIGNIN_BLOCKED=no /tmp/rs.out && grep -qx "SIGNIN_PEOPLE=cert1:cert:PESA-1 mario:password:PESA-1 rossi:password:ROSSI" /tmp/rs.out && ! grep -q "482691735204\|deadbeef" /tmp/rs.out'
cp -a $SDIR /tmp/signin.keep; skey forget all; FA=$(skey status | grep ^fp=); printf '482691735204\nPassword.Pesa1\n' | skey enroll mario password PESA-1 >/dev/null 2>&1; FAE=$?
ok "sign-in key: forget all takes everybody away with the fingerprint key; the next enrolment makes a new one" '[ "$FA" = fp=none ] && [ $FAE = 0 ] && skey status | grep -qx fp=ok &&
  [ "$(skey status | grep -c ^person=)" = 1 ] && grep -q "every person and the fingerprint key removed" /var/log/openthinrdp/events.log'
rm -rf $SDIR; mv /tmp/signin.keep $SDIR
ok "sign-in key: the key is made by the TPM, its authorization read on stdin, never the secret, never an argument; a short one is refused with its message" '! grep -q "user-auth:" $SK &&
  grep -qF "python3 \"\$OTR/lib/signin-keygen.py\" \"\$SD/p/\$id.new/key.tss\" < \"\$W/auth\"" $SK && e=$(echo 1234 | python3 $OTR/lib/signin-keygen.py /tmp/k.tss 2>&1 >/dev/null); r=$?; [ $r = 1 ] &&
  [ "$e" = "the authorization must be 32 hexadecimal characters" ] && e2=$(printf "%032d\n" 7 | python3 $OTR/lib/signin-keygen.py /tmp/k.tss 2>&1 >/dev/null); [ "$e2" != "$e" ] &&
  [ ! -s /tmp/k.tss ] && grep -qF "(b\"parent\", b\"0x4000000B\")" $OTR/lib/signin-keygen.py'
ok "sign-in key: find takes the name typed and nothing more (the sudo rule lets any argument follow it)" 'echo 482691735204 | skey find rossi extra >/dev/null 2>&1; [ $? = 2 ]'
ok "sign-in key: the kiosk may only ask whose secret it is (sudo signin-key.sh find), the rest is the manager s (root over SSH)" 'grep -qF ", /opt/openthinrdp/signin-key.sh find, /opt/openthinrdp/signin-key.sh find *," /src/rootfs/etc/sudoers.d/openthinrdp &&
  ! grep -qE "signin-key.sh (status|enroll|install|forget|lockout|unlock)" /src/rootfs/etc/sudoers.d/openthinrdp &&
  grep -qx "getent group tss >/dev/null && usermod -aG tss kiosk" /src/image/lb/hook.chroot && grep -qF "usermod -aG tss \"\$OTR_KIOSK_USER\"" $OTR/boot.sh'
ok "sign-in settings: password by default, the Windows password as a way out off; the values (anything but on is off), the minutes, the NetBIOS name and the domain controllers checked; kept for the management folder" '[ "$(cfg SIGNIN)" != x ] &&
  grep -q "^SIGNIN=password$" $OTR_DEFAULTS && grep -q "^SIGNIN_PASSWORD=off$" $OTR_DEFAULTS && grep -q "^SIGNIN_DESKTOP=station$" $OTR_DEFAULTS &&
  check x "$(printf "SIGNIN=badge-pin\nSIGNIN_PASSWORD=on\nSIGNIN_DESKTOP=personal\nSIGNIN_LOCK=15\nSIGNIN_KDCS=dc1.example.test dc2.example.test\nSIGNIN_NETBIOS=EXAMPLE\nBADGE_READER=ffff:0035")" &&
  [ "$(printf "SIGNIN_PASSWORD=maybe\n" > $T; $OTR/save-config.sh $T --print 2>/dev/null | grep "^SIGNIN_PASSWORD=")" = SIGNIN_PASSWORD=off ] && ! check x "SIGNIN_LOCK=999" &&
  ! check x "SIGNIN_NETBIOS=ABCDEFGHIJKLMNOP" && ! check x "SIGNIN_KDCS=dc1.example.test bad/name" && ! check x "BADGE_READER=nope" &&
  grep -q "^&fixed SIGNIN SIGNIN_PASSWORD SIGNIN_DESKTOP SIGNIN_LOCK SIGNIN_KDCS SIGNIN_NETBIOS BADGE_READER$" $OTR/settings.schema'

# the kiosk: the screen, whose secret it is, the Kerberos and the options of FreeRDP
(
  kload; otr_lang_load $OTR/lang/en.txt
  ui(){ printf '%s\n' "$@" > /tmp/ui.args; return 0; }
  # SIGNIN off, or nobody enrolled: the password as always
  printf 'SIGNIN=password\n' > $OTR_CONF; cfg_load; signin_ui; echo "[$SIGNIN_UI]" > /tmp/ui.off
  # (the container has no TPM: its device stood in for)
  SIGNIN_TPM=/dev/null
  printf 'SIGNIN=pin\nDEFAULT_USER=PESA-1\n' > $OTR_CONF; cfg_load
  mv $SDIR/p /tmp/p.away; signin_ui; echo "[$SIGNIN_UI]" > /tmp/ui.nobody
  # only a person waiting for the certificate: nobody can sign in yet
  mkdir -p $SDIR/p/wait.new; : > $SDIR/p/wait.new/user; signin_ui; echo "[$SIGNIN_UI]" > /tmp/ui.waiting; rm -rf $SDIR/p; mv /tmp/p.away $SDIR/p
  signin_ui; echo "[$SIGNIN_UI] $SIGNIN_FIXED" > /tmp/ui.pin
  printf 'SIGNIN=badge\nSIGNIN_DESKTOP=personal\n' > $OTR_CONF; cfg_load; signin_ui; echo "[$SIGNIN_UI] $SIGNIN_FIXED" > /tmp/ui.badge
  SIGNIN_TPM=/dev/tpmrm0
  # signin_find through sudo (stood in for: the answer of signin-key.sh find)
  sudo(){ if [ "$3" = find ]; then cat > /tmp/sf.in; printf "$SF_OUT"; return $SF_RC; fi; command sudo "$@"; }
  U=x P=y SF_OUT='password mario PESA-1\nPassword.Pesa1\n' SF_RC=0; signin_find x 482691735204 && echo "$SIGNIN_KIND|$SIGNIN_ID|$U|$P" > /tmp/sf.ok; cp /tmp/sf.in /tmp/sf.in1
  SF_OUT='120\n' SF_RC=4; signin_find x 1; echo "rc=$? $(grep -c "2 min" /tmp/ui.args)" > /tmp/sf.wait
  SF_OUT='' SF_RC=5; signin_find x 1; grep -qF "$L_SIGNIN_BLOCKED" /tmp/ui.args && echo blocked > /tmp/sf.blocked
  SF_OUT='0\n' SF_RC=3; signin_find x 1; grep -qF "$L_SIGNIN_WRONG" /tmp/ui.args && echo wrong > /tmp/sf.wrong
  # Kerberos: the realm, the authority, the domain controllers, the NetBIOS name
  mkdir -p /etc/openthinrdp/ca
  printf 'DOMAIN=example.test\n' > $OTR_CONF; cfg_load
  rm -f /etc/openthinrdp/ca/*.crt; signin_krb5 && echo made > /tmp/sk.noca || echo refused > /tmp/sk.noca
  openssl req -x509 -newkey rsa:2048 -nodes -keyout /tmp/ca.key -subj /CN=Test-CA -days 2 -out /etc/openthinrdp/ca/test.crt >/dev/null 2>&1
  printf 'DOMAIN=example.test\nSIGNIN_KDCS=dc1.example.test dc2.example.test\n' > $OTR_CONF; cfg_load
  signin_krb5 && cp $OTR_KRUN/krb5-signin.conf /tmp/sk.conf || echo refused > /tmp/sk.conf
  # FreeRDP: what it gets (stood in for), with a certificate and with the password
  xfreerdp3(){ cat <&3 > /tmp/frdp.args; printf '%s|%s|%s\n' "${KRB5_CONFIG-}" "${OPENSSL_CONF-}" "${TPM2OPENSSL_TCTI-}" > /tmp/frdp.env; }
  setsid(){ [ "$1" = -w ] && shift; "$@"; }; stdbuf(){ shift; "$@"; }
  krb_host(){ echo broker1.example.test; }; usb_reclaim(){ :; }; usb_opt(){ :; }; touch_ids(){ :; }; audio_defaults(){ :; }
  frdp_caps(){ HASCAM=0 HASUDP=0 NTLMPKG=n KRBPKG=k MTUDP=(); }; cam_id(){ :; }; usb_opt_ids(){ :; }
  printf 'DOMAIN=example.test\nRDP_AUTH=ntlm\n' > $OTR_CONF; cfg_load
  SIGNIN_KIND=cert SIGNIN_ID=mario; ( connect 'PESA-1' 0123456789abcdef0123456789abcdef rdbroker.example.test ); cp /tmp/frdp.args /tmp/frdp.cert; cp /tmp/frdp.env /tmp/frdp.certenv
  SIGNIN_KIND=""; ( connect u1 secret rdbroker.example.test ); cp /tmp/frdp.args /tmp/frdp.pw; cp /tmp/frdp.env /tmp/frdp.pwenv
  rm -rf /etc/openthinrdp/ca /tmp/ca.key
)
ok "kiosk: the PIN or the badge only with SIGNIN set, a TPM and somebody enrolled; the station fixes its user, a personal desktop does not" '[ "$(cat /tmp/ui.off)" = "[]" ] &&
  [ "$(cat /tmp/ui.nobody)" = "[]" ] && [ "$(cat /tmp/ui.waiting)" = "[]" ] && [ "$(cat /tmp/ui.pin)" = "[pin] 1" ] && [ "$(cat /tmp/ui.badge)" = "[badge] 0" ]'
ok "kiosk: whose secret it is comes from signin-key.sh find (the secret on stdin): kind, person, user, credential" '[ "$(cat /tmp/sf.ok)" = "password|mario|PESA-1|Password.Pesa1" ] && [ "$(cat /tmp/sf.in1)" = 482691735204 ]'
ok "kiosk: a wrong PIN, a wait (said in minutes), a device blocked: each said, back to the sign-in" '[ "$(cat /tmp/sf.wait)" = "rc=1 1" ] && grep -qx blocked /tmp/sf.blocked && grep -qx wrong /tmp/sf.wrong'
ok "kiosk: a sign-in with a certificate needs the authority of the site on the device" 'grep -qx refused /tmp/sk.noca'
ok "kiosk: the Kerberos of a certificate names the realm, the authority, every domain controller, the NetBIOS name as the same domain" 'grep -qx " default_realm = EXAMPLE.TEST" /tmp/sk.conf &&
  grep -qx " canonicalize = true" /tmp/sk.conf && grep -q "^ pkinit_anchors = FILE:.*/signin-ca.pem$" /tmp/sk.conf && grep -qx " pkinit_kdc_hostname = dc1.example.test" /tmp/sk.conf &&
  grep -qx " pkinit_kdc_hostname = dc2.example.test" /tmp/sk.conf && grep -qx " EXAMPLE = {" /tmp/sk.conf && [ "$(grep -cx "  kdc = dc[12].example.test" /tmp/sk.conf)" = 2 ]'
ok "kiosk: with a certificate FreeRDP gets the key in the TPM as a smart card, NLA with Kerberos only (also with RDP_AUTH=ntlm), the broker by its own name" 'grep -qx "/smartcard-logon:cert:/etc/openthinrdp/signin/p/mario/cert.pem,key:/etc/openthinrdp/signin/p/mario/key.tss" /tmp/frdp.cert &&
  grep -qx "/p:0123456789abcdef0123456789abcdef" /tmp/frdp.cert && grep -qx "/sec:nla" /tmp/frdp.cert && grep -qx "/auth-pkg-list:k" /tmp/frdp.cert && ! grep -qx "/auth-pkg-list:n" /tmp/frdp.cert &&
  grep -qx "/v:broker1.example.test" /tmp/frdp.cert && grep -qx ".*/krb5-signin.conf|/opt/openthinrdp/lib/openssl-tpm2.cnf|device:/dev/tpmrm0" /tmp/frdp.certenv'
ok "kiosk: a sign-in with the password is the one of before (no smart card, NTLM as set, the system Kerberos and OpenSSL)" '! grep -q "^/smartcard-logon" /tmp/frdp.pw &&
  grep -qx "/p:secret" /tmp/frdp.pw && grep -qx "/auth-pkg-list:n" /tmp/frdp.pw && [ "$(cat /tmp/frdp.pwenv)" = "||" ]'
# one turn of the sign-in loop, with the screen's steps stood in for: a person signs in (KIND = how), the session opens its
# window (the real sw_window_up, where a password is remembered) and ends; then what is left at the next turn
sturn(){ ( kload; rm -f $OTR_KRUN/kiosk.helped; : > /tmp/st.out; n=0
    form_sig(){ echo; }; settings_load(){ :; }; notice_band(){ :; }; look(){ :; }; otr_keyboard(){ echo "$KBSET"; }; kbd_set(){ :; }
    pointer_show(){ :; }; ev(){ :; }; usb_corner(){ :; }; remember_ok(){ echo "remember $1 $2" >> /tmp/st.out; }
    sign_in_screen(){ n=$((n + 1)); [ $n = 1 ] && return 0; echo "left P=$P KIND=$SIGNIN_KIND ID=$SIGNIN_ID" >> /tmp/st.out; exit 0; }
    sign_in_action(){ return 0; }; sign_in_elsewhere(){ return 0; }
    sign_in_who(){ U=mario P=s3cret SIGNIN_KIND=$KIND SIGNIN_ID=${KIND:+mario}; }
    session(){ local t0=0 t1=0 t2=0 t3 now=10 mode= B=b fp= s3 first=b a ucp usbrel; sw_window_up >/dev/null; return 5; }
    sign_in_loop ); cat /tmp/st.out; }
ok "kiosk: the credential of a PIN or a badge is never remembered as a password and leaves the memory with the session" '[ "$(KIND=cert sturn)" = "left P= KIND= ID=" ] && [ "$(KIND=password sturn)" = "left P= KIND= ID=" ] &&
  [ "$(KIND= sturn)" = "remember mario s3cret
left P=s3cret KIND= ID=" ]'
# the automatic sign-in with the remembered password: the one line of sign_in_screen that reads it
AUL=$(sed -n '/^  AUTOL=""; \[ "\$AUTO" = 1 \]/p' $KSH)
auto(){ ( AUTO=1 SIGNIN_UI=$1 k=; KV=$2; cfgv(){ printf -v "$1" %s "$KV"; }; sudo(){ printf 'mario\ts3cret'; }; eval "$AUL"; echo "[$AUTOL]" ); }
ok "kiosk: with a PIN or a badge the remembered password never signs in by itself" '[ -n "$AUL" ] && [ "$(auto "" on)" = "[mario	s3cret]" ] && [ "$(auto pin on)" = "[]" ] && [ "$(auto badge on)" = "[]" ] && [ "$(auto "" off)" = "[]" ]'
# (its end, "back to the sign-in with no message", is run in kiosk-tests.sh; source check: the watch of a running session)
ok "kiosk: during a session the badge and the minutes without input are looked at" 'grep -qF "signin_leave_check \"\$fp\" && continue" $KSH'
# the leaving: a badge shown during the session, the minutes without input
(
  kload; SIGNIN_KIND=cert; kill(){ echo "kill $*" >> /tmp/lv.kill; }; rm -f /tmp/lv.kill $OTR_KRUN/kiosk.signinleft
  echo 123456 > $BADGE_TAP; signin_leave_check 4242 && echo left > /tmp/lv.badge
  printf 'SIGNIN_LOCK=10\n' > $OTR_CONF; cfg_load; SIGNIN_IDLE_T=0
  xprintidle(){ echo 300000; }; signin_leave_check 4242 && echo left > /tmp/lv.early || echo stays > /tmp/lv.early
  SIGNIN_IDLE_T=0; xprintidle(){ echo 600000; }; signin_leave_check 4242 && echo left > /tmp/lv.idle
  cp $OTR_KRUN/kiosk.signinleft /tmp/lv.why; rm -f $OTR_KRUN/kiosk.signinleft $BADGE_NEXT
)
ok "kiosk: a badge shown during the session ends it here and signs in next; nobody at the device for SIGNIN_LOCK minutes ends it too" 'grep -qx left /tmp/lv.badge && grep -qx stays /tmp/lv.early &&
  grep -qx left /tmp/lv.idle && grep -qx "idle 10" /tmp/lv.why && [ "$(grep -c "kill -TERM 4242" /tmp/lv.kill)" = 2 ]'
ok "badge reader and sign-in screen: Python that compiles; the readers taken for the kiosk (EVIOCGRAB), the badge number never typed into Windows" 'python3 -m py_compile $OTR/lib/badge.py &&
  python3 -m py_compile $OTR/ui.py && grep -q "EVIOCGRAB = 0x40044590" $OTR/lib/badge.py && grep -q ".--user-fixed., action=.store_true." $OTR/ui.py &&
  grep -q "send(badge_code + .+. + ep.get_text()" $OTR/ui.py'
# badge-pin: the note of the badge is changed when the badge is read: the name has to be its own, or a later assignment of the same name turns it
# into a box of the screen and the PIN field never comes; a reader another program holds is let go, not kept open
ok "sign-in screen: the note of the badge has a name of its own; the badge read as signin-key.sh takes it; the reader grab is run in pyprograms-tests" '[ "$(grep -c "^ *badge_label = " $OTR/ui.py)" = 1 ] &&
  ! grep -q "^ *bl = label" $OTR/ui.py && grep -q "badge_label.set_text(" $OTR/ui.py && grep -qF "re.fullmatch(r'"'"'[0-9a-z]{4,64}'"'"', c)" $OTR/ui.py'
# the user the kiosk asks signin-key.sh for: the station's, the one typed with a PIN, nobody with a badge on a personal desktop
SUB=$(sed -n '/^    if \[ "\$SIGNIN_FIXED" = 1 \]; then cfgv U DEFAULT_USER$/,/^    elif/p' $KSH)
subu(){ ( SIGNIN_UI=$1 SIGNIN_FIXED=$2 U=typed; cfgv(){ printf -v "$1" '%s' STATION; }; eval "$SUB"; echo "$U" ); }
ok "kiosk: the user asked for a PIN or a badge: the station s always, the one typed with a PIN, nobody with a badge on a personal desktop" '[ "$(echo "$SUB" | wc -l)" = 2 ] &&
  [ "$(subu pin 1)" = STATION ] && [ "$(subu badge 1)" = STATION ] && [ "$(subu pin 0)" = typed ] && [ "$(subu badge 0)" = "" ] && [ "$(subu badge-pin 0)" = "" ]'
# SIGNIN_PASSWORD: the block of the sign-in screen that offers the Windows password instead, for one sign-in
PWB=$(sed -n '/^  OTHERL=""$/,/^  fi$/p' $KSH)
pwcase(){ ( SIGNIN_UI=$1; SIGNIN_FIXED=1; PWASK=$3; L_SPIN_INSTEAD=back; L_SPASSWORD_INSTEAD=pw
  cfgv(){ printf -v "$1" '%s' "$PWSET"; }; PWSET=$2; eval "$PWB"; echo "$SIGNIN_UI|$SIGNIN_FIXED|$OTHERL|$PWASK" ); }
ok "sign-in screen: SIGNIN_PASSWORD offers the Windows password for one sign-in (said in the access log) and back; off, only the PIN or the badge" '[ "$(echo "$PWB" | wc -l)" -ge 6 ] &&
  [ "$(pwcase pin off 1)" = "pin|1||0" ] && [ "$(pwcase badge on 0)" = "badge|1|pw|0" ] && [ "$(pwcase pin on 1)" = "|0|back|1" ] && [ "$(pwcase "" on 1)" = "|1||1" ] &&
  grep -qF "3|4|5|6|7|8|9|10|11|143" $KSH && grep -qx "    PWASK=\$((1 - PWASK))" $KSH && grep -qF "ev \"sign-in with a PIN or a badge: the Windows password asked instead" $KSH &&
  grep -A3 "^  U=\${OUT%%|\*}" $KSH | grep -qx "  PWASK=0" && grep -qF "leave(11, " $OTR/ui.py && grep -qx "SIGNIN_PASSWORD=off" $OTR/defaults.conf'
ok "sign-in image: the Kerberos for Windows Server 2025 and the TPM provider built with FreeRDP, tpm2-tools in the image" 'grep -qx "bash /inside-krb5.sh" /src/image/freerdp/inside-debs.sh &&
  grep -qF "inside-krb5.sh\":/inside-krb5.sh:ro" /src/image/freerdp/build-debs.sh && grep -qF "\"\$IMG\" bash /inside-tpm2-openssl.sh" /src/image/freerdp/build-debs.sh &&
  grep -qx "FREERDP_OPTIONAL=\"openthinrdp-krb5 tpm2-openssl\"" /src/image/common.sh && grep -q "freerdp_copy /out/freerdp" /src/image/lb/inside.sh && grep -qx "tpm2-tools" /src/image/lb/packages.list &&
  grep -q "case TPM2_RH_ENDORSEMENT:" /src/image/freerdp/tpm2-openssl-endorsement-parent.patch'
ok "OpenSSL for the TPM keeps everything else on the default provider" 'grep -qx "default_properties = ?provider=default" $OTR/lib/openssl-tpm2.cnf &&
  [ "$(grep -c "^activate = 1" $OTR/lib/openssl-tpm2.cnf)" = 2 ] && OPENSSL_CONF=$OTR/lib/openssl-tpm2.cnf openssl dgst -sha256 /etc/hostname >/dev/null 2>&1'
rm -rf $SDIR /var/lib/openthinrdp/signin-fails $TS /tmp/c1.* /tmp/c2.* /tmp/frdp.* /tmp/sf.* /tmp/ui.* /tmp/lv.* /tmp/rs.out /tmp/sk.* /tmp/en*.out /tmp/w*.out /tmp/ul.out /tmp/pb.out
cp /tmp/signin.conf.save $OTR_CONF; cfg_load
