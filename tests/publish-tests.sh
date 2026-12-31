# Tests of the image package list, and the update package as make-update.sh builds it. Sourced by run-tests.sh (ok, $OTR).
release_keys
pq_keys
PL=/src/image/packages.list
ok "the image: lspci and lsusb for the hardware test and the diagnostics" 'pkg_list amd64 $PL | grep -qx pciutils &&
  pkg_list arm64 $PL | grep -qx usbutils'
ok "UPDATE_GITHUB must be owner/repository" 'refused x "UPDATE_GITHUB=not a repo"'
# make-update.sh without -k: the package and LATEST.txt for the manager to sign (vault), never published unsigned
rm -rf /tmp/mu
cp -a /src /tmp/mu
rm -rf /tmp/mu/out
ok "make-update without -k: LATEST.txt to sign in the manager, no signature" \
  '/tmp/mu/management/publish/make-update.sh -v 9.0.1 >/tmp/mu.log 2>&1 &&
  grep -q "NOT signed yet" /tmp/mu.log && grep -qx "version=9.0.1" /tmp/mu/out/update-9.0.1/LATEST.txt &&
    [ -f /tmp/mu/out/update-9.0.1/openthinrdp-update-9.0.1.tar.gz ] &&
  [ ! -e /tmp/mu/out/update-9.0.1/LATEST.txt.sig ]'
mkdir -p /tmp/mu-site
printf 'WEB_BUTTON=app\r\n' >/tmp/mu-site/site.conf
ok "make-update -s: the files of the site get Unix line endings, also with some of them not there" \
  '/tmp/mu/management/publish/make-update.sh -v 9.0.7 -s /tmp/mu-site >/tmp/mu.log 2>&1 &&
  [ "$(tar -xzOf /tmp/mu/out/update-9.0.7/openthinrdp-update-9.0.7.tar.gz ./site/site.conf | od -c | grep -c '\
'"\\\\r")" = 0 ] &&
  [ "$(tar -xzOf /tmp/mu/out/update-9.0.7/openthinrdp-update-9.0.7.tar.gz ./site/site.conf)" = WEB_BUTTON=app ]'
ok "make-update without -k does not publish into a management folder" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.2 -o /tmp/mu-share 2>&1); [ $? = 2 ] && echo "$O" |
  grep -q "^-o needs -k" && [ ! -e /tmp/mu-share/updates ]'
# with -k and -o: the index signed, the index of the version, pinned packages kept
mkdir -p /tmp/mu-share/updates /tmp/mu-share/config
printf 'UPDATE_TO=9.0.1\n' >/tmp/mu-share/config/thinclient-a.conf
for p in 8.0.0:4 9.0.1:3 9.0.0:2 9.0.2:1;
  do touch -d "-${p#*:} days" "/tmp/mu-share/updates/openthinrdp-update-${p%:*}.tar.gz"; done
mkdir -p /tmp/mu-share/updates/versions
touch /tmp/mu-share/updates/versions/{8.0.0,9.0.1}.txt{,.sig,.mldsa}
/tmp/mu/management/publish/make-update.sh -v 9.0.3 -k p@example.invalid -o /tmp/mu-share >/tmp/mu.log 2>&1
ok "make-update -k: the index signed, with the package and nothing else to install" \
  'grep -qx "sha256=$(sha256sum </tmp/mu-share/updates/openthinrdp-update-9.0.3.tar.gz | cut -c1-64)" '\
'/tmp/mu-share/updates/LATEST.txt &&
  none "^manager" /tmp/mu-share/updates/LATEST.txt &&
    sqv --keyring $OTR/keys/openthinrdp-release.asc /tmp/mu-share/updates/LATEST.txt.sig '\
'/tmp/mu-share/updates/LATEST.txt >/dev/null 2>&1'
ok "make-update -o: the index of the version in updates/versions" \
  'cmp -s /tmp/mu-share/updates/LATEST.txt /tmp/mu-share/updates/versions/9.0.3.txt &&
  cmp -s /tmp/mu-share/updates/LATEST.txt.sig /tmp/mu-share/updates/versions/9.0.3.txt.sig'
ok "make-update -o: the last 3 packages and the ones devices are set to are kept" \
  '[ ! -e /tmp/mu-share/updates/openthinrdp-update-8.0.0.tar.gz ] &&
  [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.1.tar.gz ] &&
    [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.3.tar.gz ] &&
[ -e /tmp/mu-share/updates/openthinrdp-update-9.0.2.tar.gz ] &&
  [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.0.tar.gz ]'
ok "make-update -o: the index of a version goes with its package, that of a package kept stays" \
  'exits 2 ls /tmp/mu-share/updates/versions/8.0.0.txt 2>/dev/null &&
  [ $(ls /tmp/mu-share/updates/versions/9.0.1.txt* | wc -l) = 3 ]'
# a settings file that cannot be read: not by root, so keep_three alone, as another account
KT=$(mktemp -d)
mkdir -p "$KT/updates" "$KT/config"
for n in 1 2 3 4 5; do touch -d "-$((6 - n)) days" "$KT/updates/openthinrdp-update-0.5.$n.tar.gz"; done
echo UPDATE_TO=0.5.1 >$KT/config/pilot.conf
chmod 000 "$KT/config/pilot.conf"
chmod 755 "$KT" "$KT/config"
chown -R nobody "$KT/updates"
KF=$(fn /tmp/mu/management/publish/make-update.sh keep_three)
KO=$(runuser -u nobody -- bash -c "set -euo pipefail; DEST=$KT; $KF; keep_three" 2>/dev/null)
ok "make-update -o: a settings file that cannot be read: no old package removed, said" \
  '[ $(ls $KT/updates | wc -l) = 5 ] && grep -q "no old package removed" <<<"$KO"'
rm -rf "$KT"
# a folder named that is not there is an error, never "without it" nor a folder of its own
mkdir -p /tmp/mu-empty
for a in "-s /tmp/mu-nowhere" "-d /tmp/mu-nowhere" "-k p@example.invalid -o /tmp/mu-nowhere" "-s /tmp/mu-empty" \
  "-f stray"; do
  ok "make-update $a: refused, nothing made" 'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.8 $a 2>&1); \
    [ $? = 2 ] && [ ! -e /tmp/mu-nowhere ] && [ ! -e /tmp/mu/out/update-9.0.8/LATEST.txt ]'
done
mkdir -p /tmp/mu/rootfs/opt/openthinrdp/otr/__pycache__
touch /tmp/mu/rootfs/opt/openthinrdp/otr/__pycache__/x.pyc
ok "make-update: no bytecode of the build machine in the package" \
  '/tmp/mu/management/publish/make-update.sh -v 9.0.9 >/tmp/mu.log 2>&1 &&
  lacks "$(tar -tzf /tmp/mu/out/update-9.0.9/openthinrdp-update-9.0.9.tar.gz)" __pycache__'
cp /tmp/mu/CHANGELOG.md /tmp/mu.changelog
echo "## Unreleased" >/tmp/mu/CHANGELOG.md
ok "make-update: a CHANGELOG without a dated entry stops it (the date of the files would be today's)" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.10 2>&1); [ $? != 0 ] && grep -q "no dated entry" <<<"$O"'
cp /tmp/mu.changelog /tmp/mu/CHANGELOG.md
mv /tmp/mu/MAJOR /tmp/mu.major && mkdir /tmp/mu/MAJOR
ok "make-update: MAJOR that cannot be read stops it (an index without it lets every device cross the major)" \
  'exits 4 /tmp/mu/management/publish/make-update.sh -v 9.0.11 >/tmp/mu.log 2>&1'
rmdir /tmp/mu/MAJOR && mv /tmp/mu.major /tmp/mu/MAJOR
mkdir -p /tmp/mu-bin && printf '#!/bin/sh\ncase $1 in */config) exit 1 ;; esac\nexec /usr/bin/find "$@"\n' \
  >/tmp/mu-bin/find && chmod 755 /tmp/mu-bin/find
touch -d "-9 days" /tmp/mu-share/updates/openthinrdp-update-8.1.0.tar.gz
PATH=/tmp/mu-bin:$PATH /tmp/mu/management/publish/make-update.sh -v 9.0.3 -k p@example.invalid -o /tmp/mu-share \
  >/tmp/mu.log 2>&1
ok "make-update -o: the settings of the folder not read: no old package removed, said" \
  '[ -e /tmp/mu-share/updates/openthinrdp-update-8.1.0.tar.gz ] && grep -q "no old package removed" /tmp/mu.log'
# -q: the post-quantum signature too (sign-mldsa.sh)
/tmp/mu/management/publish/make-update.sh -v 9.0.4 -k p@example.invalid -q "$PQ/project.key" -o /tmp/mu-share \
  >/tmp/mu.log 2>&1
ok "make-update -q: LATEST.txt.mldsa next to the index, in updates and updates/versions, good for the key" \
  'pq_verify /tmp/mu-share/updates/LATEST.txt /tmp/mu-share/updates/LATEST.txt.mldsa $PQ/project.pem &&
  cmp -s /tmp/mu-share/updates/LATEST.txt.mldsa /tmp/mu-share/updates/versions/9.0.4.txt.mldsa &&
    grep -qx version=9.0.4 /tmp/mu-share/updates/LATEST.txt'
/tmp/mu/management/publish/make-update.sh -v 9.0.5 -k p@example.invalid -o /tmp/mu-share >/tmp/mu.log 2>&1
ok "make-update without -q: no .mldsa of before left next to the new index" \
  '[ ! -e /tmp/mu-share/updates/LATEST.txt.mldsa ] && [ ! -e /tmp/mu-share/updates/versions/9.0.5.txt.mldsa ] &&
  grep -qx version=9.0.5 /tmp/mu-share/updates/LATEST.txt'
ok "make-update -q without -k refused (the manager signs with both keys of its vault)" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.6 -q $PQ/project.key 2>&1); [ $? = 2 ] && echo "$O" |
  grep -q "^-q needs -k"'
mkdir -p /tmp/pq-bad
printf '#!/bin/bash\n[[ " $* " == *" -verify "* ]] && exit 1\nexec /usr/bin/openssl "$@"\n' >/tmp/pq-bad/openssl
chmod 755 /tmp/pq-bad/openssl
ok "sign-mldsa.sh: a signature it cannot check is not written" 'echo x >$PQ/v &&
  O=$(PATH=/tmp/pq-bad:$PATH bash /src/management/publish/sign-mldsa.sh $PQ/site.key $PQ/v 2>&1); [ $? = 1 ] &&
  [ ! -e $PQ/v.mldsa ] && [ ! -e $PQ/v.mldsa.new ]'
ok "mldsa_verify: a file of another format is not a signature" 'echo x >$PQ/h &&
  bash /src/management/publish/sign-mldsa.sh $PQ/site.key $PQ/h >/dev/null &&
  (. /src/management/publish/mldsa.sh; mldsa_verify $PQ/site.pem $PQ/h $PQ/h.mldsa &&
    sed -i "1s/.*/OTR-MLDSA65 2/" $PQ/h.mldsa && exits 1 mldsa_verify $PQ/site.pem $PQ/h $PQ/h.mldsa)'
rm -rf /tmp/pq-bad
ok "sign-mldsa.sh: a key other than the one the devices have is refused, nothing written" 'echo x > $PQ/n &&
  O=$(bash /src/management/publish/sign-mldsa.sh $PQ/site.key $PQ/n $PQ/project.pem 2>&1); [ $? = 1 ] && echo "$O" |
    grep -q "devices would refuse" && [ -s $PQ/site.key ] && [ ! -e $PQ/n.mldsa ] &&
  bash /src/management/publish/sign-mldsa.sh $PQ/project.key $PQ/n $PQ/project.pem >/dev/null &&
    pq_verify $PQ/n $PQ/n.mldsa $PQ/project.pem'
ok "make-mldsa-key.sh: a key pair that signs and verifies, the private half readable by its owner only" \
  '( D=$(mktemp -d)/k; bash /src/management/publish/make-mldsa-key.sh $D >/dev/null &&
  [ "$(stat -c %a $D/mldsa-private.pem)" = 600 ] && pq_fingerprint $D/mldsa-public.pem >/dev/null && echo y > $D/m &&
  bash /src/management/publish/sign-mldsa.sh $D/mldsa-private.pem $D/m $D/mldsa-public.pem >/dev/null &&
    pq_verify $D/m $D/m.mldsa $D/mldsa-public.pem &&
  exits 1 bash /src/management/publish/make-mldsa-key.sh $D >/dev/null 2>&1; r=$?; rm -rf ${D%/k}; exit $r )'
rm -rf "${PQ:?}"
# -f: the FreeRDP builds of every architecture, each in debs/<arch>/ (stand-in packages)
FC=$(
  . /tmp/mu/image/freerdp/freerdp.conf
  echo "$FREERDP_COMMIT"
)
mkdir -p "/tmp/mu/out/freerdp/$FC"
darch 9 amd64 "/tmp/mu/out/freerdp/$FC/freerdp3-x11_9_amd64.deb"
(cd "/tmp/mu/out/freerdp/$FC" && sha256sum *.deb >SHA256SUMS)
stamp() ( . /tmp/mu/image/common.sh && freerdp_stamp /tmp/mu/image/freerdp )
echo older >/tmp/mu/out/freerdp/$FC/BUILT-FROM
ok "make-update -f refuses packages built from other sources than these" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.12 -f 2>&1); [ $? = 2 ] &&
  grep -q "not built from the sources of now" <<<"$O" && [ ! -e /tmp/mu/out/update-9.0.12 ]'
stamp >/tmp/mu/out/freerdp/$FC/BUILT-FROM
XV=$(. /tmp/mu/image/x11-tools/x11-tools.conf && echo "$X11T_VERSION")
mkdir -p "/tmp/mu/out/x11-tools/$XV"
darch 9 amd64 "/tmp/mu/out/x11-tools/$XV/openthinrdp-x11-tools_9_amd64.deb"
(cd "/tmp/mu/out/x11-tools/$XV" && sha256sum *.deb >SHA256SUMS)
ok "make-update: x11-tools built from another recipe are refused" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.13 2>&1); [ $? = 2 ] &&
  grep -q "x11-tools packages in .* are not built from the sources of now" <<<"$O"'
rm -rf /tmp/mu/out/x11-tools
ok "make-update -f without the .deb files of Debian is refused" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.14 -f 2>&1); [ $? = 2 ] &&
  grep -q "run image/offline-debs/build.sh" <<<"$O" && [ ! -e /tmp/mu/out/update-9.0.14 ]'
# offline ARCH: the folder image/offline-debs/build.sh makes, of the sources of now (a stand-in package)
offline() (
  . /tmp/mu/image/common.sh
  d=/tmp/mu/out/offline-debs/$1
  mkdir -p $d
  darch 1 "$1" "$d/otr-lib_1_$1.deb"
  : >$d/Packages
  (cd $d && sha256sum ./*.deb Packages >SHA256SUMS)
  offline_stamp /tmp/mu "$1" >$d/BUILT-FROM
)
offline amd64
/tmp/mu/management/publish/make-update.sh -v 9.0.4 -f >/tmp/mu.log 2>&1
ok "make-update -f without an arm64 build: amd64 in debs/amd64, arm64 devices keep theirs" \
  'grep -q "no arm64 FreeRDP packages" /tmp/mu.log &&
  [ "$(tar -tzf /tmp/mu/out/update-9.0.4/openthinrdp-update-9.0.4.tar.gz | grep "\.deb$" | tr "\n" " ")" = '\
'"./debs/amd64/freerdp3-x11_9_amd64.deb ./offline-debs/amd64/otr-lib_1_amd64.deb " ]'
mkdir -p "/tmp/mu/out/freerdp/$FC-arm64"
darch 9 arm64 "/tmp/mu/out/freerdp/$FC-arm64/freerdp3-x11_9_arm64.deb"
(cd "/tmp/mu/out/freerdp/$FC-arm64" && sha256sum *.deb >SHA256SUMS)
stamp >/tmp/mu/out/freerdp/$FC-arm64/BUILT-FROM
offline arm64
/tmp/mu/management/publish/make-update.sh -v 9.0.5 -f >/tmp/mu.log 2>&1
ok "make-update -f with the arm64 build too: both, each in its folder" \
  '[ "$(tar -tzf /tmp/mu/out/update-9.0.5/openthinrdp-update-9.0.5.tar.gz | grep "\.deb$" | sort | tr "\n" " ")" = '\
'"./debs/amd64/freerdp3-x11_9_amd64.deb ./debs/arm64/freerdp3-x11_9_arm64.deb '\
'./offline-debs/amd64/otr-lib_1_amd64.deb ./offline-debs/arm64/otr-lib_1_arm64.deb " ]'
echo broken >>/tmp/mu/out/freerdp/$FC-arm64/freerdp3-x11_9_arm64.deb
ok "make-update -f refuses an arm64 build that does not match its SHA256SUMS" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.6 -f 2>&1); [ $? = 2 ] && echo "$O" |
  grep -q "do not match their SHA256SUMS"'
cp "$OTR/keys/openthinrdp-release.asc" /tmp/mu/rootfs/opt/openthinrdp/keys/
ok "make-update: the project's key without its post-quantum one (-q) signs nothing" \
  'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.12 -k p@example.invalid 2>&1); [ $? = 2 ] &&
    grep -q "is needed too" <<<"$O" && [ ! -e /tmp/mu/out/update-9.0.12/LATEST.txt.sig ]'
rm -rf /tmp/mu /tmp/mu-share /tmp/mu.log
# the download both image builds use: a stand-in curl that gives the archive, a stand-in build-debs.sh that says it ran
F=$(mktemp -d)
mkdir -p "$F/bin" "$F/here/freerdp" "$F/pkg" "$F/root"
: >$F/build.conf
printf 'FREERDP_COMMIT=c1\nFREERDP_RELEASE_URL=http://x\n' >$F/here/freerdp/freerdp.conf
printf '#!/bin/sh\necho built $ARCH\n' >$F/here/freerdp/build-debs.sh
printf '#!/bin/sh\ncp %s/a.tar "$3"\n' "$F" >$F/bin/curl
chmod +x "$F/bin/curl" "$F/here/freerdp/build-debs.sh"
(cd "$F/pkg" && echo p >p.deb && sha256sum p.deb >SHA256SUMS && tar -cf ../a.tar p.deb SHA256SUMS)
(cd "$F" && sha256sum a.tar >here/freerdp/SHA256SUMS)
printf '%064d  a.tar\n' 0 >$F/here/freerdp/SHA256SUMS.arm64
fd() { (
  . /src/image/common.sh
  HERE=$F/here ROOT=$F/root SITE=$F
  PATH=$F/bin:$PATH freerdp_debs "$1"
); }
ok "the image: the FreeRDP archive of the release is taken when its sum holds, else the packages are built" \
  '[ "$(fd amd64 | grep -c built)" = 0 ] && [ -f $F/root/out/freerdp/c1/p.deb ] &&
  [ "$(fd arm64 2>/dev/null | tail -1)" = "built arm64" ] && [ ! -e $F/root/out/freerdp/c1-arm64.part ]'
echo FREERDP_OTR_REVISION=2 >>$F/here/freerdp/freerdp.conf
ok "the image: packages of another recipe are not taken as built, they are moved aside" \
  'fd amd64 | grep -q "another recipe" && [ -f $F/root/out/freerdp/c1.old/p.deb ] && lacks "$(fd amd64)" "another recipe"'
rm -rf "$F"
MKB=$(mktemp -d)
printf '#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -out ] && : > "$2"; shift; done\necho boom >&2\nexit 1\n' \
  >$MKB/openssl
chmod +x "$MKB/openssl"
ok "make-mldsa-key.sh: when OpenSSL fails no empty mldsa-private.pem is left, and its error is shown" \
  'PATH=$MKB:$PATH exits 2 bash /src/management/publish/make-mldsa-key.sh $MKB/k > $MKB/out 2>&1 &&
  [ ! -e $MKB/k/mldsa-private.pem ] && grep -q boom $MKB/out'
rm -rf "$MKB"
# the FreeRDP pins name the archive of the pinned commit (an archive of another commit would be downloaded, fail its
# checks and be built again, or a Raspberry Pi image would carry other packages than the PC image)
ok "the image: the FreeRDP archives named in SHA256SUMS and SHA256SUMS.arm64 are those of FREERDP_COMMIT" \
  '( . /src/image/freerdp/freerdp.conf; for f in /src/image/freerdp/SHA256SUMS /src/image/freerdp/SHA256SUMS.arm64; do
  [ ! -s $f ] || grep -q "openthinrdp-freerdp-${FREERDP_COMMIT:0:9}" $f || exit 1; done;
    [ -s /src/image/freerdp/SHA256SUMS ] )'
ok "the image: the colours of the site are checked (#rrggbb), a wrong one stops the build naming the key" '( B=/src;
  S=/tmp/sc-site; mkdir -p $S; . /src/image/common.sh;
  printf "BG_TOP=#0a1b2c\nBG_BOTTOM=#ffffff\n" > $S/site.conf; site_colors &&
    printf "BG_TOP=red\nBG_BOTTOM=#ffffff\n" > $S/site.conf && exits 1 site_colors 2>/tmp/sc.err &&
    grep -q "BG_TOP in site.conf must be" /tmp/sc.err &&
  printf "BG_TOP=#0a1b2c\nBG_BOTTOM=#12345\n" > $S/site.conf && exits 1 site_colors 2>/tmp/sc.err &&
    grep -q "BG_BOTTOM" /tmp/sc.err )'
ok "the image: site_copy says each file it copies and that there is none; freerdp_copy fails on a missing package" \
  '( . /src/image/common.sh; d=/tmp/sc-d; rm -rf $d; mkdir -p $d/in $d/out; touch $d/in/a.crt $d/in/b.crt;
  [ "$(site_copy $d/in "*.crt" $d/out | grep -c "^site: ")" = 2 ] && [ -f $d/out/b.crt ] &&
    site_copy $d/in "*.deb" $d/out | grep -q "^site: no \*.deb" &&
  for p in $FREERDP_REQUIRED; do touch $d/in/${p}_1_amd64.deb; done && touch $d/in/tpm2-openssl_1_amd64.deb &&
  freerdp_copy $d/in $d/out 2>/dev/null && [ -f $d/out/tpm2-openssl_1_amd64.deb ] &&
    [ -f $d/out/freerdp-x11_1_amd64.deb ] && rm $d/in/libwinpr3-3_1_amd64.deb &&
    exits 1 freerdp_copy $d/in $d/out 2>/tmp/sc.err >/dev/null && grep -q "libwinpr3-3 is missing" /tmp/sc.err )'
