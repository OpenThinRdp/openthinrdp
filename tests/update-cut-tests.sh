# --- updates cut off at any point, going back, the bands, the hours, publishing. Sourced by run-tests.sh: the code is
# run, with stand-ins on PATH for what the container has not (systemd) or what has to fail at a chosen moment.
cp "$OTR/VERSION" /tmp/uc.ver 2>/dev/null
cp "$OTR_CONF" /tmp/uc.conf
cp -a "$OTR/keys" /tmp/uc.keys
mv "$OTR_LIB/central-common.conf" /tmp/uc.central 2>/dev/null
UC=$OTR_LIB/update
mkdir -p "${UC:?}"
uc_clean() { rm -rf /var/lib/openthinrdp/update/*; }
uc_clean
CP=/tmp/cutpkg
CB=/tmp/cutbin
mkdir -p "$CB"
# the stand-ins: the power goes (kill -9 of the script that called) when the command matches what the case asks
cat >$CB/mv <<'S'
#!/bin/bash
[[ -n ${CUT_MV-} && ${@: -1} == $CUT_MV ]] && { kill -9 $PPID; exit 1; }
[[ -n ${FAIL_MV-} && ${@: -1} == $FAIL_MV ]] && exit 1
[ -n "${ORDER-}" ] && echo "${@: -1}" >>$ORDER
exec /bin/mv "$@"
S
printf '#!/bin/bash\n[ -n "${ORDER-}" ] && echo sync >>$ORDER\nexec /bin/sync "$@"\n' >$CB/sync
# one that stops half way through the listing of the files, as on a disk that cannot be read
cat >$CB/find <<'S'
#!/bin/bash
[[ -n ${FAIL_FIND-} && "$*" == *"! -type d"* ]] && { /usr/bin/find "$@" | head -z -n 1; exit 1; }
[[ -n ${FAIL_DIRS-} && "$*" == *"-type d -print0"* ]] && { /usr/bin/find "$@" | head -z -n 1; exit 1; }
exec /usr/bin/find "$@"
S
cat >$CB/systemctl <<'S'
#!/bin/bash
echo "$*" >> /tmp/uc.systemctl
[[ -n ${CUT_SC-} && "$*" == *"$CUT_SC"* ]] && { kill -9 $PPID; exit 1; }
exit 0
S
cat >$CB/apt-get <<'S'
#!/bin/bash
[ -n "${CUT_APT-}" ] && { kill -9 $(cut -d" " -f4 /proc/$PPID/stat) $PPID; exit 1; } # install.sh and its program
case " $* " in
  *" -s "*) [ -f /tmp/uc.nomirror ] && [[ "$*" == *tpm2-openssl* ]] && exit 100; exit 0 ;;
  *" install "*) [ -f /tmp/uc.apt-fail ] && exit 100; echo "$*" >> /tmp/uc.apt ;; esac
exit 0
S
printf '#!/bin/bash\nexit 0\n' >$CB/udevadm
# the FreeRDP of ours this version asks for, which the container has not
cat >$CB/dpkg-query <<'S'
#!/bin/bash
[[ "$*" == *libfreerdp-client3-3 ]] && { printf '%s' '3.35.0~udp.209901010000'; exit 0; }
exec /usr/bin/dpkg-query "$@"
S
chmod 755 "$CB"/*
# a package of the release 0.5.0 with the real install.sh, the real libraries and six probe files
cut_pkg() {
  rm -rf /tmp/cutpkg /opt/cutprobe
  mkdir -p "$CP/rootfs/opt/openthinrdp/lib" "$CP/rootfs/etc/sudoers.d" "$CP/rootfs/etc/systemd/system" \
    "$CP/rootfs/opt/cutprobe" /opt/cutprobe
  cp /src/management/publish/install.sh "$CP/"
  cp "$OTR"/lib/*.sh "$CP/rootfs/opt/openthinrdp/lib/"
  cp -a "$OTR/run" "$OTR/run.real" "$OTR/otr" "$CP/rootfs/opt/openthinrdp/"
  cp "$OTR/update-resume.sh" "$CP/rootfs/opt/openthinrdp/"
  cp /src/rootfs/etc/sudoers.d/openthinrdp "$CP/rootfs/etc/sudoers.d/"
  cp /src/rootfs/etc/systemd/system/openthinrdp-update-resume.service "$CP/rootfs/etc/systemd/system/"
  local i
  for i in 1 2 3 4 5 6; do
    printf 'new %s\nwhole\n' "$i" >$CP/rootfs/opt/cutprobe/f$i
    printf 'old %s\nwhole\n' "$i" >/opt/cutprobe/f$i
  done
  echo 0.5.0 >$CP/VERSION
  echo otr-not-a-package >$CP/packages.amd64
  echo 0.4.7 >$OTR/VERSION
  rm -f "$UC"/unfinished* "$OTR_LIB/.apt-updated" "$OTR_LIB/packages-missing" /tmp/uc.apt-fail \
    /etc/systemd/system/multi-user.target.wants/openthinrdp-update-resume.service
  : >/tmp/uc.systemctl
}
cut_run() { (cd "$CP" && env PATH="$CB":"$PATH" "$@" bash ./install.sh) >/tmp/uc.out 2>&1; }
whole() {
  local i f
  for i in 1 2 3 4 5 6; do
    f=$(cat "/opt/cutprobe/f$i")
    [ "$f" = "$(printf 'old %s\nwhole' $i)" ] || [ "$f" = "$(printf 'new %s\nwhole' $i)" ] || return 1
  done
}
allnew() {
  local i
  for i in 1 2 3 4 5 6; do cmp -s "/opt/cutprobe/f$i" "$CP/rootfs/opt/cutprobe/f$i" || return 1; done
}
resume() { env PATH="$CB":"$PATH" bash "$UC/resume.sh" >/tmp/uc.resume 2>&1; }
for c in "CUT_APT=1:while apt runs" "CUT_MV=/opt/cutprobe/f3:in the middle of the files" \
  "CUT_MV=*/openthinrdp/VERSION:before the version" "CUT_SC=daemon-reload:before the migrations" \
  "CUT_SC=reload-or-restart:while the services are set";
  do
  cut_pkg
  rm -f /etc/systemd/system/openthinrdp-update-resume.service
  cut_run "${c%%:*}"
  r=$?
  ok "update cut ${c#*:}: every file whole, old or new, and the next start is armed to finish it" '[ $r != 0 ] &&
    whole && [ "$(cat $UC/unfinished)" = $CP ] && [ -f $UC/resume.sh ] &&
    [ -L /etc/systemd/system/multi-user.target.wants/openthinrdp-update-resume.service ] &&
    cmp -s /etc/systemd/system/openthinrdp-update-resume.service $CP/rootfs/etc/systemd/system/*resume.service ||
    { cat /tmp/uc.out; false; }'
  : >/tmp/uc.systemctl # what the next start asks, not what the cut run did
  resume
  r=$?
  ok "update cut ${c#*:}: the next start installs it, records it and restarts" '[ $r = 0 ] && allnew &&
    [ "$(cat $OTR/VERSION)" = 0.5.0 ] && [ "$(cat $OTR_LIB/update-version)" = 0.5.0 ] && [ ! -e $UC/unfinished ] &&
    grep -q "reboot" /tmp/uc.systemctl && none reload-or-restart /tmp/uc.systemctl ||
    { cat /tmp/uc.resume $OTR_LOG/update-resume.log; false; }'
done
# the end of an installation finished at the start is that of any installation
cut_pkg
cut_run CUT_APT=1
: >/run/openthinrdp-newer
: >/tmp/uc.apt-fail
resume
rm -f /tmp/uc.apt-fail
ok "update finished at the start: the same end as any install (what is missing is said, the band of newer goes)" \
  'grep -q "^up to date: 0.5.0 .*DEGRADED: missing packages otr-not-a-package" $UC/status && [ ! -e /run/openthinrdp-newer ] ||
    { cat /tmp/uc.resume $UC/status; false; }'
rm -f "$OTR_LIB/packages-missing"
# its line in the events waits for who is cutting the log, as every line does
cut_pkg
cut_run CUT_APT=1
echo 5 >$UC/unfinished.tries
flock "$OTR_EVENTS" sleep 3 &
sleep 0.5
a=$(date +%s%N)
resume
b=$(( ($(date +%s%N) - a) / 1000000 ))
wait
ok "update finished at the start: its event is written under the lock of the log" '[ $b -ge 1500 ]'
cut_pkg
chmod 700 /etc/openthinrdp
cut_run
r=$?
ok "update: a settings folder left closed to the kiosk (remember.sh, up to 0.4.x) is opened again" \
  '[ "$(stat -c %a /etc/openthinrdp)" = 755 ]'
ok "update not cut: installed, nothing left armed" '[ $r = 0 ] && allnew && [ "$(cat $OTR/VERSION)" = 0.5.0 ] &&
  [ ! -e $UC/unfinished ] && [ "$(stat -c %a /etc/sudoers.d/openthinrdp)" = 440 ] || { cat /tmp/uc.out; false; }'
# a package with a script or a sudoers file that cannot be read touches nothing
for c in "rootfs/opt/openthinrdp/lib/zz.sh:ERROR: syntax of" "rootfs/etc/sudoers.d/openthinrdp:ERROR: sudoers"; do
  cut_pkg
  echo 'if then' >>$CP/${c%%:*}
  cut_run
  r=$?
  ok "update with a ${c%%:*} that is not valid: refused, nothing changed" '[ $r = 1 ] && grep -q "${c#*:}" /tmp/uc.out &&
    grep -q "^old 1" /opt/cutprobe/f1 && [ "$(cat $OTR/VERSION)" = 0.4.7 ] && [ ! -e $UC/unfinished ] ||
    { cat /tmp/uc.out; false; }'
done
# the files of the site the package carries
cp -a /etc/openthinrdp /tmp/uc.etc
cut_pkg
mkdir -p "$CP/site"
for f in update-key.asc update-key-mldsa.pem authorized_keys; do echo "of the site: $f" >$CP/site/$f; done
pin=$(printf '%064d' 7)
echo "SETTINGS_PIN_SHA256=$pin" >$CP/site/site.conf
cut_run
r=$?
ok "update with the files of the site: its keys are installed, its PIN goes to the file of root" '[ $r = 0 ] &&
  (for f in update-key.asc update-key-mldsa.pem authorized_keys; do cmp -s $CP/site/$f /etc/openthinrdp/$f || exit 1; done) &&
  [ "$(cat $OTR_PIN_SITE)" = $pin ] && none $pin $OTR_SITE || { cat /tmp/uc.out; false; }'
rm -rf /etc/openthinrdp /tmp/cutpkg
mv /tmp/uc.etc /etc/openthinrdp
# the session of a kiosk of before 0.5.0 goes on: its close key still finds the library of before
cut_pkg
echo '. /opt/openthinrdp/lib/common.sh' >$OTR/rdp-action.sh
echo 'cfg() { echo of-before; }' >>$OTR/lib/common.sh
cut_run
r=$?
ok "update under a kiosk of before 0.5.0: its close key keeps the library it reads" '[ $r = 0 ] &&
  [ "$(. $OTR/rdp-action.sh && cfg)" = of-before ] || { cat /tmp/uc.out; false; }'
rm -f "$OTR/rdp-action.sh" "$OTR/lib/kiosk-common.sh"
# the folder of the mark is the kiosk's: a link it put there makes root create nothing elsewhere
cut_pkg
ln -sfn /opt/cutprobe/made-as-root "$OTR_KRUN/kiosk.bootready"
cut_run
r=$?
ok "update: a link of the kiosk in place of its mark is not followed as root" '[ $r = 0 ] &&
  [ ! -e /opt/cutprobe/made-as-root ] || { cat /tmp/uc.out; false; }'
rm -f "$OTR_KRUN/kiosk.bootready"
# a package made on a computer with umask 002 has folders and files writable by their group: on the device that opens
# /etc to a group, and ssh refuses keys in such folders
(
  umask 002
  cut_pkg
  mkdir -p "$CP/rootfs/opt/cutprobe/new"
  echo x >$CP/rootfs/opt/cutprobe/new/file
  cut_run
)
r=$?
ok "update from a package made with umask 002: nothing on the device is left writable by a group" '[ $r = 0 ] &&
  [ "$(stat -c %a /opt/cutprobe /opt/cutprobe/new /opt/cutprobe/new/file /opt/cutprobe/f1)" = "755
755
644
644" ] || { stat -c "%a %n" /opt/cutprobe /opt/cutprobe/* /opt/cutprobe/new/*; false; }'
# the package list and the .deb files by architecture, and never the firmware of the list
rm -f /tmp/uc.apt
cut_pkg
mkdir -p "$CP/debs/amd64" "$CP/debs/arm64"
debmk otr-deb-amd64 1 amd64 "$CP/debs/amd64/otr-deb-amd64_1_amd64.deb"
debmk otr-deb-arm64 1 arm64 "$CP/debs/arm64/otr-deb-arm64_1_arm64.deb"
for a in amd64 arm64; do echo "otr-only-$a" >$CP/packages.$a; done
cut_run
r=$?
ok "update: the package list and the .deb files of this architecture only" '[ $r = 0 ] &&
  grep -q otr-only-amd64 /tmp/uc.apt && grep -q otr-deb-amd64 /tmp/uc.apt &&
  none arm64 /tmp/uc.apt || { cat /tmp/uc.out /tmp/uc.apt; false; }'
rm -f /tmp/uc.apt
cut_pkg
mkdir -p "$CP/debs/amd64"
for p in otr-deb-amd64 tpm2-openssl; do debmk "$p" 1 amd64 "$CP/debs/amd64/${p}_1_amd64.deb"; done
: >/tmp/uc.nomirror
cut_run
r=$?
rm -f /tmp/uc.nomirror
ok "update without a Debian mirror: TPM provider (libraries unobtainable) left for later, the rest installed" \
  '[ $r = 0 ] && grep -q "install .*otr-deb-amd64" /tmp/uc.apt &&
  none "install .*tpm2-openssl" /tmp/uc.apt && grep -qw tpm2-openssl $OTR_LIB/packages-missing ||
    { cat /tmp/uc.out /tmp/uc.apt; false; }'
rm -f "$OTR_LIB/packages-missing"
cut_pkg
cut_run FAIL_MV=/opt/cutprobe/f3
r=$?
ok "update: a file that cannot be copied ends install.sh with an error, said, and the version stays the old one" \
  '[ $r = 1 ] && whole && [ "$(cat $OTR/VERSION)" = 0.4.7 ] && grep -q "ERROR: copy_tree failed" /tmp/uc.out ||
  { cat /tmp/uc.out; false; }'
cut_pkg
cut_run "CUT_MV=*/openthinrdp/VERSION"
ok "update: the version is written after every other file of the package" 'allnew && [ "$(cat $OTR/VERSION)" = 0.4.7 ]'
# the programs and their modules change once what they use outside is on the disk
rm -f /tmp/uc.order
cut_pkg
cut_run ORDER=/tmp/uc.order
ok "update: the files of the system are on the disk before the first program or module changes" \
  '[ "$(awk -f - /tmp/uc.order <<<"
    /^\/opt\/cutprobe\// { other = NR }
    /^sync\$/ { if (other && !synced) synced = NR }
    /^\/opt\/openthinrdp\// { if (!program) program = NR }
    END { print (other && synced && program > synced) }")" = 1 ] || { head -20 /tmp/uc.order; false; }'
cut_pkg
cut_run FAIL_FIND=1
r=$?
ok "update: files that cannot be listed to the end leave the old version written" \
  '[ $r = 1 ] && [ "$(cat $OTR/VERSION)" = 0.4.7 ] || { cat /tmp/uc.out; false; }'
cut_pkg
cut_run FAIL_DIRS=1
r=$?
ok "update: folders that cannot be listed to the end leave the old version written" \
  '[ $r = 1 ] && [ "$(cat $OTR/VERSION)" = 0.4.7 ] || { cat /tmp/uc.out; false; }'
cut_pkg
echo /tmp/no-such-package >$UC/unfinished
cp "$OTR/update-resume.sh" "$UC/resume.sh"
resume
ok "update cut: a package that is gone is said" \
  '[ ! -e $UC/unfinished ] && grep -q "cut off, its package is gone" $OTR_EVENTS'
cut_pkg
mkdir -p "$CP/debs"
debmk otr-cutdeb 1.0 all "$CP/debs/otr-cutdeb_1.0_all.deb"
: >/tmp/uc.apt-fail
cut_run
r=$?
ok "update that fails before any file is replaced: nothing to finish at the next start" '[ $r = 1 ] &&
  [ ! -e $UC/unfinished ] && grep -q "^old 1" /opt/cutprobe/f1'
cut_pkg
cut_run CUT_MV=/opt/cutprobe/f3
echo 5 >$UC/unfinished.tries
resume
ok "update cut: after 5 starts that could not finish it, it is left to the updater" '[ ! -e $UC/unfinished ] &&
  grep -q "left to the updater" $OTR_EVENTS && none reboot /tmp/uc.systemctl'
# every start that cannot finish it is counted, and the count of an earlier update is not that of this one
cut_pkg
echo 5 >$UC/unfinished.tries
cut_run CUT_APT=1
for i in 1 2 3 4 5; do CUT_APT=1 resume; done
n=$(cat "$UC/unfinished.tries")
resume
ok "update cut: every start that cannot finish it is counted, from nothing for each update" \
  '[ "$n" = 5 ] && [ ! -e $UC/unfinished ] && [ "$(cat $OTR/VERSION)" = 0.4.7 ] ||
    { echo "tries=$n"; cat /tmp/uc.resume; false; }'
# the step through 0.4.4: a step that fails is tried 3 times, then once a day
cut_pkg
mkdir -p "$CP/rootfs/opt/openthinrdp/otr/updates"
touch "$CP/rootfs/opt/openthinrdp/otr/__init__.py" "$CP/rootfs/opt/openthinrdp/otr/updates/__init__.py"
printf 'def main(version):\n    open("/tmp/uc.bridge", "a").write("x\\n")\n    return 1\n' \
  >$CP/rootfs/opt/openthinrdp/otr/updates/bridge.py
echo 0.3.0 >$OTR/VERSION
rm -f /tmp/uc.bridge "$UC/bridge-fails"
for i in 1 2 3 4 5; do cut_run; done
n3=$(wc -l </tmp/uc.bridge)
touch -d "-2 days" "$UC/bridge-fails"
cut_run
cut_run
n4=$(wc -l </tmp/uc.bridge)
touch -d "+2 days" "$UC/bridge-fails" # written while the clock was ahead: no reason to wait until then
cut_run
ok "the step through 0.4.4: 3 failures, then not downloaded again at every check, once a day" '[ $n3 = 3 ] &&
  [ $n4 = 4 ] && [ "$(wc -l < /tmp/uc.bridge)" = 5 ] && grep -q "failed 3 times" $OTR_EVENTS'
rm -f "$UC/bridge-fails" /tmp/uc.bridge

# keys and releases of this part
OLDGPG=${GNUPGHOME-}
export GNUPGHOME=$(mktemp -d)
gpg -q --batch --passphrase '' --quick-gen-key "project <p@example.invalid>" ed25519 sign never
gpg -q --armor --export p@example.invalid >$OTR/keys/openthinrdp-release.asc
rm -f "$OTR/keys/openthinrdp-release-mldsa.pem"
# uc_release VERSION DIR [what its install.sh does], signed by the key of this part
uc_release() {
  RELEASE_INSTALL=${3:-} release "$1" p@example.invalid "$2"
}
# cut while the step installs 0.4.4 with its own code: the next start runs it again
uc_clean
uc_release 0.4.4 "$GH/v0.4.4" '[ -f /tmp/uc.brfail ] && exit 1; echo 0.4.4 > /opt/openthinrdp/VERSION'
echo 0.3.0 >$OTR/VERSION
: >/tmp/uc.brfail
: >/tmp/uc.systemctl
const "$OTR/otr/updates/bridge.py" LEAST 1
python3 -c 'import sys; sys.path.insert(0, "/opt/openthinrdp"); from otr.updates.bridge import main; '\
'sys.exit(main("0.4.4"))' >/tmp/uc.out 2>&1
r=$?
const_back "$OTR/otr/updates/bridge.py"
rm -f /tmp/uc.brfail
a=$(cat "$UC/unfinished")
resume
ok "the step through 0.4.4 cut or failed while installing: run again at the next start" '[ $r = 1 ] &&
  [ "$a" = $UC/bridge/pkg ] && [ "$(cat $OTR/VERSION)" = 0.4.4 ] && [ ! -e $UC/unfinished ] && [ ! -e $UC/bridge ] ||
  { cat /tmp/uc.out /tmp/uc.resume; false; }'

# a failed update leaves its mark, and the power goes while the same package is unpacked again: no half package is run,
# the one of before is
# the cut update could not be finished at this start and a newer release is out: its package stays for the next start
uc_clean
uc_release 0.9.1 /tmp/uc.share/updates
echo 0.5.0 >$OTR/VERSION
mkdir -p "$UC/pkg-0.9.0"
: >$UC/pkg-0.9.0/install.sh
echo "$UC/pkg-0.9.0" >$UC/unfinished
"$OTR/run" updates.main check /tmp/uc.share >/dev/null 2>&1
ok "a cut update not finished yet: the check of a newer release keeps its package" '[ -f $UC/pkg-0.9.0/install.sh ]'
uc_clean
mkdir -p "$UC/pkg-0.9.0" /tmp/uc.half
printf '#!/bin/bash\necho ran >> /tmp/uc.ran\nexit 1\n' >$UC/pkg-0.9.0/install.sh
echo "$UC/pkg-0.9.0" >$UC/unfinished
rm -f /tmp/uc.ran
printf '#!/bin/bash\necho half >> /tmp/uc.ran\n' >/tmp/uc.half/install.sh
tar -czf /tmp/uc.half.tgz -C /tmp/uc.half .
(cd "$OTR" && python3 -c 'import os, signal, sys, tarfile
from pathlib import Path
from otr.updates import source
source.os.sync = lambda: os.kill(os.getpid(), signal.SIGKILL)
source.unpack(Path("/tmp/uc.half.tgz"), Path(sys.argv[1]))' "$UC/pkg-0.9.0") >/dev/null 2>&1
r=$?
cp "$OTR/update-resume.sh" "$UC/resume.sh"
resume
ok "update cut while its package is unpacked again: the next start finishes with the one of before" '[ $r != 0 ] &&
  [ "$(cat /tmp/uc.ran)" = ran ] && [ -e $UC/unfinished ]'
uc_clean

# --- going back below 0.5.0 keeps the PIN of the settings (that version reads it from the settings files)
uc_clean
cp /tmp/uc.conf "$OTR_CONF"
sed -i '/^SETTINGS_PIN_SHA256=/d' "$OTR_CONF"
rm -f "$OTR_PIN" "$OTR_PIN_SITE" "$OTR_SITE"
H1=$(printf 1234 | sha256sum | cut -c1-64)
printf '%s' "$H1" >$OTR_PIN
echo 0.5.0 >$OTR/VERSION
mkdir -p "$UC/pkg-0.4.7"
printf '#!/bin/bash\n/opt/openthinrdp/run settings.pin migrate\ncp VERSION /opt/openthinrdp/VERSION\n' \
  >$UC/pkg-0.4.7/install.sh
echo 0.4.7 >$UC/pkg-0.4.7/VERSION
"$OTR/run" updates.main install 0.4.7 downgrade
ok "going back below 0.5.0: the PIN set on the device is in its settings again, and stays through the install" \
  '[ "$(sed -n "s/^SETTINGS_PIN_SHA256=//p" $OTR_CONF)" = $H1 ] && [ ! -e $OTR_PIN ] &&
  [ "$(cfg SETTINGS_PIN_SHA256)" = $H1 ]'
rm -f /run/openthinrdp-pin-handback
"$OTR/run" settings.pin migrate
ok "at the next update the line is taken out of the settings again" '[ "$(cat $OTR_PIN)" = $H1 ] &&
  none SETTINGS_PIN_SHA256 $OTR_CONF'
mkdir -p "$UC/pkg-0.5.1"
printf '#!/bin/bash\nexit 0\n' >$UC/pkg-0.5.1/install.sh
printf '%s' "$H1" >$OTR_PIN
"$OTR/run" updates.main install 0.5.1 downgrade
ok "going back to 0.5.0 or later: the PIN stays in its file of root" '[ -s $OTR_PIN ] &&
  none SETTINGS_PIN_SHA256 $OTR_CONF'
rm -f "$OTR_PIN"

rm -f /run/openthinrdp-notice /run/openthinrdp-newer "$OTR_KRUN/notice-closed"
# --- "Update now": the person is told what happened; failed attempts do not keep it from trying
printf '#!/bin/bash\nexit 0\n' >/usr/local/bin/systemd-run
chmod 755 /usr/local/bin/systemd-run
mkdir -p /tmp/uc.hub/OpenThinRdp/openthinrdp/releases/latest
ln -sfn /tmp/uc.gh /tmp/uc.hub/OpenThinRdp/openthinrdp/releases/latest/download
uc_clean
uc_release 0.9.0 /tmp/uc.gh
echo 0.5.0 >$OTR/VERSION
echo UPDATE_FROM=github >>$OTR_CONF
const "$OTR/otr/updates/source.py" SERVER '"file:///tmp/uc.hub"'
press() {
  echo n1 >$OTR_KRUN/openthinrdp-update-now
  chown "$OTR_KIOSK_USER" "$OTR_KRUN/openthinrdp-update-now"
  rm -f /run/openthinrdp-update-answer
  "$OTR/run" updates.main check-github
}
echo 3 >$UC/attempts-0.9.0
press
ok "Update now after failed attempts: tried again, and answered" \
  '[ "$(cat /run/openthinrdp-update-answer)" = started ] && [ ! -e $OTR_KRUN/openthinrdp-update-now ]'
uc_clean
rm -f /tmp/uc.gh/openthinrdp-update-0.9.0.tar.gz
press
ok "Update now that cannot start: the answer says why" \
  'grep -q "^ERROR 0.9.0: download of" /run/openthinrdp-update-answer'

# --- UPDATE_HOURS of a managed device (the clock stood in for)
printf '# central\n' >$OTR_LIB/central-common.conf
uc_release 0.9.1 /tmp/uc.share/updates
echo 0.5.0 >$OTR/VERSION
hours() {
  sed -i '/^UPDATE_HOURS=/d' "$OTR_CONF"
  echo "UPDATE_HOURS=$1" >>$OTR_CONF
  uc_clean
  rm -f /run/openthinrdp-update-now
  [ -z "${2-}" ] || : >/run/openthinrdp-update-now
  "$OTR/run" updates.main check /tmp/uc.share >/dev/null 2>&1
  grep -q "installs between" "$UC/status" && echo waits || { grep -q "install started" "$UC/status" && echo installs; }
}
win() {
  local h=$(date +%-H)
  echo "$(((h + $1) % 24))-$(((h + $2) % 24))"
}
ok "UPDATE_HOURS: inside them installs, outside waits; a job of the manager installs at once" \
  '[ "$(hours $(win 0 3))" = installs ] && [ "$(hours $(win 2 5))" = waits ] &&
  [ "$(hours $(win 2 5) now)" = installs ]'
ok "UPDATE_HOURS: the same hour twice is refused when saved" 'refused x "UPDATE_HOURS=3-3" &&
  refused x "UPDATE_HOURS=03-3" && check x "UPDATE_HOURS=3-4"'
sed -i '/^UPDATE_HOURS=/d' "$OTR_CONF"
rm -f /run/openthinrdp-update-now

# --- the packages an update could not install: tried again at most once an hour
uc_release 0.5.0 /tmp/uc.share/updates
uc_clean
retry() {
  rm -f "$UC/packages-retry" "$OTR_LIB/.apt-updated"
  echo otr-miss >$OTR_LIB/packages-missing
  : >/tmp/uc.apt
  env "$@" PATH="$CB":"$PATH" "$OTR/run" updates.main check /tmp/uc.share
}
retry X=1
ok "missing packages: installed at a later check, and said" '[ ! -e $OTR_LIB/packages-missing ] &&
  grep -q "install .* otr-miss" /tmp/uc.apt && grep -q "installed now: otr-miss" $OTR_EVENTS'
: >/tmp/uc.apt-fail
retry X=1
rm -f /tmp/uc.apt-fail
ok "missing packages: a failed install keeps them for later" '[ "$(cat $OTR_LIB/packages-missing)" = otr-miss ]'
const "$OTR/otr/disk.py" RESERVE 100000000
retry X=1
const_back "$OTR/otr/disk.py"
ok "missing packages: no room on the disk, not installed" '[ -e $OTR_LIB/packages-missing ] && [ ! -s /tmp/uc.apt ]'
touch "$UC/packages-retry"
: >/tmp/uc.apt
PATH=$CB:$PATH "$OTR/run" updates.main check /tmp/uc.share
ok "missing packages: not tried again within the hour" '[ ! -s /tmp/uc.apt ] && [ -e $OTR_LIB/packages-missing ]'
rm -f "$OTR_LIB/packages-missing" "$OTR_LIB/central-common.conf" /usr/local/bin/systemd-run

# --- publishing: pinned packages, the security mark, the post-quantum guard
rm -rf /tmp/mu2
cp -a /src /tmp/mu2
rm -rf /tmp/mu2/out
MU=/tmp/mu2/management/publish
SH=/tmp/mu2-share
rm -rf /tmp/mu2-share
mkdir -p "$SH/updates" "$SH/config/groups/pilot"
printf 'UPDATE_TO = 9.0.1\r\n' >$SH/config/thin-a.conf
printf 'UPDATE_TO=9.0.2\n' >$SH/config/groups/pilot/_group.conf
for p in 8.0.0:5 9.0.1:4 9.0.2:3 9.0.3:2 9.0.4:1;
  do touch -d "-${p#*:} days" "$SH/updates/openthinrdp-update-${p%:*}.tar.gz"; done
"$MU/make-update.sh" -v 9.1.0 -k p@example.invalid -o "$SH" >/tmp/uc.mu 2>&1
r=$?
ok "make-update: packages a device or a group is set to (UPDATE_TO, spaces and all) are kept" '[ $r = 0 ] &&
  ls $SH/updates/openthinrdp-update-{9.0.1,9.0.2,9.0.3,9.0.4,9.1.0}.tar.gz >/dev/null &&
  [ ! -e $SH/updates/openthinrdp-update-8.0.0.tar.gz ] || { cat /tmp/uc.mu; false; }'
rm -rf /tmp/mu2-share/config
"$MU/make-update.sh" -v 9.1.1 -k p@example.invalid -o "$SH" >/tmp/uc.mu 2>&1
r=$?
ok "make-update: a management folder without config\\ is published to the end" '[ $r = 0 ] &&
  grep -q "^PUBLISHED 9.1.1" /tmp/uc.mu'
ok "make-update: LATEST.txt says the last version with security fixes (SECURITY_SINCE)" \
  'grep -qx "security_since=$(grep -v "^#" $MU/SECURITY_SINCE)" $SH/updates/LATEST.txt &&
  none "^security=" $SH/updates/LATEST.txt'
ok "make-update: the package says the day of its version (otr/licensing.py), that of the CHANGELOG" \
  '[ "$(tar -xzOf $SH/updates/openthinrdp-update-9.1.1.tar.gz ./rootfs/opt/openthinrdp/BUILT)" = \
  "$(sed -n "/^## .*([0-9-]\+)/{s/^## .*(\([0-9-]*\)).*/\1/p;q}" /tmp/mu2/CHANGELOG.md)" ]'
mu_refused() {
  rm -rf /tmp/mu2/out
  O=$("$MU/make-update.sh" -v 9.1.2 2>&1)
  [ $? = 2 ] && grep -q "$1" <<<"$O" && [ ! -e /tmp/mu2/out/update-9.1.2 ]
}
mv "$MU/SECURITY_SINCE" /tmp/uc.ss
ok "make-update: no build without SECURITY_SINCE, with a value that is not a version, or newer than the build" \
  'mu_refused "SECURITY_SINCE is missing" && echo next > $MU/SECURITY_SINCE && mu_refused "not a version" &&
  echo 9.2.0 > $MU/SECURITY_SINCE && mu_refused "newer than the version"'
mv /tmp/uc.ss "$MU/SECURITY_SINCE"
cp "$OTR/keys/openthinrdp-release.asc" /tmp/mu2/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc
[ -f /tmp/mu2/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem ] ||
  echo x >/tmp/mu2/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem
rm -rf /tmp/mu2/out
O=$("$MU/make-update.sh" -v 9.1.3 -k p@example.invalid 2>&1)
r=$?
ok "make-update: the project key without -q (no post-quantum signature) builds nothing" '[ $r = 2 ] &&
  grep -q "signed with the project key" <<< "$O" && [ ! -e /tmp/mu2/out/update-9.1.3 ]'

cp /tmp/uc.ver "$OTR/VERSION"
cp /tmp/uc.conf "$OTR_CONF"
cp -a /tmp/uc.keys/. "$OTR/keys/"
mv /tmp/uc.central "$OTR_LIB/central-common.conf" 2>/dev/null
uc_clean
rm -rf /tmp/cutpkg /tmp/cutbin /opt/cutprobe /tmp/mu2 /tmp/mu2-share /tmp/uc.*
if [ -n "$OLDGPG" ]; then export GNUPGHOME=$OLDGPG; else unset GNUPGHOME; fi
