# Tests of hardening, the kiosk account, settings.schema, a release complete. Sourced by run-tests.sh (ok, $OTR).
# --- hardening
ok "the live system boots with noroot (live-config gives the kiosk account no sudo)" \
  '( G=/src/image/iso/grub.cfg; iso_path=; eval "$(sed -n "s/^set \(live\|install\)=/\1=/p" $G)"
  for c in "$live" "$install"; do [[ " $c " == *" boot=live "*" username=kiosk noroot "* ]] || exit 1; done
  lacks "$(grep -E "^\s+linux" $G)" "boot=live" )'
# the names to look for are of real sites: kept out of the repository, given in OTR_REAL_NAMES (a regex for grep -E)
if [ -n "${OTR_REAL_NAMES-}" ]; then
  ok "no names of devices or people of a real site in the code, the issues are named by number" \
    'none -rniE "$OTR_REAL_NAMES" /src/rootfs /src/image'
else
  echo "SKIP: no names of real sites to look for in the code (OTR_REAL_NAMES not set)"
fi
# --- the kiosk account. Its scripts run as root through otrd, which sets SUDO_UID (the kiosk cannot): asK calls them as
# otrd does; root's own callers have no SUDO_UID. ksave FILE [--print] [--heal]: the save otrd makes for the kiosk
KU=$(id -u kiosk)
KG=$(id -g kiosk)
asK() { SUDO_UID=$KU SUDO_GID=$KG SUDO_USER=kiosk "$@"; }
ksave() { asK python3 -c 'import sys; sys.path.insert(0, sys.argv.pop(1))
from pathlib import Path
from otr import conf, files
from otr.settings import save
from otr.settings.device import Device
given, how = conf.parse(files.read(Path(sys.argv[1]))), sys.argv[2:]
done, lines = save.save(given, Device(for_kiosk=True), heal="--heal" in how, only_check="--print" in how)
print(*lines, sep="\n")
sys.exit(not done)' "$OTR" "$@"; }
KFD=$(mktemp -d)
chmod 755 "$KFD" # the files of kf are all in this folder, removed with it at the end of this file
kf() {
  local f
  f=$(mktemp -p "$KFD")
  printf "$1" >$f
  chown kiosk: "$f"
  echo "$f"
}
otr_pin_check() { case $(printf '%s\n' "$1" | "$OTR/run" settings.pin check) in ok) return 0 ;; locked) return 2 ;;
  *) return 1 ;; esac; }
otr_pin_migrate() { "$OTR/run" settings.pin migrate; }
otr_pin_isset() { python3 -c 'import sys; sys.path.insert(0, "/opt/openthinrdp"); from otr import conf; from '\
'otr.settings import pin; sys.exit(not pin.is_set(conf.Layers()))';
  }
# the save of the kiosk: the PIN, nothing of the management folder
PINH=$(printf 1234 | sha256sum | cut -c1-64)
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" >$OTR_SITE
: >$OTR_CONF
rm -f "$OTR_LIB/pin-fails"
ok "kiosk: with a PIN, a save without it or with a wrong one is refused, the right one taken; PIN never stored" \
  'f=$(kf "TITLE=a\n"); ksave $f | grep -q "PIN of the settings is missing or wrong" &&
  [ "$(cfg TITLE)" != a ] && f=$(kf "TITLE=a\nSETTINGS_PIN=9999\n") && refuses ksave $f &&
    f=$(kf "TITLE=a\nSETTINGS_PIN=1234\n") && ksave $f >/dev/null &&
  [ "$(cfg TITLE)" = a ] && none "^SETTINGS_PIN=" $OTR_CONF &&
    grep -q "settings: wrong PIN (settings page for the kiosk account)" $OTR_EVENTS'
ok "kiosk: the same save from root (settings.folder, the first boot) needs no PIN" 'printf "TITLE=b\n" > "$T";
  $OTR/save-config.sh "$T" >/dev/null && [ "$(cfg TITLE)" = b ]'
ok "kiosk: five wrong PINs lock the PIN for a minute, the right one included" 'for i in 1 2 3 4 5;
  do ksave $(kf "TITLE=x\nSETTINGS_PIN=0000\n") >/dev/null; done; ksave $(kf "TITLE=c\nSETTINGS_PIN=1234\n") |
  grep -q "Too many wrong PINs" &&
  [ "$(cfg TITLE)" = b ] && rm -f $OTR_LIB/pin-fails && ksave $(kf "TITLE=c\nSETTINGS_PIN=1234\n") >/dev/null &&
    [ "$(cfg TITLE)" = c ]'
# The saved password of the management folder stays with the saved server. The kiosk may name any server in MGMT_SHARE
# (the settings screen is its own), and report.run would mount the new one with the saved account: a save from the kiosk
# that names another server without a password typed now is refused, with a PIN set (the right one typed) and without.
# One of root (settings.folder moves the folder, the devices follow with their saved account) is not asked, nor a
# folder of the same server.
MPS=/tmp/mgmt-pinstate
rm -rf "$MPS"
mkdir "$MPS"
for f in OTR_SITE OTR_PIN OTR_PIN_SITE; do [ -e "${!f}" ] && cp -a "${!f}" "$MPS/$f"; done
cp "$OTR_CONF" "$MPS/conf"
[ -e $OTR_ETC/smb.cred ] && cp -a "$OTR_ETC/smb.cred" "$MPS/cred"
mcred() {
  printf 'username=svc\npassword=%s\n' "$1" >$OTR_ETC/smb.cred
  chmod 600 "$OTR_ETC/smb.cred"
  printf 'MGMT_SHARE=//nas/otr\nMGMT_USER=svc\n' >$OTR_CONF
}
rm -f "$OTR_LIB/pin-fails"
mcred Saved1
MG1=$(ksave "$(kf "MGMT_SHARE=//attacker/x\nMGMT_USER=svc\nSETTINGS_PIN=1234\n")")
MR1=$?
MS1=$(cfg MGMT_SHARE)
rm -f "$OTR_PIN" "$OTR_PIN_SITE" "$OTR_LIB/pin-fails"
: >$OTR_SITE
MG2=$(ksave "$(kf "MGMT_SHARE=//Attacker.example/x\nMGMT_USER=svc\n")")
MR2=$?
MS2=$(cfg MGMT_SHARE)
MG2B=$(ksave "$(kf "MGMT_SHARE=\\\\\\\\attacker\\\\x\nMGMT_USER=svc\n")")
MR2B=$?
ok "kiosk: new MGMT_SHARE server without a typed password refused (PIN or none), saved password stays put" \
  '[ $MR1 != 0 ] && [ $MR2 != 0 ] && [ $MR2B != 0 ] &&
  grep -q "For a different management server" <<< "$MG1" && grep -q "For a different management server" <<< "$MG2" &&
    grep -q "For a different management server" <<< "$MG2B" &&
  [ "$MS1" = //nas/otr ] && [ "$MS2" = //nas/otr ] && grep -qx password=Saved1 $OTR_ETC/smb.cred'
ksave "$(kf "MGMT_SHARE=//NAS/other\nMGMT_USER=svc\n")" >/dev/null
MS3=$(cfg MGMT_SHARE)
ok "kiosk: another folder of the same server keeps the saved password" '[ "$MS3" = //NAS/other ] &&
  grep -qx password=Saved1 $OTR_ETC/smb.cred'
ksave "$(kf "MGMT_SHARE=//newsrv/x\nMGMT_USER=svc\nMGMT_PASSWORD=Typed1\n")" >/dev/null
MS4=$(cfg MGMT_SHARE)
ok "kiosk: another server with its password typed is saved, with that password" '[ "$MS4" = //newsrv/x ] &&
  grep -qx password=Typed1 $OTR_ETC/smb.cred'
printf 'MGMT_SHARE=//moved/x\n' >$T
"$OTR/save-config.sh" "$T" >/dev/null
MS5=$(cfg MGMT_SHARE)
ok "root (settings.folder, the first boot): the folder moves to another server and the saved account follows" \
  '[ "$MS5" = //moved/x ] && grep -qx password=Typed1 $OTR_ETC/smb.cred'
rm -f "$OTR_ETC/smb.cred" "$OTR_LIB/pin-fails"
for f in OTR_SITE OTR_PIN OTR_PIN_SITE; do if [ -e $MPS/$f ]; then cp -a "$MPS/$f" "${!f}"; else rm -f "${!f}"; fi; done
cp "$MPS/conf" "$OTR_CONF"
[ -e $MPS/cred ] && cp -a "$MPS/cred" "$OTR_ETC/smb.cred"
rm -rf "$MPS"
: >$OTR_CONF
ok "kiosk: first-start language and keyboard need no PIN while that question is open; then the PIN again" \
  'ksave $(kf "LANGUAGE=it\nKEYBOARD=ch\n") >/dev/null &&
  [ "$(cfg LANGUAGE)" = it ] && [ "$(cfg KEYBOARD)" = ch ] && exits 1 ksave $(kf "LANGUAGE=de\n") > /tmp/pl.out &&
    grep -q PIN /tmp/pl.out && [ "$(cfg LANGUAGE)" = it ] &&
  exits 1 ksave $(kf "LANGUAGE=it\nTITLE=z\n") > /tmp/pl.out && grep -q PIN /tmp/pl.out && [ "$(cfg TITLE)" != z ]'
: >$OTR_CONF
ok "kiosk: the two questions of the first start without the PIN, each once; after that the PIN again" \
  'ksave $(kf "SETUP=workgroup\n") >/dev/null &&
  ksave $(kf "ANON_STATS=errors\n") >/dev/null && [ "$(cfg SETUP)" = workgroup ] && [ "$(cfg ANON_STATS)" = errors ] &&
  ksave $(kf "SETUP=domain\n") | grep -q "PIN of the settings" && [ "$(cfg SETUP)" = workgroup ]'
cp "$OTR_CONF" /tmp/conf.fq
cp "$OTR_SITE" /tmp/site.fq
ok "kiosk: not without the PIN on a device set up (a broker), nor against the anonymous data the site chose" \
  'printf "BROKER=pc1\n" > $OTR_CONF &&
  ksave $(kf "SETUP=domain\n") | grep -q "PIN of the settings" && silent cfg SETUP &&
    ksave $(kf "ANON_STATS=full\n") | grep -q "PIN of the settings" &&
  : > $OTR_CONF && printf "ANON_STATS=off\n" >> $OTR_SITE && ksave $(kf "ANON_STATS=full\n") |
    grep -q "PIN of the settings" && [ "$(cfg ANON_STATS)" = off ]'
cp /tmp/conf.fq "$OTR_CONF"
cp /tmp/site.fq "$OTR_SITE"
P2=$(python3 -c "import hashlib
print('pbkdf2-sha256:1000:'+'00'*16+':'+hashlib.pbkdf2_hmac('sha256',b'4321',bytes(16),1000).hex())")
ok "wifi.sh for the kiosk: the PIN checked again (a wrong one: result pin), the right one goes on" \
  'printf "net\n9999\n" | asK $OTR/wifi.sh forget | grep -qx "result pin" &&
  printf "net\n1234\n" | asK $OTR/wifi.sh forget | grep -qx "result notpersonal"'
ok "PIN: each new round of five wrong ones waits twice as long (second round two minutes), at most an hour" \
  'n=$(date +%s); echo "5 $((n - 90)) 1" > $OTR_LIB/pin-fails &&
  ksave $(kf "TITLE=r\nSETTINGS_PIN=1234\n") | grep -q "Too many wrong PINs" &&
    echo "5 $((n - 130)) 1" > $OTR_LIB/pin-fails &&
  ksave $(kf "TITLE=r\nSETTINGS_PIN=1234\n") >/dev/null && [ "$(cfg TITLE)" = r ] &&
    echo "5 $((n - 3500)) 40" > $OTR_LIB/pin-fails && otr_pin_check 1234; [ $? = 2 ] &&
  echo "5 $((n - 3601)) 40" > $OTR_LIB/pin-fails && otr_pin_check 1234 && [ ! -e $OTR_LIB/pin-fails ]'
rm -f "$OTR_LIB/pin-fails"
# wrong PINs in parallel (sudo calls of the kiosk at the same time): each is counted, the count is not read by all from
# the same number; a lock held by one that is still counting is waited for, not skipped (2 = locked when it is not given
# in time)
rm -f "$OTR_LIB/pin-fails"
for i in 1 2 3 4; do (otr_pin_check "000$i" >/dev/null) & done
wait
ok "PIN: four wrong ones tried at the same time are four in the count (a lock around the count)" \
  '[ "$(cut -d" " -f1 $OTR_LIB/pin-fails)" = 4 ]'
rm -f "$OTR_LIB/pin-fails"
flock /run/openthinrdp-pin.lock sleep 4 &
sleep 0.5
const "$OTR/otr/settings/pin.py" LOCK_WAIT 1
otr_pin_check 1234
PLR=$?
const_back "$OTR/otr/settings/pin.py"
wait
ok "PIN: while another try holds the lock too long, the answer is locked (2) and the count is untouched" \
  '[ $PLR = 2 ] && [ ! -e $OTR_LIB/pin-fails ]'
rm -f "$OTR_LIB/pin-fails"
# The PIN hash is a secret of root: the kiosk account reads the settings files, so it is in none of them. What is typed
# is checked by settings.pin (sudo), with the lockout; the plain SHA-256 of the oldest settings is no longer taken on
# a save, and one already there is made the salted form by root when the right PIN is typed.
rm -f "$OTR_LIB/pin-fails" "$OTR_PIN" "$OTR_PIN_SITE"
: >$OTR_CONF
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" >$OTR_SITE
pinsh() { printf '%s\n' "$1" | asK "$OTR/run" settings.pin check; }
sp1=$(pinsh 9999)
sp2=$(pinsh 1234)
for i in 1 2 3 4 5; do pinsh 0000 >/dev/null; done
sp3=$(pinsh 1234)
rm -f "$OTR_LIB/pin-fails"
ok "settings.pin check (the kiosk's way): ok right PIN, wrong another, locked after five wrong, right one included" \
  '[ "$sp1" = wrong ] && [ "$sp2" = ok ] && [ "$sp3" = locked ]'
ok "hash moved from the settings to a root file (600), right PIN turns plain SHA-256 salted (600000 rounds, new salt)" \
  'none SETTINGS_PIN_SHA256 $OTR_SITE $OTR_CONF && [ "$(stat -c %a:%U $OTR_PIN_SITE)" = 600:root ] &&
  grep -qE "^pbkdf2-sha256:600000:[0-9a-f]{32}:[0-9a-f]{64}$" $OTR_PIN_SITE && none "^$PINH" $OTR_PIN_SITE &&
    [ "$(printf "1234\n" | $OTR/run settings.pin check)" = ok ] &&
  grep -q "settings: the PIN hash is in the salted form now" $OTR_EVENTS && [ "$(pinsh 1234)" = ok ]'
kiosk_sees_a_pin() { runuser -u kiosk -- python3 -c \
  'import sys; sys.path.insert(0, "/opt/openthinrdp"); from otr import conf; from otr.settings import pin; s = '\
'conf.Layers(); sys.exit(not (pin.is_set(s) and not s.get(pin.KEY)))';
  }
# a line the kiosk account must find, so that finding no hash is not for having read nothing
echo TITLE=seen >$OTR_CONF
ok "the kiosk account reads no hash anywhere (settings files, the files of root), and still knows a PIN is set" \
  'runuser -u kiosk -- true && [ -s $OTR_PIN_SITE ] && { runuser -u kiosk -- cat $OTR_PIN_SITE >/dev/null 2>&1;
  [ $? = 1 ]; } && grep -q . $OTR_PIN_SITE &&
  [ "$(runuser -u kiosk -- grep -rhs -e SETTINGS_PIN_SHA256 -e "^TITLE=seen" /etc/openthinrdp /var/lib/openthinrdp)" \
    = TITLE=seen ] && kiosk_sees_a_pin'
: >$OTR_CONF
# a new save: the salted form only; stored in the file of root, no line in the settings file; dropped when it is the
# site's again
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" >"$T"
"$OTR/save-config.sh" "$T" >/tmp/pin.plain
r1=$?
printf 'SETTINGS_PIN_SHA256=%s\nTITLE=pin1\n' "$P2" >"$T"
"$OTR/save-config.sh" "$T" >/dev/null
r2=$?
ok "save-config.sh: a new plain SHA-256 is refused; the salted form goes to root's file, never the settings file" \
  '[ $r1 = 1 ] && grep -q "PIN" /tmp/pin.plain && [ $r2 = 0 ] && [ "$(cat $OTR_PIN)" = "$P2" ] &&
  [ "$(stat -c %a:%U $OTR_PIN)" = 600:root ] && none SETTINGS_PIN_SHA256 $OTR_CONF && [ "$(cfg TITLE)" = pin1 ] &&
    [ "$(pinsh 4321)" = ok ] && [ "$(pinsh 1234)" = wrong ]'
printf 'SETTINGS_PIN_SHA256=%s\n' "$(cat "$OTR_PIN_SITE")" >"$T"
"$OTR/save-config.sh" "$T" >/dev/null
r3=$?
e3=$([ -e $OTR_PIN ] && echo yes)
ok "save-config.sh: the site's PIN given again drops the device's; given empty, it clears the PIN for this device" \
  '[ $r3 = 0 ] && [ -z "$e3" ] && [ "$(pinsh 1234)" = ok ] && printf "SETTINGS_PIN_SHA256=\n" > "$T" &&
  $OTR/save-config.sh "$T" >/dev/null && [ -e $OTR_PIN ] && [ ! -s $OTR_PIN ] && [ "$(pinsh anything)" = ok ] &&
    exits 1 otr_pin_isset && silent ksave $(kf "TITLE=q\nSETTINGS_PIN=x\n")'
# a hash in the file of the device from before this version (and an empty line, which cleared the PIN of the site) is
# moved too
printf 'SETTINGS_PIN_SHA256=%s\nTITLE=legacy\n' "$PINH" >$OTR_CONF
rm -f "$OTR_PIN"
otr_pin_migrate
m1=$(cat "$OTR_PIN" 2>/dev/null)
printf 'TITLE=legacy\nSETTINGS_PIN_SHA256=\n' >$OTR_CONF
otr_pin_migrate
ok "PIN: a hash in the device file moves to root's file, line out; an empty one clears the site PIN for this device" \
  '[ "$m1" = "$PINH" ] && grep -qx "TITLE=legacy" $OTR_CONF && none SETTINGS_PIN_SHA256 $OTR_CONF &&
  [ "$(stat -c %a:%U $OTR_PIN)" = 600:root ] && [ ! -s $OTR_PIN ] && exits 1 otr_pin_isset && [ -s $OTR_PIN_SITE ]'
rm -f "$OTR_PIN" "$OTR_PIN_SITE" "$OTR_LIB/pin-fails"
: >$OTR_SITE
: >$OTR_CONF
rm -f /tmp/pin.plain "$OTR_PIN"
ok "a check for the kiosk: valid or not, nothing else (no value, no secret's hash); for root the hashes as before" \
  'silent ksave $(kf "TITLE=p\n") --print &&
  ksave $(kf "TITLE=p\n") --print && printf "TITLE=p\n" > "$T" && $OTR/save-config.sh "$T" --print |
    grep -q "^MGMT_PASSWORD=" &&
  printf "SHUTDOWN_SECS=abc\n" > $OTR_CONF && $OTR/save-config.sh "$T" --print --heal | grep -qx "SHUTDOWN_SECS=10" &&
    silent ksave $(kf "TITLE=p\n") --print --heal'
rm -f "$OTR_LIB/pin-fails" "$OTR_PIN" "$OTR_PIN_SITE"
: >$OTR_SITE
: >$OTR_CONF
# a device with central settings: the kiosk changes nothing the folder sets, and none of the keys that decide who runs
# it
printf 'BROKER=central.example.test\n' >$OTR_LIB/central-common.conf
printf 'BROKER=central.example.test\n' >$OTR_CONF
ok "kiosk with central settings: a key of the folder not changed, said" 'ksave $(kf "BROKER=other.example.test\n") |
  grep -q "Set by the management folder, not changed on the device: BROKER" &&
  [ "$(cfg BROKER)" = central.example.test ] && grep -q "settings from the kiosk refused" $OTR_EVENTS'
ok "kiosk with central settings: folder, updates, SSH, PIN, name refused even when the folder does not set them" \
  'o=$(ksave $(kf "MGMT_SHARE=//evil.example.test/share\nUPDATE_FROM=off\nSSH=on\nSETTINGS_PIN_SHA256=$(printf 1 | '\
'sha256sum | cut -c1-64)\nHOSTNAME=another1\n"));
  echo "$o" | grep -q "MGMT_SHARE" &&
  echo "$o" | grep -q "UPDATE_FROM" && echo "$o" | grep -q "SSH" && echo "$o" | grep -q "SETTINGS_PIN_SHA256" &&
    echo "$o" | grep -q "HOSTNAME" && silent cfg MGMT_SHARE && [ "$(cfg SSH)" != on ]'
ok "kiosk with central settings: rest saved, folder keys sent back unchanged too (the dialog sends every field)" \
  'ksave $(kf "BROKER=central.example.test\nTITLE=desk\nHOSTNAME=$(hostname)\n") >/dev/null &&
  [ "$(cfg TITLE)" = desk ]'
ok "root with central settings: unchanged (settings.folder writes the folder's values)" \
  'printf "BROKER=other.example.test\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null &&
  [ "$(cfg BROKER)" = other.example.test ]'
# with a settings PIN: who has it changes on the device what the folder sets, and it stays until the manager wrote it
# into the file of this device; KSEC and the passwords stay refused
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" >$OTR_SITE
rm -f "$OTR_LIB/pin-fails" "$OTR_LIB/local-pending.conf"
printf 'BROKER=central.example.test\nTITLE=Site\n' >$OTR_LIB/central-common.conf
"$OTR/run" settings.folder
o=$(ksave "$(kf "BROKER=pin.example.test\nSETTINGS_PIN=1234\n")")
ok "kiosk with PIN and central settings: a changed folder key is kept for the manager, said; its key in the status" \
  '[ "$(cfg BROKER)" = pin.example.test ] &&
  grep -qx "BROKER=pin.example.test" $OTR_LIB/local-pending.conf &&
    [ "$(stat -c %a $OTR_LIB/local-pending.conf)" = 600 ] &&
  grep -qF "NOTE: $($OTR/run texts PENDING_FOR_MANAGER BROKER)" <<< "$o" &&
  grep -q "settings changed with the PIN over the management folder, kept for the file of this device in the folder: '\
'BROKER" $OTR_EVENTS &&
    reportrun && grep -qx "LOCAL_PENDING=BROKER" /run/openthinrdp-status.txt'
# the same with a saved value no longer valid (--heal: save-config.sh runs again with the default in its place)
printf 'SHUTDOWN_SECS=abc\n' >>$OTR_CONF
o=$(ksave "$(kf "TITLE=Mine\nSETTINGS_PIN=1234\n")" --heal)
ok "kiosk with PIN and central settings, value healed: the changed folder key is still kept for the manager" \
  '[ "$(cfg TITLE)" = Mine ] &&
  grep -qx "TITLE=Mine" $OTR_LIB/local-pending.conf && grep -qx "BROKER=pin.example.test" $OTR_LIB/local-pending.conf &&
    none "^SHUTDOWN_SECS=" $OTR_CONF'
sed -i '/^TITLE=/d' "$OTR_LIB/local-pending.conf"
"$OTR/run" settings.folder
ok "settings.folder: a value changed with the PIN is not put back while the file of the device does not have it yet" \
  '[ "$(cfg BROKER)" = pin.example.test ] && grep -qx "BROKER=pin.example.test" $OTR_LIB/local-pending.conf'
printf 'BROKER=pin.example.test\n' >$OTR_LIB/central-host.conf
"$OTR/run" settings.folder
ok "settings.folder: once the file of the device has it, it is no longer pending (the folder decides again)" \
  '[ "$(cfg BROKER)" = pin.example.test ] && [ ! -e $OTR_LIB/local-pending.conf ] &&
  grep -q "settings changed with the PIN: BROKER is now in the file of this device" $OTR_EVENTS'
o=$(ksave "$(kf "MGMT_SHARE=//evil.example.test/share\nSETTINGS_PIN=1234\n")")
ok "kiosk with a PIN and central settings: the keys that decide who runs the device still refused, nothing pending" \
  'grep -q "Set by the management folder, not changed on the device: MGMT_SHARE" <<< "$o" &&
  [ ! -e $OTR_LIB/local-pending.conf ]'
# the Screens button of the sign-in screen: the main screen and the order without the PIN while SCREENS_BUTTON is
# on, nothing else with them; not when the folder sets them (refused, never kept for the manager without the PIN)
rm -f "$OTR_LIB/central-common.conf" "$OTR_LIB/central-host.conf" "$OTR_LIB/central-managed" "$OTR_LIB/pin-fails" \
  "$OTR_LIB/local-pending.conf"
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" >$OTR_SITE
: >$OTR_CONF
ksave "$(kf "DISPLAY_ORDER=2,1\nDISPLAY_PRIMARY=2\n")" >/dev/null
r1=$?
ksave "$(kf "DISPLAY_ORDER=1,2\nTITLE=x\n")" >/dev/null
r2=$?
ok "Screens button: main screen and order saved without the PIN, anything else with them still needs it" '[ $r1 = 0 ] &&
  [ "$(cfg DISPLAY_ORDER)" = 2,1 ] && [ "$(cfg DISPLAY_PRIMARY)" = 2 ] && [ $r2 != 0 ] && [ "$(cfg TITLE)" != x ]'
printf 'SCREENS_BUTTON=off\n' >>$OTR_SITE
ksave "$(kf "DISPLAY_PRIMARY=1\n")" >/dev/null
r3=$?
printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" >$OTR_SITE
printf 'DISPLAY_ORDER=1,2\n' >$OTR_LIB/central-common.conf
"$OTR/run" settings.folder
o=$(ksave "$(kf "DISPLAY_ORDER=2,1\n")")
r4=$?
ok "Screens button: off = the PIN again; set by the folder = refused without the PIN, nothing kept for the manager" \
  '[ $r3 != 0 ] && [ "$(cfg DISPLAY_PRIMARY)" = 2 ] && [ $r4 != 0 ] &&
  [ "$(cfg DISPLAY_ORDER)" = 1,2 ] && [ ! -e $OTR_LIB/local-pending.conf ]'
rm -f "$OTR_LIB/central-common.conf" "$OTR_LIB/central-host.conf" "$OTR_LIB/central-managed" \
  "$OTR_LIB/pin-fails" "$OTR_PIN" "$OTR_PIN_SITE"
: >$OTR_SITE
: >$OTR_CONF
# a PIN set by the folder: applied once, kept apart from the settings (root's only), the same at every later run (never
# taken for a change and applied again and again)
P="pbkdf2-sha256:600000:$(printf 'a%.0s' {1..32}):$(printf 'b%.0s' {1..64})"
printf 'TITLE=Pin\nSETTINGS_PIN_SHA256=%s\n' "$P" >$OTR_LIB/central-common.conf
"$OTR/run" settings.folder >/dev/null 2>&1
n1=$(grep -c "central configuration applied" "$OTR_EVENTS")
"$OTR/run" settings.folder >/dev/null 2>&1
n2=$(grep -c "central configuration applied" "$OTR_EVENTS")
ok "settings.folder: a folder PIN is applied once, kept apart from settings, root only, same at the next run" \
  '[ "$(cat $OTR_PIN)" = "$P" ] && [ "$(stat -c %a $OTR_PIN)" = 600 ] &&
  [ "$(cfg TITLE)" = Pin ] && none SETTINGS_PIN_SHA256 $OTR_CONF && [ "$n1" -ge 1 ] && [ "$n1" = "$n2" ]'
rm -f "$OTR_LIB/central-common.conf" "$OTR_PIN"
: >$OTR_CONF
ok "diag-bundle.sh for the kiosk: only its reasons, the button at most once a minute" 'rm -rf $OTR_LIB/diag;
  asK $OTR/diag-bundle.sh requested >/dev/null; asK $OTR/diag-bundle.sh device >/dev/null;
  [ $(ls $OTR_LIB/diag/*-device.tar.gz 2>/dev/null | wc -l) = 1 ] &&
  ! ls $OTR_LIB/diag/*-requested.tar.gz >/dev/null 2>&1'
rm -rf "$OTR_LIB/diag"
PB=$(mktemp -d)
# every process the check starts, with its arguments, as Python's own audit sees it ("run" names its interpreter with
# the whole path: a python3 put first in PATH is never used); the module as "run" starts it
cat >$PB/check.py <<'PY'
import runpy, sys
log, package = open(sys.argv[1], "a", buffering=1), sys.argv[2]
started = ("subprocess.Popen", "os.exec", "os.posix_spawn", "os.system")
sys.addaudithook(lambda event, args: event in started and log.write(f"{event} {args}\n"))
sys.path.insert(0, package)
sys.argv = ["otr.settings.pin", "check"]
log.write(f"{sys.argv}\n")
runpy.run_module("otr.settings.pin", run_name="__main__", alter_sys=True)
PY
printf '%s' "$PINH" >$OTR_PIN_SITE
rm -f "$OTR_PIN" "$OTR_LIB/pin-fails"
ok "PIN: the stored hash is never on a command line, which every account can read while the PIN is checked" \
  '[ "$(printf "1234\n" | python3 -I $PB/check.py $PB/argv $OTR)" = ok ] && none "$PINH" $PB/argv'
rm -rf "$PB"
rm -f "$OTR_PIN_SITE"
# --- settings.schema, the one description of the settings (save-config.sh and the manager read it)
SCH=$OTR/settings.schema
ok "schema: one line per key of defaults.conf, plus HOSTNAME, Wi-Fi keys and proxy password (never stored), nothing else" \
  '[ "$(awk "/^[A-Z]/{print \$1}" $SCH | sort)" = "$( { cfg_keys; printf '\
'"WIFI_PSK\nWIFI_PSK_2\nWIFI_PSK_3\nWIFI_PSK_4\nPROXY_PASSWORD\n"; } | sort)" ]'
ok "schema: every message named is a text of the device, every pattern kind has its pattern" \
  '( for m in $(awk "/^[A-Z]/ && \$3 ~ /^BAD_/ {print \$3}" $SCH |
  sort -u) $(sed -n "s/^\[\([A-Za-z_]*\)\]$/\1/p" $SCH | grep -vx -- -); do grep -q "^$m = " $OTR/lang/en.txt ||
  { echo "no $m"; exit 1; }; done;
    for p in $(awk "/^[A-Z]/ && \$3 ~ /^BAD_/ && \$2 !~ /^(int|text)\$/ {sub(/\\?\$/, \"\", \$2); print \$2}" $SCH |
    sort -u); do grep -q "^@$p " $SCH ||
  { echo "no @$p"; exit 1; }; done )'
ok "schema: on/off and the anonymous data as save-config writes them" \
  '( for v in on yes true 1 si sì attivo acceso ON off no x ""; do printf "SSH=%s\n" "$v" > "$T";
  [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^SSH=//p")" = "$(case "$(echo "$v" | tr A-Z a-z)" in '\
'on|yes|true|1|si|sì|attivo|acceso) echo on ;; *) echo off ;; esac)" ] ||
  exit 1; done; for v in off no 0 false disattivato spento uit errors errori error errors-only fouten full;
    do printf "ANON_STATS=%s\n" "$v" > "$T";
    [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^ANON_STATS=//p")" = "$(case "$v" in '\
'off|no|0|false|disattivato|spento|uit) echo off ;; errors|errori|error|errors-only|fouten) echo errors ;; full) '\
'echo full ;; esac)" ] ||
  exit 1; done )'
ok "schema: &fixed lists only setting keys, every management folder and device control key among them" \
  '( F=$(sed -n "s/^&fixed //p" $SCH | tr " " "\n"); for k in $F; do { grep -q "^$k " $SCH ||
  cfg_keys | grep -qx $k || [[ $k == *_PASSWORD ]]; } ||
  { echo "not a key: $k"; exit 1; }; done;
    for k in MGMT_SHARE MGMT_PASSWORD CONFIG_SIGNED UPDATE_KEY SETTINGS_PIN_SHA256 SSH DEVICE_GROUP HOSTNAME;
    do echo "$F" | grep -qx $k ||
  { echo "missing: $k"; exit 1; }; done )'
ok "schema: without the file nothing is saved" '( mv $SCH $SCH.away; printf "TITLE=no-schema\n" > "$T";
  o=$($OTR/save-config.sh "$T"); r=$?; mv $SCH.away $SCH; [ $r != 0 ] &&
  echo "$o" | grep -q "settings.schema missing" && [ "$(cfg TITLE)" != no-schema ] )'
# docs/configuration.md: every key in a table, with the default of defaults.conf when the row is about one key
docrow() { awk -F'|' -v k="\`$1\`" '/^\| `/ && index($2, k) { print; exit }' /src/docs/configuration.md; }
ok "docs: every setting has its row in docs/configuration.md, with the default of defaults.conf" \
  '( for k in $(awk "/^[A-Z]/{print \$1}" $SCH); do r=$(docrow $k); [ -n "$r" ] ||
  { echo "no row: $k"; exit 1; }; c1=$(echo "$r" | cut -d"|" -f2); c2=$(echo "$r" | cut -d"|" -f3 |
    sed "s/^ *//; s/ *$//; s/^\`//; s/\`$//"); [ "$(echo "$c1" | grep -o "\`" | wc -l)" = 2 ] &&
  grep -q "^$k=" $OTR_DEFAULTS || continue; d=$(sed -n "s/^$k=//p" $OTR_DEFAULTS); [ "$c2" = "$d" ] ||
    { echo "$k: docs \"$c2\", defaults \"$d\""; exit 1; }; done )'
# --- a release is complete: the version has its dated entry in the changelog, the newest entry is never behind it, and
# the one file per language (translations/, what translators get) holds the texts of the devices as they are now
VER=$(tr -d '[:space:]' </src/VERSION)
TOPV=$(sed -n 's/^## \([0-9][0-9.]*\).*/\1/p' /src/CHANGELOG.md | head -1)
ok "release: VERSION ($VER) has its dated entry in CHANGELOG.md, and the newest entry ($TOPV) is not older" \
  'grep -qE "^## ${VER//./\\.} \([0-9]{4}-[0-9]{2}-[0-9]{2}\)" /src/CHANGELOG.md &&
  [ "$(printf "%s\n%s\n" "$VER" "$TOPV" | sort -V | tail -1)" = "$TOPV" ]'
ok "release: every entry of CHANGELOG.md below the newest one is dated (a release that went out has its day)" \
  'lacks "$(grep "^## " /src/CHANGELOG.md | tail -n +2)" -vE "^## [0-9][0-9.]* \([0-9]{4}-[0-9]{2}-[0-9]{2}(, '\
'pre-release)?\)$"'
# ShellCheck at the level of errors on every script of the devices, the images and the update package (its warnings
# are read by hand: the commas of FreeRDP options, "fi" the Finnish keyboard, globals of the kiosk across its files)
apt-get install -y -qq --no-install-recommends shellcheck >/dev/null 2>&1
SCF=$(cd /src && {
  find rootfs image management/publish -type f -name "*.sh"
  grep -rlE "^#!/bin/(ba)?sh" rootfs/opt/openthinrdp rootfs/usr image --exclude="*.py" 2>/dev/null
} | sort -u)
ok "shellcheck: no error in the scripts of the devices, the images and the update package" '[ -n "$SCF" ] && (cd /src &&
  shellcheck -s bash -S error $SCF) > /tmp/sc.out 2>&1 || { cat /tmp/sc.out | head -20; false; }'
# the one file of each language: every key once; a language has only keys of English; two keys never say the same
# sentence in every language (one text, said where it is needed).
trk() { grep -oE '^[A-Za-z][A-Za-z0-9_]* =' "/src/translations/$1.txt" | cut -d' ' -f1; }
ok "translations: each key once per file (any case, as Windows reads), English keys only, no English one missing" \
  '( for f in /src/translations/*.txt; do
    l=$(basename $f .txt); [ -n "$(trk $l)" ] && silent uniq -di <(trk $l | sort -f) ||
  { echo "twice in $l: $(trk $l | sort -f | uniq -di | head -3)"; exit 1; };
    silent comm -13 <(trk en | sort) <(trk $l | sort) ||
  { echo "not in English, $l: $(comm -13 <(trk en | sort) <(trk $l | sort) | head -3)"; exit 1; };
    silent comm -23 <(trk en | sort) <(trk $l | sort) ||
  { echo "missing from $l: $(comm -23 <(trk en | sort) <(trk $l | sort) | head -3)"; exit 1; }; done )'
trdup() { (cd /src/translations && LC_ALL=C awk '
  FNR == 1 { f = FILENAME; k = "" }
  /^[A-Za-z][A-Za-z0-9_]* = / { k = $1; T[k] = T[k] "\001" f "=" substr($0, length(k) + 4); next }
  /^[ \t]*\|/ { if (k != "") T[k] = T[k] "\n" $0; next }
  { k = "" }
  END { for (k in T) { if (T[k] in S) print S[T[k]], k; S[T[k]] = k } '\
'}' en.txt $(ls *.txt | grep -vx en.txt));
    }
ok "translations: no two keys with the same sentence in every language" 'd=$(trdup); [ -z "$d" ] || { echo "$d" |
  head -5; false; }'
ok "release: every file of translations/ names in its heading the version of its texts (newest changelog entry)" \
  '( for f in /src/translations/*.txt; do sed "/^[^#]/q" "$f" | tr "\n" " " | grep -qF "Texts of OpenThinRDP $TOPV. " ||
  exit 1; done )'
# check-release.sh (after a release): the sha256 of a file read from the JSON of GitHub as it comes (the uploader of
# each file has fields of its own, a file may have no digest), and its ML-DSA check the one of the devices
CRS=/src/management/publish/check-release.sh
eval "$(fn "$CRS" digest)"
printf '%s\n' '{"name": "v9", "assets": [ {"url": "u", "name": "a.tar.gz", "uploader": {"login": "x", "id": 1}, '\
'"size": 5,' \
  ' "digest": "sha256:'"$(printf 'a%.0s' $(seq \
    64))"'"}, {"name": "b.iso", "uploader": {"login": "x"}, "digest": null},' \
  ' {"name": "e.txt", "uploader": {"login": "x"}}, {"name": "c.zip", "digest": "sha256:'"$(printf 'c%.0s' \
    $(seq 64))"'"} ]}' >/tmp/crs.json
ok "release: check-release.sh is valid bash and reads each release file's sha256, none when GitHub gives none" \
  'bash -n $CRS && [ "$(digest /tmp/crs.json a.tar.gz)" = "$(printf "a%.0s" $(seq 64))" ] &&
    silent digest /tmp/crs.json b.iso && [ "$(digest /tmp/crs.json c.zip)" = "$(printf "c%.0s" $(seq 64))" ] &&
    silent digest /tmp/crs.json d.zip && silent digest /tmp/crs.json e.txt'
ok "release: check-release.sh checks ML-DSA with the project key: good passes, other key and changed file fail" \
  '( C=$(mktemp -d); trap "rm -rf $C" EXIT; mkdir $C/keys;
  . /src/management/publish/mldsa.sh; eval "$(fn $CRS pq_ok)"; KEYS=$C/keys
  for n in project stranger; do openssl genpkey -algorithm ML-DSA-65 -out $C/$n.key 2>/dev/null &&
    openssl pkey -in $C/$n.key -pubout -out $C/$n.pem 2>/dev/null || exit 1; done
  cp $C/project.pem $KEYS/openthinrdp-release-mldsa.pem; echo "version=9.9.9" > $C/L; cp $C/L $C/L2
  bash /src/management/publish/sign-mldsa.sh $C/project.key $C/L >/dev/null 2>&1 &&
    bash /src/management/publish/sign-mldsa.sh $C/stranger.key $C/L2 >/dev/null 2>&1 || exit 1
  pq_ok $C/L $C/L.mldsa && exits 1 pq_ok $C/L2 $C/L2.mldsa && echo more >> $C/L && exits 1 pq_ok $C/L $C/L.mldsa )'
ok "release: check-release.sh -i fails when the ISO's .sha256 cannot be downloaded, and only then" '( C=$(mktemp -d);
  trap "rm -rf $C" EXIT
  printf "%s\n" "#!/bin/bash" "o= u=" "while [ \$# -gt 0 ]; do case \$1 in -o) o=\$2; shift ;; http*) u=\$1 ;; esac; '\
'shift; done" \
    "[[ \$u == *.iso.sha256 && -n \${CR_ISO_GONE:-} ]] && exit 22" "[ -z \"\$o\" ] || : >\"\$o\"" >$C/curl;
      chmod +x $C/curl
  gone="FAIL  OpenThinRdp/openthinrdp: openthinrdp-9.9.9.iso.sha256 not downloaded"
  with=$(PATH=$C:$PATH bash $CRS -v 9.9.9 -i 2>&1); without=$(CR_ISO_GONE=1 PATH=$C:$PATH bash $CRS -v 9.9.9 -i 2>&1);
    r=$?
  [ $r = 1 ] && grep -qxF "$gone" <<<"$without" && none -xF "$gone" <<<"$with" &&
    grep -q "iso.sha256 is the hash" <<<"$with" )'
ok "release: check-release.sh does not take 9.9.90 for 9.9.9" '( C=$(mktemp -d); trap "rm -rf $C" EXIT
  printf "%s\n" "#!/bin/bash" "o=" "while [ \$# -gt 0 ]; do [ \$1 != -o ] || o=\$2; shift; done" \
    "[ -z \"\$o\" ] || echo \"<a>9.9.90</a> <b>19.9.9</b>\" >\"\$o\"" >$C/curl; chmod +x $C/curl
  o=$(PATH=$C:$PATH bash $CRS -v 9.9.9 2>&1)
  grep -qxF "FAIL  site: the home page offers 9.9.9" <<<"$o" &&
    grep -qxF "FAIL  site: the changelog has 9.9.9" <<<"$o" )'

ok "release: check-release.sh fails a draft, a pre-release, and a file whose hash is missing on both sides" \
  '( D=$(mktemp -d); trap "rm -rf $D" EXIT; T=$D
  for f in jv digest version_in same_hash release ok bad check; do eval "$(fn $CRS $f)"; done
  api() { cat $D/api.json; }
  get() { printf "file=a.tar.gz\nversion=9.9.9\n" >"$2"; }
  pgp_ok() { :; }
  pq_ok() { :; }
  FAILS=0
  for d in "true false" "false true" "false false"; do
    set -- $d
    printf "{\"draft\": $1, \"prerelease\": $2, \"tag_name\": \"v9.9.9\", \"assets\": []}" >$D/api.json
    release o/r 9.9.9 >$D/out
    grep "published (not a draft" $D/out
  done >$D/said
  [ "$(cut -c1-4 $D/said | tr -d " \n")" = FAILFAILok ] && grep -q "^FAIL  o/r: a.tar.gz is the file" $D/out )'
ok "release: check-release.sh -b takes a beta only as a pre-release that is not the latest release" \
  '( D=$(mktemp -d); trap "rm -rf $D" EXIT; T=$D; pre=1
  for f in jv digest version_in same_hash another_latest release ok bad check; do eval "$(fn $CRS $f)"; done
  api() { case $1 in */latest) echo "{\"tag_name\": \"$latest\"}" ;; *) cat $D/api.json ;; esac; }
  get() { printf "version=9.9.9\n" >"$2"; }
  pgp_ok() { :; }
  pq_ok() { :; }
  FAILS=0
  for d in "false true v9.9.8" "false true v9.9.9" "false false v9.9.8" "true true v9.9.8"; do
    set -- $d; latest=$3
    printf "{\"draft\": $1, \"prerelease\": $2, \"assets\": []}" >$D/api.json
    release o/r 9.9.9 >$D/out
    grep -E "published as a beta|is not the latest" $D/out | cut -c1-4 | tr -d " \n"; echo
  done >$D/said
  [ "$(tr "\n" " " <$D/said)" = "okok okFAIL FAILok FAILok " ] )'
ok "release: check-release.sh -b: the site has the beta in its changelog and does not give it as the current one" \
  '( D=$(mktemp -d); trap "rm -rf $D" EXIT; T=$D; V=9.9.9; BETA=1; SITE=https://s
  for f in jv version_in not_current not_before site_devices ok bad check; do eval "$(fn $CRS $f)"; done
  printf "{\"published_at\": \"2026-01-02T00:00:00Z\"}" >$D/rel-OpenThinRdp-openthinrdp.json
  echo "<h2>9.9.9</h2>" >$D/site-changelog.html
  echo "<loc>$SITE/changelog.html</loc><lastmod>2026-01-03</lastmod>" >$D/site-sitemap.xml
  FAILS=0
  echo "Current release: OpenThinRDP 9.9.8 of 2026-01-01" >$D/site-llms.txt
  site_devices >$D/out; [ $FAILS = 0 ] || { cat $D/out; exit 1; }
  echo "Current release: OpenThinRDP 9.9.9 of 2026-01-02" >$D/site-llms.txt
  site_devices >$D/out; [ $FAILS = 1 ] && grep -q "^FAIL  site: llms.txt does not give the beta" $D/out )'
ok "release: check-release.sh -b without the version of the devices is refused" \
  'O=$(bash $CRS -m 1.0.0 -b 2>&1); [ $? = 2 ] && grep -q "^-b needs -v" <<<"$O"'

# the package policy names FreeRDP's packages as they are called (Debian: freerdp-x11, freerdp3-x11, libfreerdp3-3,
# libfreerdp-client3-3, libwinpr3-3)
ok "security updates: blacklist covers freerdp, libfreerdp, libwinpr, winpr, matched from the start of the name" \
  '( L=$(APT_CONFIG=/src/rootfs/etc/apt/apt.conf.d/52openthinrdp-security apt-config dump |
  sed -n "s/^Unattended-Upgrade::Package-Blacklist:: \"\(.*\)\";/\1/p")
  [ -n "$L" ] && for p in freerdp3-x11 libfreerdp3-3 libfreerdp-client3-3 libwinpr3-3 winpr3-utils; do
    grep -qE "$(paste -sd"|" <<<"$L" | sed "s/|/|^/g; s/^/^/; s/\^\^/^/g")" <<<"$p" || { echo "$p upgraded"; exit 1; }
  done )'
ok "sudoers: the kiosk has no command of root at all, as sudo itself says" \
  'LC_ALL=C sudo -n -l -U kiosk 2>&1 | grep -q "User kiosk is not allowed to run sudo"'
rm -rf "$KFD"
unset -f asK ksave kf
ok "session unit: systemd makes the folder the kiosk writes in, of its account, and keeps it after it ends" \
  'U=/src/rootfs/etc/systemd/system/openthinrdp-session.service && grep -qx "User=kiosk" $U &&
  grep -qx "RuntimeDirectory=openthinrdp/kiosk" $U && grep -qx "RuntimeDirectoryPreserve=yes" $U'
