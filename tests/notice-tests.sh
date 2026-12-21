# Tests of: the step through 0.4.4 for a very old device (install.sh of the package, update-bridge.sh), the signed security
# notice (lib/notice.sh, the band of the sign-in screen), security=yes crossing a major update, and the line for a live
# stick that cannot update. Sourced by run-tests.sh after the update tests: it uses their throw-away keys ($GNUPGHOME,
# project key p@, site key s@, stranger x@), release() and notice_github_check(), and leaves the files it touches as it found them.
cfg_unload
NU=$OTR_LIB/update; NV=$(cat $OTR/VERSION 2>/dev/null); NT=$(mktemp -d)
nclean(){ rm -rf "${NU:?}"/pkg-* "${NU:?}"/attempts-* "${NU:?}"/openthinrdp-update-*.tar.gz; }
[ -f $OTR_LIB/central-common.conf ] && mv $OTR_LIB/central-common.conf $NT/cc.keep
cp -a "$OTR_CONF" $NT/conf.keep 2>/dev/null; : > "$OTR_CONF"
nclean; rm -f /run/openthinrdp-update-offer /run/openthinrdp-notice /run/openthinrdp-live-old
# a stand-in for systemd-run (no systemd in the container); the real one, if any, is put back at the end
[ -e /usr/local/bin/systemd-run ] && cp -p /usr/local/bin/systemd-run $NT/sdrun.keep
printf '#!/bin/bash\nexit 0\n' > /usr/local/bin/systemd-run; chmod 755 /usr/local/bin/systemd-run
export OTR_UPDATE_BASE_URL=file:///tmp/otr-release
# the check of GitHub, as the update tests make it (github_check) but with this file's own variable $NU: $U is used by later tests for other things
notice_github_check(){ rm -f $NU/github-checked; $OTR/auto-update.sh check-github; }
# a release as release() makes it, with its own install.sh (it puts its VERSION in place, as the real one does)
mkrel(){ local v=$1 k=$2 d=$3 s; release "$v" "$k" "$d"; s=$(mktemp -d)
  printf '#!/bin/bash\ncp VERSION /opt/openthinrdp/VERSION\n' > $s/install.sh; echo "$v" > $s/VERSION; tar -xzf "$d/openthinrdp-update-$v.tar.gz" -C $s ./CHANGELOG.md
  tar -czf "$d/openthinrdp-update-$v.tar.gz" -C $s .
  printf 'version=%s\nfile=openthinrdp-update-%s.tar.gz\nsha256=%s\n' "$v" "$v" "$(sha256sum < "$d/openthinrdp-update-$v.tar.gz" | cut -c1-64)" > "$d/LATEST.txt"
  gpg -q --batch --yes --local-user "$k" --armor --detach-sign -o "$d/LATEST.txt.sig" "$d/LATEST.txt"; }

# --- A: a device before 0.4.3 without a management folder takes the step through 0.4.4 itself
# the real block of install.sh, run from a package that holds the libraries and update-bridge.sh
BLK=$(sed -n '/^FROM_MIN=0.4.3$/,/^for f in rootfs/p' /src/management/publish/install.sh | sed '$d')
PK=$NT/pkg; mkdir -p $PK/rootfs/opt/openthinrdp; cp -a $OTR/lib $OTR/update-bridge.sh $PK/rootfs/opt/openthinrdp/; echo 0.5.0 > $PK/VERSION
bridge(){ ( cd $PK; log(){ echo "$*"; }; eval "$BLK"; echo FELLTHROUGH ) 2>&1; }
export OTR_UPDATE_TAG_URL=file:///tmp/otr-tags/v%s
mkrel 0.4.4 p@example.invalid /tmp/otr-tags/v0.4.4
echo 0.3.15 > $OTR/VERSION; touch $NU/attempts-0.5.0 $NU/github-checked
# the old updater (0.4.1 and 0.3.6 alike): writes attempts-<release> BEFORE it runs the install, and on success writes the
# release as the version installed; on a failure it writes nothing but the status
rm -f $OTR_LIB/update-version; echo 1 > $NU/attempts-0.5.0
R=$(bridge); RC=$?
[ $RC = 0 ] && echo 0.5.0 > $OTR_LIB/update-version
CUR=$(cat $OTR_LIB/update-version 2>/dev/null || cat $OTR/VERSION)
ok "install.sh, a device before 0.4.3 without a management folder: 0.4.4 is fetched, checked and installed by itself" '[ "$(cat $OTR/VERSION)" = 0.4.4 ] &&
  ! printf "%s\n" "$R" | grep -q FELLTHROUGH && [ ! -f $NU/github-checked ] && grep -q "software update 0.4.4 installed, as the step before a newer release" $OTR_EVENTS'
ok "install.sh: the package ends with an error even then, its last line says why, so the old updater does not record the release as installed" '[ $RC != 0 ] &&
  [ "$(printf "%s\n" "$R" | tail -1)" = "0.4.4 installed as the step before 0.5.0; that follows at the next check" ]'
ok "install.sh: what a 0.4.4 updater reads as the version installed is 0.4.4, not the release; the attempts of the release are not counted" '[ "$CUR" = 0.4.4 ] && [ "$(cat $OTR_LIB/update-version)" = 0.4.4 ] && [ ! -f $NU/attempts-0.5.0 ]'
echo 0.3.15 > $OTR/VERSION; mkrel 0.4.4 x@example.invalid /tmp/otr-tags/v0.4.4; touch $NU/attempts-0.5.0; : > $OTR_EVENTS
R=$(bridge)
ok "install.sh: a 0.4.4 signed by another key is not installed; the attempts counter of the updater is cleared, so the package is tried again" '[ "$(cat $OTR/VERSION)" = 0.3.15 ] &&
  printf "%s\n" "$R" | grep -q "could not be installed" && [ ! -f $NU/attempts-0.5.0 ] && grep -q "signature of LATEST.txt of 0.4.4 is not good" $OTR_EVENTS'
mkrel 0.4.4 p@example.invalid /tmp/otr-tags/v0.4.4; echo tampered >> /tmp/otr-tags/v0.4.4/openthinrdp-update-0.4.4.tar.gz; : > $OTR_EVENTS
R=$(bridge)
ok "install.sh: a 0.4.4 package that is not the one LATEST.txt names (hash) is not installed" '[ "$(cat $OTR/VERSION)" = 0.3.15 ] && grep -q "hash of openthinrdp-update-0.4.4.tar.gz differs" $OTR_EVENTS'
rm -rf /tmp/otr-tags; : > $OTR_EVENTS
R=$(bridge); RC=$?
ok "install.sh: GitHub not answering: nothing installed, tried again at the next check, the error ends the package" '[ $RC != 0 ] && [ "$(cat $OTR/VERSION)" = 0.3.15 ] && printf "%s\n" "$R" | grep -q "tried again at the next check"'
mkrel 0.4.4 p@example.invalid /tmp/otr-tags/v0.4.4; printf '# the central settings of the folder\n' > $OTR_LIB/central-common.conf
R=$(bridge)
ok "install.sh: a device with a management folder keeps today's behaviour: refused, 0.4.4 first (the manager does the step), nothing fetched" '[ "$(cat $OTR/VERSION)" = 0.3.15 ] && printf "%s\n" "$R" | grep -q "install 0.4.4 first (UPDATE_TO=0.4.4)"'
rm -f $OTR_LIB/central-common.conf; echo 0.4.3 > $OTR/VERSION
R=$(bridge)
ok "install.sh: 0.4.3 or later goes on with the package as before" 'printf "%s\n" "$R" | grep -q FELLTHROUGH && [ "$(cat $OTR/VERSION)" = 0.4.3 ]'
rm -rf /tmp/otr-tags; unset OTR_UPDATE_TAG_URL

# --- B: the signed security notice
# the keys of the project: the OpenPGP one is on the device (updates-tests); a post-quantum one made here
mkdir -p $NT/root/management/publish $NT/root/rootfs/opt/openthinrdp/keys
cp /src/management/publish/make-notice.sh /src/management/publish/sign-mldsa.sh $NT/root/management/publish/
openssl genpkey -algorithm ML-DSA-65 -out $NT/pq.pem 2>/dev/null; openssl pkey -in $NT/pq.pem -pubout -out $NT/pq-pub.pem
cp $OTR/keys/openthinrdp-release-mldsa.pem $NT/real-mldsa.keep   # the device's own key, put back at the end
cp $NT/pq-pub.pem $NT/root/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem; cp $NT/pq-pub.pem $OTR/keys/openthinrdp-release-mldsa.pem
NS=$NT/site; mkdir -p $NS; SRV=18097
( cd $NS && exec python3 -m http.server $SRV --bind 127.0.0.1 >$NT/http.log 2>&1 ) & NP=$!
for i in $(seq 20); do python3 -c 'import socket; socket.create_connection(("127.0.0.1", 18097), 1)' 2>/dev/null && break; sleep 0.5; done
export OTR_UPDATE_NOTICE_URL=http://127.0.0.1:$SRV
mknotice(){ local o=$NS; [ "${1:-}" = -o ] && { o=$2; shift 2; }; bash $NT/root/management/publish/make-notice.sh -k "$K" -q $NT/pq.pem -o "$o" "$@" >/dev/null 2>&1; }
notice_now(){ rm -f $NU/notice-checked; $OTR/auto-update.sh check-notice; }
nrun(){ sed -n "s/^$1=//p" /run/openthinrdp-notice 2>/dev/null; }
K=p@example.invalid; echo 0.5.0 > $OTR/VERSION; : > $OTR_EVENTS
mknotice -i sec-1 -f 0.5.1 -t "Update soon: a flaw in sign-in." -l it="Aggiorna presto: un difetto nell'accesso." -u https://example.org/sec-1
ok "make-notice.sh: NOTICE.txt with its signatures, the fields as the devices read them" 'grep -qx "id=sec-1" $NS/NOTICE.txt && grep -qx "severity=security" $NS/NOTICE.txt &&
  grep -qx "fixed_in=0.5.1" $NS/NOTICE.txt && grep -q "^text_it=" $NS/NOTICE.txt && [ -s $NS/NOTICE.txt.sig ] && [ -s $NS/NOTICE.txt.mldsa ]'
notice_now
ok "notice: verified, the device is below fixed_in: it is published for the screen (id, text in English, link, not managed)" '[ "$(nrun id)" = sec-1 ] &&
  [ "$(nrun text)" = "Update soon: a flaw in sign-in." ] && [ "$(nrun url)" = https://example.org/sec-1 ] && [ "$(nrun managed)" = no ]'
printf 'LANGUAGE=it\n' > "$OTR_CONF"; notice_now; L1=$(nrun text); printf 'LANGUAGE=nl\n' > "$OTR_CONF"; notice_now; L2=$(nrun text); : > "$OTR_CONF"
ok "notice: the text in the language of the device, the English one when it has none" '[ "$L1" = "Aggiorna presto: un difetto nell'"'"'accesso." ] && [ "$L2" = "Update soon: a flaw in sign-in." ]'
printf '# the central settings of the folder\n' > $OTR_LIB/central-common.conf; notice_now
ok "notice: a device with a management folder shows the one it has, marked managed (the screen only says the administrator updates it)" '[ "$(nrun managed)" = yes ] && [ "$(nrun id)" = sec-1 ]'
# a device with a management folder never asks GitHub: a newer notice there is not even looked at
mknotice -i sec-gh -f 0.5.1 -t "On GitHub."; H0=$(wc -l < $NT/http.log); notice_now
ok "notice: a device with a management folder does not contact GitHub for it" '[ "$(nrun id)" = sec-1 ] && [ "$(wc -l < $NT/http.log)" = "$H0" ]'
# ... it reads the folder, updates\notice\, the same files with the same checks, only while the folder is mounted
FM=$NT/mnt; mkdir -p $FM/updates/notice; mknotice -o $FM/updates/notice -i sec-fold -f 0.5.1 -t "From the folder."
$OTR/auto-update.sh check-notice $FM
ok "notice: a device with a management folder reads the notice in updates/notice of the folder, verified like the one of GitHub" '[ "$(nrun id)" = sec-fold ] && [ "$(nrun text)" = "From the folder." ] && [ "$(nrun managed)" = yes ]'
K=x@example.invalid; mknotice -o $FM/updates/notice -i evil -f 9.9.9 -t "Install my program"; K=p@example.invalid
$OTR/auto-update.sh check-notice $FM
ok "notice: a notice of the folder signed by another key is ignored, the last good one stays" '[ "$(nrun id)" = sec-fold ]'
rm -f $FM/updates/notice/NOTICE.txt*; $OTR/auto-update.sh check-notice $FM
ok "notice: nothing in the folder at one check: the kept notice stays (an upload that replaces the files can leave it out for a moment)" '[ -e $OTR_LIB/notice.txt ]'
$OTR/auto-update.sh check-notice $FM
ok "notice: nothing in the folder (any more): the device drops the notice" '[ ! -e /run/openthinrdp-notice ] && [ ! -e $OTR_LIB/notice.txt ]'
rm -f $OTR_LIB/central-common.conf $NU/bad-notice; mknotice -i sec-1 -f 0.5.1 -t "Update soon: a flaw in sign-in."; notice_now
echo 0.5.1 > $OTR/VERSION; notice_now
ok "notice: a device at the version that fixes it (or above) shows nothing" '[ ! -e /run/openthinrdp-notice ]'
echo 0.5.0 > $OTR/VERSION; notice_now
K=x@example.invalid; mknotice -i evil -f 9.9.9 -t "Install my program"; K=p@example.invalid; : > $OTR_EVENTS
notice_now
ok "notice: one signed by another key is ignored, said once in the events; the last good notice stays" '[ "$(nrun id)" = sec-1 ] && grep -q "security notice ignored" $OTR_EVENTS && ! grep -q evil $OTR_LIB/notice.txt'
mknotice -i sec-2 -f 0.5.1 -t "Second notice."; sed -i 's/^text_en=.*/text_en=Changed after signing./' $NS/NOTICE.txt; notice_now
ok "notice: a text changed after signing does not verify" '[ "$(nrun id)" = sec-1 ]'
mknotice -i sec-2 -f 0.5.1 -t "Second notice."; rm -f $NS/NOTICE.txt.mldsa; notice_now
ok "notice: without its post-quantum signature, once the device has the project key, it is not taken" '[ "$(nrun id)" = sec-1 ]'
mknotice -i sec-2 -f 0.5.1 -t "Second notice."; rm -f $OTR_LIB/pq-required.notice; notice_now
ok "notice: a good new one replaces the old" '[ "$(nrun id)" = sec-2 ] && [ "$(nrun text)" = "Second notice." ]'
ok "notice: the channel is among the ones the status file says require a post-quantum signature (PQ_REQUIRED)" '[ -f $OTR_LIB/pq-required.notice ] && pq_required | grep -qw notice'
rm -f $NS/NOTICE.txt $NS/NOTICE.txt.sig $NS/NOTICE.txt.mldsa; $OTR/auto-update.sh check-notice
ok "notice: asked again only after 3 hours (what is gone from GitHub is kept until then)" '[ "$(nrun id)" = sec-2 ]'
notice_now
ok "notice: no file on GitHub at one check: the notice stays" '[ -e $OTR_LIB/notice.txt ]'
notice_now
ok "notice: taken off GitHub (no file there), the device drops it" '[ ! -e /run/openthinrdp-notice ] && [ ! -e $OTR_LIB/notice.txt ]'
# the band of the sign-in screen: unmanaged has the button, managed only says so; closed once, closed until the next start
mknotice -i sec-3 -f 0.5.1 -t "Third notice."; notice_now; rm -f /tmp/nb.ev $OTR_KRUN/openthinrdp-update-now $OTR_KRUN/notice-closed
ok "kiosk: the band of a notice for an unmanaged device has Update now and Not now, with the text" '( kload; L_NOTICE_T=Notice; L_NOTICE_UPDATE=Now; L_NOTICE_LATER=Later; L_NOTICE_MANAGED=Admin; L_CLOSE=Close; notice_band_args &&
  [ "$NB_ID" = sec-3 ] && [[ "${NB_ARGS[*]}" == *"--button=Now:1"* ]] && [[ "${NB_ARGS[*]}" == *"--button=Later:0"* ]] && [[ "${NB_ARGS[*]}" == *"Third notice."* ]] )'
printf '# the central settings of the folder\n' > $OTR_LIB/central-common.conf; notice_now
ok "kiosk: the band of a managed device has Close only, and says the administrator updates it" '( kload; L_NOTICE_T=Notice; L_NOTICE_UPDATE=Now; L_NOTICE_LATER=Later; L_NOTICE_MANAGED=Admin; L_CLOSE=Close; notice_band_args &&
  [[ "${NB_ARGS[*]}" != *"Now:1"* ]] && [[ "${NB_ARGS[*]}" == *"Admin"* ]] )'
( kload; ev(){ echo "$*" >> /tmp/nb.ev; }; ui(){ return 1; }; L_NOTICE_T=N; L_NOTICE_UPDATE=U; L_NOTICE_LATER=L; L_NOTICE_MANAGED=A; L_CLOSE=C; notice_band_args; notice_band_run )
ok "kiosk: a managed device pressing the only button asks nothing of auto-update.sh" '[ ! -e $OTR_KRUN/openthinrdp-update-now ] && [ "$(cat $OTR_KRUN/notice-closed)" = sec-3 ]'
rm -f $OTR_LIB/central-common.conf $OTR_KRUN/notice-closed; notice_now
( kload; ev(){ echo "$*" >> /tmp/nb.ev; }; ui(){ return 1; }; L_NOTICE_T=N; L_NOTICE_UPDATE=U; L_NOTICE_LATER=L; L_NOTICE_MANAGED=A; L_CLOSE=C; notice_band_args; notice_band_run )
ok "kiosk: Update now on the band asks auto-update.sh to check at once (the file of the kiosk) and closes the band for this start" '[ "$(cat $OTR_KRUN/openthinrdp-update-now)" = sec-3 ] &&
  [ "$(cat $OTR_KRUN/notice-closed)" = sec-3 ] && grep -q "from the security notice sec-3" /tmp/nb.ev && ( kload; ! notice_band_args )'
rm -f $OTR_KRUN/notice-closed
( kload; ev(){ :; }; rm -f $OTR_KRUN/openthinrdp-update-now; ui(){ return 0; }; L_NOTICE_T=N; L_NOTICE_UPDATE=U; L_NOTICE_LATER=L; L_NOTICE_MANAGED=A; L_CLOSE=C; notice_band_args; notice_band_run )
ok "kiosk: Not now closes the band for this start, nothing is asked of auto-update.sh" '[ ! -e $OTR_KRUN/openthinrdp-update-now ] && [ "$(cat $OTR_KRUN/notice-closed)" = sec-3 ]'
rm -f $OTR_KRUN/notice-closed /tmp/nb.ev
# "Update now" is taken by the next check of GitHub as "now": the 3 hours do not hold it back
echo sec-3 > $OTR_KRUN/openthinrdp-update-now; chown "$OTR_KIOSK_USER" $OTR_KRUN/openthinrdp-update-now 2>/dev/null
rm -f $OTR/keys/openthinrdp-release-mldsa.pem $OTR_LIB/pq-required.github
mkrel 0.5.5 p@example.invalid /tmp/otr-release; echo "latest stable" > $NU/github-checked; nclean
$OTR/auto-update.sh check-github
ok "update now from the band: the check of GitHub goes ahead although it asked less than 3 hours ago, and the file is used up" 'grep -q "^found 0.5.5 (github): install started" $NU/status && [ ! -e $OTR_KRUN/openthinrdp-update-now ]'
nclean
kill $NP 2>/dev/null; wait $NP 2>/dev/null; unset OTR_UPDATE_NOTICE_URL
rm -f $OTR/keys/openthinrdp-release-mldsa.pem $OTR_LIB/pq-required.notice $OTR_LIB/pq-required.github $OTR_LIB/notice.txt /run/openthinrdp-notice

# --- security=yes: installs without the question although it is a major update, on a device without a management folder
echo 0.1.0 > $OTR/VERSION; rm -rf /tmp/otr-release /run/openthinrdp-update-offer; nclean; : > $OTR_EVENTS
secrel(){ release "$1" p@example.invalid /tmp/otr-release "$1"; echo "security=yes" >> /tmp/otr-release/LATEST.txt; gpg -q --batch --yes --local-user p@example.invalid --armor --detach-sign -o /tmp/otr-release/LATEST.txt.sig /tmp/otr-release/LATEST.txt; }
secrel 0.2.0; notice_github_check
ok "security=yes in the signed LATEST.txt: a major release installs by itself on a device without a management folder, said in the events, no question" 'grep -q "^found 0.2.0 (github): install started" $NU/status &&
  [ ! -f /run/openthinrdp-update-offer ] && grep -q "0.2.0: a security update, installed without the question although it is a major update" $OTR_EVENTS'
nclean; release 0.2.0 p@example.invalid /tmp/otr-release 0.2.0; notice_github_check
ok "without security=yes the same major release is only offered on the device" 'grep -q "asked on the device at the sign-in, major update" $NU/status && [ -f /run/openthinrdp-update-offer ]'
nclean; rm -f /run/openthinrdp-update-offer; printf '# the central settings of the folder\n' > $OTR_LIB/central-common.conf; secrel 0.2.0; notice_github_check
ok "security=yes on a device with a management folder: a major update still waits for the manager" 'grep -q "major update (0.2.0), installed once it is released from the manager" $NU/status'
rm -f $OTR_LIB/central-common.conf; nclean

# --- C: a live stick that keeps nothing cannot update: the line for the person, from the index alone
echo 0.1.0 > $OTR/VERSION; release 0.9.0 p@example.invalid /tmp/otr-release; mkdir -p /run/live/medium; rm -f /run/openthinrdp-live-old; notice_github_check
ok "live stick that keeps nothing: a newer release on GitHub is not downloaded, the old and the new version are written for the sign-in screen" 'grep -q "^SKIPPED: a live system that keeps nothing" $NU/status &&
  [ "$(cat /run/openthinrdp-live-old)" = "0.1.0 0.9.0" ] && ! ls $NU/openthinrdp-update-*.tar.gz >/dev/null 2>&1 && [ ! -d $NU/pkg-0.9.0 ]'
rm -f /run/openthinrdp-live-old; release 0.1.0 p@example.invalid /tmp/otr-release; notice_github_check
ok "live stick: with no newer release there is no line" '[ ! -e /run/openthinrdp-live-old ]'
release 0.9.0 x@example.invalid /tmp/otr-release; notice_github_check
ok "live stick: an index that does not verify gives no line either" '[ ! -e /run/openthinrdp-live-old ] && grep -q "^IGNORED: invalid signature" $NU/status'
rm -rf /run/live /tmp/otr-release
ok "the line for a live stick says the two versions and the Assistant, in every language" '( for l in en it de fr es nl zh; do t=$(sed -n "s/^LIVE_OLD = //p" $OTR/lang/$l.txt); [[ $t == *%s*%s* ]] &&
  [[ $t == *"OpenThinRDP Assistant"* ]] || exit 1; done )'

# put back
echo "$NV" > $OTR/VERSION; nclean; rm -f $NU/notice-checked $NU/bad-notice /run/openthinrdp-update-offer
cp -p $NT/real-mldsa.keep $OTR/keys/openthinrdp-release-mldsa.pem
[ -f $NT/cc.keep ] && mv $NT/cc.keep $OTR_LIB/central-common.conf
if [ -f $NT/sdrun.keep ]; then cp -p $NT/sdrun.keep /usr/local/bin/systemd-run; else rm -f /usr/local/bin/systemd-run; fi
cp -a $NT/conf.keep "$OTR_CONF" 2>/dev/null || : > "$OTR_CONF"; : > $OTR_EVENTS; rm -rf "${NT:?}"
