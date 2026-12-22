# --- updates cut off at any point, going back, the bands, the hours, publishing. Sourced by run-tests.sh: the code is
# run, with stand-ins on PATH for what the container has not (systemd) or what has to fail at a chosen moment.
cp $OTR/VERSION /tmp/uc.ver 2>/dev/null; cp $OTR_CONF /tmp/uc.conf
cp -a $OTR/keys /tmp/uc.keys; mv $OTR_LIB/central-common.conf /tmp/uc.central 2>/dev/null
cp $OTR/firmware.sh /tmp/uc.fw; cp $OTR/wl-build.sh /tmp/uc.wl
printf '#!/bin/bash\nexit 0\n' > $OTR/firmware.sh; printf '#!/bin/bash\nexit 0\n' > $OTR/wl-build.sh
UC=$OTR_LIB/update; mkdir -p "${UC:?}"
uc_clean(){ rm -rf /var/lib/openthinrdp/update/*; }
uc_clean
CP=/tmp/cutpkg; CB=/tmp/cutbin; mkdir -p $CB
# the stand-ins: the power goes (kill -9 of the script that called) when the command matches what the case asks
cat > $CB/mv <<'S'
#!/bin/bash
[[ -n ${CUT_MV-} && ${@: -1} == $CUT_MV ]] && { kill -9 $PPID; exit 1; }
[[ -n ${FAIL_MV-} && ${@: -1} == $FAIL_MV ]] && exit 1
exec /bin/mv "$@"
S
cat > $CB/systemctl <<'S'
#!/bin/bash
echo "$*" >> /tmp/uc.systemctl
[[ -n ${CUT_SC-} && "$*" == *"$CUT_SC"* ]] && { kill -9 $PPID; exit 1; }
exit 0
S
cat > $CB/apt-get <<'S'
#!/bin/bash
[ -n "${CUT_APT-}" ] && { kill -9 $PPID; exit 1; }
case " $* " in *" -s "*) exit 0 ;; *" install "*) [ -f /tmp/uc.apt-fail ] && exit 100; echo "$*" >> /tmp/uc.apt ;; esac
exit 0
S
printf '#!/bin/bash\nexit 0\n' > $CB/udevadm
chmod 755 $CB/*
# a package of the release 0.5.0 with the real install.sh, the real libraries and six probe files
cut_pkg(){ rm -rf /tmp/cutpkg /opt/cutprobe; mkdir -p $CP/rootfs/opt/openthinrdp/lib $CP/rootfs/etc/sudoers.d $CP/rootfs/etc/systemd/system $CP/rootfs/opt/cutprobe /opt/cutprobe
  cp /src/management/publish/install.sh $CP/; cp $OTR/lib/*.sh $CP/rootfs/opt/openthinrdp/lib/; cp $OTR/update-resume.sh $CP/rootfs/opt/openthinrdp/
  cp /src/rootfs/etc/sudoers.d/openthinrdp $CP/rootfs/etc/sudoers.d/; cp /src/rootfs/etc/systemd/system/openthinrdp-update-resume.service $CP/rootfs/etc/systemd/system/
  local i; for i in 1 2 3 4 5 6; do printf 'new %s\nwhole\n' $i > $CP/rootfs/opt/cutprobe/f$i; printf 'old %s\nwhole\n' $i > /opt/cutprobe/f$i; done
  echo 0.5.0 > $CP/VERSION; echo otr-not-a-package > $CP/packages.list
  echo 0.4.7 > $OTR/VERSION; rm -f $UC/unfinished* $OTR_LIB/.apt-updated $OTR_LIB/packages-missing /tmp/uc.apt-fail /etc/systemd/system/multi-user.target.wants/openthinrdp-update-resume.service; : > /tmp/uc.systemctl; }
cut_run(){ ( cd $CP && env PATH=$CB:$PATH "$@" bash ./install.sh ) > /tmp/uc.out 2>&1; }
whole(){ local i f; for i in 1 2 3 4 5 6; do f=$(cat /opt/cutprobe/f$i); [ "$f" = "$(printf 'old %s\nwhole' $i)" ] || [ "$f" = "$(printf 'new %s\nwhole' $i)" ] || return 1; done; }
allnew(){ local i; for i in 1 2 3 4 5 6; do cmp -s /opt/cutprobe/f$i $CP/rootfs/opt/cutprobe/f$i || return 1; done; }
resume(){ env PATH=$CB:$PATH bash $UC/resume.sh >/tmp/uc.resume 2>&1; }
for c in "CUT_APT=1:while apt runs" "CUT_MV=/opt/cutprobe/f3:in the middle of the files" "CUT_MV=*/openthinrdp/VERSION:before the version" "CUT_SC=daemon-reload:while the services are set"; do
  cut_pkg; cut_run "${c%%:*}"; r=$?
  ok "update cut ${c#*:}: every file whole, old or new, and the next start is armed to finish it" '[ $r != 0 ] && whole && [ "$(cat $UC/unfinished)" = $CP ] && [ -f $UC/resume.sh ] &&
    [ -L /etc/systemd/system/multi-user.target.wants/openthinrdp-update-resume.service ] || { cat /tmp/uc.out; false; }'
  resume; r=$?
  ok "update cut ${c#*:}: the next start installs it, records it and restarts" '[ $r = 0 ] && allnew && [ "$(cat $OTR/VERSION)" = 0.5.0 ] && [ "$(cat $OTR_LIB/update-version)" = 0.5.0 ] && [ ! -e $UC/unfinished ] &&
    grep -q "reboot" /tmp/uc.systemctl || { cat /tmp/uc.resume $OTR_LOG/update-resume.log; false; }'
done
cut_pkg; cut_run; r=$?
ok "update not cut: installed, nothing left armed" '[ $r = 0 ] && allnew && [ "$(cat $OTR/VERSION)" = 0.5.0 ] && [ ! -e $UC/unfinished ] || { cat /tmp/uc.out; false; }'
# the package list and the .deb files by architecture, and never the firmware of the list: which firmware is firmware.sh
cp $OTR/firmware.sh /tmp/uc.fwok; printf '#!/bin/bash\necho "$*" >> /tmp/uc.fwasked\n' > $OTR/firmware.sh; rm -f /tmp/uc.fwasked /tmp/uc.apt
cut_pkg; mkdir -p $CP/debs/amd64 $CP/debs/arm64; debmk otr-deb-amd64 1 amd64 $CP/debs/amd64/otr-deb-amd64_1_amd64.deb; debmk otr-deb-arm64 1 arm64 $CP/debs/arm64/otr-deb-arm64_1_arm64.deb
printf 'firmware-otr-listed\n#if ARCHITECTURES arm64\notr-only-arm64\n#endif\n#if ARCHITECTURES amd64\notr-only-amd64\n#endif\n' > $CP/packages.list; cut_run OTR_ARCH=amd64; r=$?
ok "update: the package list and the .deb files of this architecture only, no firmware of the list; the firmware through firmware.sh" '[ $r = 0 ] && grep -q otr-only-amd64 /tmp/uc.apt && grep -q otr-deb-amd64 /tmp/uc.apt &&
  ! grep -qE "arm64|firmware-otr-listed" /tmp/uc.apt && grep -qx check /tmp/uc.fwasked || { cat /tmp/uc.out /tmp/uc.apt; false; }'
cp /tmp/uc.fwok $OTR/firmware.sh
cut_pkg; cut_run FAIL_MV=/opt/cutprobe/f3; r=$?
ok "update: a file that cannot be copied ends install.sh with an error, said, and the version stays the old one" '[ $r = 1 ] && whole && [ "$(cat $OTR/VERSION)" = 0.4.7 ] && grep -q "ERROR: copy_tree failed" /tmp/uc.out || { cat /tmp/uc.out; false; }'
cut_pkg; cut_run "CUT_MV=*/openthinrdp/VERSION"
ok "update: the version is written after every other file of the package" 'allnew && [ "$(cat $OTR/VERSION)" = 0.4.7 ]'
cut_pkg; mkdir -p $CP/debs; debmk otr-cutdeb 1.0 all $CP/debs/otr-cutdeb_1.0_all.deb; : > /tmp/uc.apt-fail; cut_run; r=$?
ok "update that fails before any file is replaced: nothing to finish at the next start" '[ $r = 1 ] && [ ! -e $UC/unfinished ] && grep -q "^old 1" /opt/cutprobe/f1'
cut_pkg; cut_run CUT_MV=/opt/cutprobe/f3; echo 5 > $UC/unfinished.tries; resume
ok "update cut: after 5 starts that could not finish it, it is left to the updater" '[ ! -e $UC/unfinished ] && grep -q "left to the updater" $OTR_EVENTS && ! grep -q reboot /tmp/uc.systemctl'
# ui.py and screens/: cut while screens/ is copied or at ui.py, the old ui.py (one file, no folder) stays until every
# module of the new one is in place
cp -a $OTR/ui.py $OTR/screens /tmp/
ui_pkg(){ cut_pkg; cp /tmp/ui.py $CP/rootfs/opt/openthinrdp/; cp -r /tmp/screens $CP/rootfs/opt/openthinrdp/; rm -rf $CP/rootfs/opt/openthinrdp/screens/__pycache__ $OTR/screens; echo 'old ui' > $OTR/ui.py; }
ui_pkg; cut_run "CUT_MV=*/openthinrdp/screens/wifi.py"; r=$?
ok "update cut while screens/ is copied: ui.py is still the old one" '[ $r != 0 ] && [ "$(cat $OTR/ui.py)" = "old ui" ]'
ui_pkg; cut_run "CUT_MV=*/openthinrdp/ui.py"; r=$?
ok "update cut at ui.py: every module of screens/ is in place, ui.py still the old one; the next start puts the new one" '[ $r != 0 ] && [ "$(cat $OTR/ui.py)" = "old ui" ] &&
  diff -r $CP/rootfs/opt/openthinrdp/screens $OTR/screens && resume && cmp $CP/rootfs/opt/openthinrdp/ui.py $OTR/ui.py || { cat /tmp/uc.out; false; }'
cp /tmp/ui.py $OTR/ui.py; rm -rf $OTR/screens /tmp/ui.py; mv /tmp/screens $OTR/
# the step through 0.4.4: a step that fails is tried 3 times, then once a day
cut_pkg; printf '#!/bin/bash\necho x >> /tmp/uc.bridge\nexit 1\n' > $CP/rootfs/opt/openthinrdp/update-bridge.sh; echo 0.3.0 > $OTR/VERSION; rm -f /tmp/uc.bridge $UC/bridge-fails
for i in 1 2 3 4 5; do cut_run; done; n3=$(wc -l < /tmp/uc.bridge); touch -d "-2 days" $UC/bridge-fails; cut_run; cut_run
ok "the step through 0.4.4: 3 failures, then not downloaded again at every check, once a day" '[ $n3 = 3 ] && [ "$(wc -l < /tmp/uc.bridge)" = 4 ] && grep -q "failed 3 times" $OTR_EVENTS'
rm -f $UC/bridge-fails /tmp/uc.bridge

# keys and releases of this part
OLDGPG=${GNUPGHOME-}; export GNUPGHOME=$(mktemp -d)
gpg -q --batch --passphrase '' --quick-gen-key "project <p@example.invalid>" ed25519 sign never
gpg -q --armor --export p@example.invalid > $OTR/keys/openthinrdp-release.asc; rm -f $OTR/keys/openthinrdp-release-mldsa.pem
uc_release(){ local v=$1 d=$2 s; s=$(mktemp -d); mkdir -p "$d"; rm -f "$d"/LATEST.txt* "$d"/*.tar.gz; printf '%s\n' "${3:-exit 0}" > $s/install.sh
  tar -czf "$d/openthinrdp-update-$v.tar.gz" -C $s .
  printf 'version=%s\nfile=openthinrdp-update-%s.tar.gz\nsha256=%s\n' "$v" "$v" "$(sha256sum < "$d/openthinrdp-update-$v.tar.gz" | cut -c1-64)" > "$d/LATEST.txt"
  gpg -q --batch --yes --local-user p@example.invalid --armor --detach-sign -o "$d/LATEST.txt.sig" "$d/LATEST.txt"; }
# cut while the step installs 0.4.4 with its own code: the next start runs it again
uc_clean; uc_release 0.4.4 /tmp/uc.br/v0.4.4 '[ -f /tmp/uc.brfail ] && exit 1; echo 0.4.4 > /opt/openthinrdp/VERSION'
echo 0.3.0 > $OTR/VERSION; : > /tmp/uc.brfail; : > /tmp/uc.systemctl
OTR_UPDATE_TAG_URL="file:///tmp/uc.br/v%s" OTR_BRIDGE_MIN=1 bash $OTR/update-bridge.sh 0.4.4 >/tmp/uc.out 2>&1; r=$?
rm -f /tmp/uc.brfail; a=$(cat $UC/unfinished); resume
ok "the step through 0.4.4 cut or failed while installing: run again at the next start" '[ $r = 1 ] && [ "$a" = $UC/bridge/pkg ] && [ "$(cat $OTR/VERSION)" = 0.4.4 ] && [ ! -e $UC/unfinished ] || { cat /tmp/uc.out /tmp/uc.resume; false; }'

# a failed update leaves its mark, and the power goes while the same package is unpacked again: no half package is run
uc_clean; mkdir -p $UC/pkg-0.9.0 /tmp/uc.half; printf '#!/bin/bash\necho ran >> /tmp/uc.ran\nexit 1\n' > $UC/pkg-0.9.0/install.sh; echo $UC/pkg-0.9.0 > $UC/unfinished; rm -f /tmp/uc.ran
cp $UC/pkg-0.9.0/install.sh /tmp/uc.half/; tar -czf /tmp/uc.half.tgz -C /tmp/uc.half .
printf '#!/bin/bash\n/usr/bin/tar "$@"; kill -9 $PPID\n' > $CB/tar; chmod 755 $CB/tar
( env PATH=$CB:$PATH bash -c '. $0/lib/update-fetch.sh; upd_unpack /tmp/uc.half.tgz $1' $OTR $UC/pkg-0.9.0 ) >/dev/null 2>&1; r=$?; rm -f $CB/tar
cp $OTR/update-resume.sh $UC/resume.sh; resume
ok "update cut while its package is unpacked again: the next start runs nothing of it, the mark goes" '[ $r != 0 ] && [ ! -e /tmp/uc.ran ] && [ ! -e $UC/pkg-0.9.0 ] && [ ! -e $UC/unfinished ]'
( . $OTR/lib/update-fetch.sh; upd_unpack /tmp/uc.half.tgz $UC/pkg-0.9.0 && [ -f $UC/pkg-0.9.0/install.sh ] && [ ! -e $UC/pkg-0.9.0.new ] && head -c 60 /tmp/uc.half.tgz > /tmp/uc.bad.tgz && ! upd_unpack /tmp/uc.bad.tgz $UC/pkg-0.9.0 2>/dev/null && [ ! -e $UC/pkg-0.9.0 ] && [ ! -e $UC/pkg-0.9.0.new ] ); r=$?
ok "a package is unpacked whole or not at all" '[ $r = 0 ]'
uc_clean

# --- going back below 0.5.0 keeps the PIN of the settings (that version reads it from the settings files)
uc_clean; cp /tmp/uc.conf $OTR_CONF; sed -i '/^SETTINGS_PIN_SHA256=/d' $OTR_CONF; rm -f $OTR_PIN $OTR_PIN_SITE $OTR_SITE
H1=$(printf 1234 | sha256sum | cut -c1-64); printf '%s' $H1 > $OTR_PIN; echo 0.5.0 > $OTR/VERSION
mkdir -p $UC/pkg-0.4.7; printf '#!/bin/bash\n. /opt/openthinrdp/lib/common.sh; otr_pin_migrate\ncp VERSION /opt/openthinrdp/VERSION\n' > $UC/pkg-0.4.7/install.sh; echo 0.4.7 > $UC/pkg-0.4.7/VERSION
$OTR/auto-update.sh install 0.4.7 downgrade
ok "going back below 0.5.0: the PIN set on the device is in its settings again, and stays through the install" '[ "$(sed -n "s/^SETTINGS_PIN_SHA256=//p" $OTR_CONF)" = $H1 ] && [ ! -e $OTR_PIN ] && ( cfg_unload; [ "$(cfg SETTINGS_PIN_SHA256)" = $H1 ] )'
rm -f /run/openthinrdp-pin-handback; otr_pin_migrate
ok "at the next update the line is taken out of the settings again" '[ "$(cat $OTR_PIN)" = $H1 ] && ! grep -q SETTINGS_PIN_SHA256 $OTR_CONF'
mkdir -p $UC/pkg-0.5.1; printf '#!/bin/bash\nexit 0\n' > $UC/pkg-0.5.1/install.sh; printf '%s' $H1 > $OTR_PIN; $OTR/auto-update.sh install 0.5.1 downgrade
ok "going back to 0.5.0 or later: the PIN stays in its file of root" '[ -s $OTR_PIN ] && ! grep -q SETTINGS_PIN_SHA256 $OTR_CONF'
rm -f $OTR_PIN

# --- two bands, one after the other, never again (the security notice and the newer version)
( kload; otr_lang_load $OTR/lang/en.txt; GREETER=1; ev(){ :; }; ui(){ return 0; }
  printf 'id=n1\ntext=a notice\nmanaged=yes\n' > /run/openthinrdp-notice; printf 'version=0.9.0\nsecurity_missing=no\n' > /run/openthinrdp-newer; rm -f $OTR_KRUN/notice-closed
  o=""; for i in 1 2 3; do notice_band_args || break; o+="$NB_ID "; notice_band_run; done; echo "$o" > /tmp/uc.bands )
ok "kiosk: with a notice and a newer version each band is closed once and stays closed" '[ "$(cat /tmp/uc.bands)" = "n1 newer-0.9.0 " ]'
rm -f /run/openthinrdp-notice /run/openthinrdp-newer $OTR_KRUN/notice-closed

# --- "Update now": the person is told what happened; failed attempts do not keep it from trying
printf '#!/bin/bash\nexit 0\n' > /usr/local/bin/systemd-run; chmod 755 /usr/local/bin/systemd-run
uc_clean; uc_release 0.9.0 /tmp/uc.gh; echo 0.5.0 > $OTR/VERSION; echo UPDATE_FROM=github >> $OTR_CONF
press(){ echo n1 > $OTR_KRUN/openthinrdp-update-now; chown $OTR_KIOSK_USER $OTR_KRUN/openthinrdp-update-now; rm -f /run/openthinrdp-update-answer; OTR_UPDATE_BASE_URL=file:///tmp/uc.gh $OTR/auto-update.sh check-github; }
echo 3 > $UC/attempts-0.9.0; press
ok "Update now after failed attempts: tried again, and answered" '[ "$(cat /run/openthinrdp-update-answer)" = started ] && [ ! -e $OTR_KRUN/openthinrdp-update-now ]'
uc_clean; rm -f /tmp/uc.gh/openthinrdp-update-0.9.0.tar.gz; press
ok "Update now that cannot start: the answer says why" 'grep -q "^ERROR 0.9.0: download of" /run/openthinrdp-update-answer'
( kload; otr_lang_load $OTR/lang/en.txt; ui(){ printf '%s\n' "$@" >> /tmp/uc.ui; }; NOTICE_WAIT=1; rm -f /tmp/uc.ui; : > $OTR_KRUN/notice-asked; sleep 0.1
  echo started > /tmp/uc.ans; NOTICE_ANSWER=/tmp/uc.ans notice_update_answer; touch $OTR_KRUN/notice-asked; sleep 0.1; echo "ERROR 0.9.0: no" > /tmp/uc.ans; NOTICE_ANSWER=/tmp/uc.ans notice_update_answer )
ok "kiosk: the answer to Update now is said on the screen: started, or why not" 'grep -q "installs by itself" /tmp/uc.ui && grep -q "ERROR 0.9.0: no" /tmp/uc.ui'

# --- UPDATE_HOURS of a managed device (the clock stood in for)
printf '#!/bin/bash\n[ "$1" = +%%H ] && { echo $FAKEH; exit 0; }\nexec /bin/date "$@"\n' > $CB/date; chmod 755 $CB/date
printf '# central\n' > $OTR_LIB/central-common.conf; uc_release 0.9.1 /tmp/uc.share/updates; echo 0.5.0 > $OTR/VERSION
hours(){ sed -i '/^UPDATE_HOURS=/d' $OTR_CONF; echo "UPDATE_HOURS=$1" >> $OTR_CONF; uc_clean; rm -f /run/openthinrdp-update-now; [ -z "${3-}" ] || : > /run/openthinrdp-update-now
  FAKEH=$2 PATH=$CB:$PATH $OTR/auto-update.sh check /tmp/uc.share >/dev/null 2>&1; grep -q "installs between" $UC/status && echo waits || { grep -q "install started" $UC/status && echo installs; }; }
ok "UPDATE_HOURS: inside them installs, outside waits, also across midnight; a job of the manager installs at once" '[ "$(hours 2-5 03)" = installs ] && [ "$(hours 2-5 05)" = waits ] && [ "$(hours 2-5 01)" = waits ] &&
  [ "$(hours 22-6 23)" = installs ] && [ "$(hours 22-6 05)" = installs ] && [ "$(hours 22-6 12)" = waits ] && [ "$(hours 2-5 12 now)" = installs ] && [ "$(hours 3-3 12)" = installs ]'
ok "UPDATE_HOURS: the same hour twice is refused when saved" '! check x "UPDATE_HOURS=3-3" && ! check x "UPDATE_HOURS=03-3" && check x "UPDATE_HOURS=3-4"'
sed -i '/^UPDATE_HOURS=/d' $OTR_CONF; rm -f /run/openthinrdp-update-now

# --- the packages an update could not install: tried again at most once an hour
uc_release 0.5.0 /tmp/uc.share/updates; uc_clean
retry(){ rm -f $UC/packages-retry $OTR_LIB/.apt-updated; echo otr-miss > $OTR_LIB/packages-missing; : > /tmp/uc.apt; env "$@" PATH=$CB:$PATH $OTR/auto-update.sh check /tmp/uc.share; }
retry X=1
ok "missing packages: installed at a later check, and said" '[ ! -e $OTR_LIB/packages-missing ] && grep -q "install .* otr-miss" /tmp/uc.apt && grep -q "installed now: otr-miss" $OTR_EVENTS'
: > /tmp/uc.apt-fail; retry X=1; rm -f /tmp/uc.apt-fail
ok "missing packages: a failed install keeps them for later" '[ "$(cat $OTR_LIB/packages-missing)" = otr-miss ]'
retry OTR_DISK_RESERVE_MB=100000000
ok "missing packages: no room on the disk, not installed" '[ -e $OTR_LIB/packages-missing ] && [ ! -s /tmp/uc.apt ]'
touch $UC/packages-retry; : > /tmp/uc.apt; PATH=$CB:$PATH $OTR/auto-update.sh check /tmp/uc.share
ok "missing packages: not tried again within the hour" '[ ! -s /tmp/uc.apt ] && [ -e $OTR_LIB/packages-missing ]'
rm -f $OTR_LIB/packages-missing $OTR_LIB/central-common.conf /usr/local/bin/systemd-run

# --- the settings and the diagnostics of the management folder (report.sh's parts, run as it runs them)
( . $OTR/lib/report-settings.sh; OTR_LIB=$(mktemp -d); MNT=$(mktemp -d); mkdir -p $MNT/config; H=thin1; MODE=plain; CRED=/nonexistent; SK=""; MCS=off
  take(){ echo "$MNT/$1"; }; signed_ok(){ :; }; unsigned(){ :; }; gone_keep(){ return 1; }; central_keys_write(){ :; }; once(){ :; }; : > $OTR_EVENTS
  echo "DEFAULT_USER=mario" > $OTR_LIB/central-host.conf; echo "BROKER=b" > $MNT/config/common.conf
  report_settings; report_settings; cp $OTR_LIB/central-host.conf /tmp/uc.host )
ok "report: no file of this device in the folder keeps its last central settings, said once" 'grep -qx DEFAULT_USER=mario /tmp/uc.host && [ "$(grep -c "its last settings kept" $OTR_EVENTS)" = 1 ]'
( . $OTR/lib/report-send.sh; OTR_LIB=$(mktemp -d); MNT=$(mktemp -d); H=thin1; RS=x; LOG=/tmp/uc.log; OUT=/tmp/uc.status; echo s > $OUT; mkdir -p $OTR_LIB/diag $MNT/diag; : > $OTR_EVENTS
  touch -d "-1 hour" $OTR_LIB/diag-request-done; : > $MNT/diag/$H.request; D=$(mktemp -d); OTR=$D
  printf '#!/bin/bash\nexit 1\n' > $D/diag-bundle.sh; chmod 755 $D/diag-bundle.sh; report_send
  [ "$MNT/diag/$H.request" -nt $OTR_LIB/diag-request-done ] && echo asked > /tmp/uc.diag1
  # the copy to the folder fails (a folder in the place of the file): the bundle stays on the device
  : > $OTR_LIB/diag/a.tar.gz; mkdir -p $MNT/diag/a.tar.gz/a.tar.gz; report_send; [ -f $OTR_LIB/diag/a.tar.gz ] && echo kept > /tmp/uc.diag2
  rm -rf $MNT/diag/a.tar.gz; printf '#!/bin/bash\nexit 0\n' > $D/diag-bundle.sh; report_send
  [ -f $MNT/diag/a.tar.gz ] && [ -f $OTR_LIB/diag/sent/a.tar.gz ] && [ ! "$MNT/diag/$H.request" -nt $OTR_LIB/diag-request-done ] && echo sent > /tmp/uc.diag3 )
ok "report: a diagnostics request whose bundle cannot be made or copied stays asked, and is sent when it can" '[ "$(cat /tmp/uc.diag1 /tmp/uc.diag2 /tmp/uc.diag3)" = "$(printf "asked\nkept\nsent")" ]'

# --- publishing: pinned packages, the security mark, the post-quantum guard
rm -rf /tmp/mu2; cp -a /src /tmp/mu2; rm -rf /tmp/mu2/out; MU=/tmp/mu2/management/publish
SH=/tmp/mu2-share; rm -rf /tmp/mu2-share; mkdir -p $SH/updates $SH/config/groups/pilot
printf 'UPDATE_TO = 9.0.1\r\n' > $SH/config/thin-a.conf; printf 'UPDATE_TO=9.0.2\n' > $SH/config/groups/pilot/_group.conf
for p in 8.0.0:5 9.0.1:4 9.0.2:3 9.0.3:2 9.0.4:1; do touch -d "-${p#*:} days" $SH/updates/openthinrdp-update-${p%:*}.tar.gz; done
$MU/make-update.sh -v 9.1.0 -k p@example.invalid -o $SH >/tmp/uc.mu 2>&1; r=$?
ok "make-update: packages a device or a group is set to (UPDATE_TO, spaces and all) are kept" '[ $r = 0 ] && ls $SH/updates/openthinrdp-update-{9.0.1,9.0.2,9.0.3,9.0.4,9.1.0}.tar.gz >/dev/null && [ ! -e $SH/updates/openthinrdp-update-8.0.0.tar.gz ] || { cat /tmp/uc.mu; false; }'
rm -rf /tmp/mu2-share/config
$MU/make-update.sh -v 9.1.1 -k p@example.invalid -o $SH >/tmp/uc.mu 2>&1; r=$?
ok "make-update: a management folder without config\\ is published to the end" '[ $r = 0 ] && grep -q "^PUBLISHED 9.1.1" /tmp/uc.mu'
ok "make-update: LATEST.txt says the last version with security fixes (SECURITY_SINCE)" 'grep -qx "security_since=$(grep -v "^#" $MU/SECURITY_SINCE)" $SH/updates/LATEST.txt && ! grep -q "^security=" $SH/updates/LATEST.txt'
mu_refused(){ rm -rf /tmp/mu2/out; O=$($MU/make-update.sh -v 9.1.2 2>&1); [ $? = 2 ] && grep -q "$1" <<< "$O" && [ ! -e /tmp/mu2/out/update-9.1.2 ]; }
mv $MU/SECURITY_SINCE /tmp/uc.ss
ok "make-update: no build without SECURITY_SINCE, with a value that is not a version, or newer than the build" 'mu_refused "SECURITY_SINCE is missing" && echo next > $MU/SECURITY_SINCE && mu_refused "not a version" && echo 9.2.0 > $MU/SECURITY_SINCE && mu_refused "newer than the version"'
mv /tmp/uc.ss $MU/SECURITY_SINCE
cp $OTR/keys/openthinrdp-release.asc /tmp/mu2/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc
[ -f /tmp/mu2/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem ] || echo x > /tmp/mu2/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem
rm -rf /tmp/mu2/out; O=$($MU/make-update.sh -v 9.1.3 -k p@example.invalid 2>&1); r=$?
ok "make-update: the project key without -q (no post-quantum signature) builds nothing" '[ $r = 2 ] && grep -q "signed with the project key" <<< "$O" && [ ! -e /tmp/mu2/out/update-9.1.3 ]'

cp /tmp/uc.ver $OTR/VERSION; cp /tmp/uc.conf $OTR_CONF; cp -a /tmp/uc.keys/. $OTR/keys/
cp /tmp/uc.fw $OTR/firmware.sh; cp /tmp/uc.wl $OTR/wl-build.sh; mv /tmp/uc.central $OTR_LIB/central-common.conf 2>/dev/null
uc_clean; rm -rf /tmp/cutpkg /tmp/cutbin /opt/cutprobe /tmp/mu2 /tmp/mu2-share /tmp/uc.*; if [ -n "$OLDGPG" ]; then export GNUPGHOME=$OLDGPG; else unset GNUPGHOME; fi; cfg_unload
