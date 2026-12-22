# Tests of the image package list, and the update package as make-update.sh builds it. Sourced by run-tests.sh (ok, $OTR
# and what the parts before set up), in its order.
# live-build at its pinned version with its patch, for real: the package checked by its SHA-256, the patch applied
ok "the image: live-build at its pinned version, live-build.patch applies to it" 'bash /src/image/lb/live-build.sh >/tmp/lbv.log 2>&1 &&
  grep -q -- "-append_partition 2 0xef binary/boot/grub/efi.img" /usr/lib/live/build/binary_iso && grep -q "firmware-b43.*installer" /usr/lib/live/build/chroot_firmware'
# the hook, run on a binary tree as live-build runs it (in binary/): the list goes, what was in it is said and kept; the
# checks of inside.sh, run on the same tree: they fail when the hook did not run or the list is still there
rm -rf /tmp/bin-h; mkdir -p /tmp/bin-h/live && printf "firmware-x\n" > /tmp/bin-h/live/filesystem.packages-remove
KC=$(grep -E '^\[ (-e \$OTR_DROPPED|! -e binary/live/filesystem.packages-remove)' /src/image/lb/inside.sh)
kcheck(){ ( cd /tmp/bin-h && OTR_DROPPED=/tmp/bin-h.dropped; eval "$KC" ) >/dev/null 2>&1; }
rm -f /tmp/bin-h.dropped
ok "the image: the check of the build fails when the hook did not run (the list is still there)" '[ "$(echo "$KC" | wc -l)" = 2 ] && ! kcheck'
ok "the image: the installer removes no package from the disk, the hook keeps what it dropped and the build checks it" '( cd /tmp/bin-h && OTR_DROPPED=/tmp/bin-h.dropped sh /src/image/lb/keep-packages.hook.binary ) >/tmp/bin-h.out &&
  [ ! -e /tmp/bin-h/live/filesystem.packages-remove ] && grep -q firmware-x /tmp/bin-h.out && grep -qx firmware-x /tmp/bin-h.dropped && kcheck &&
  grep -q "keep-packages.hook.binary config/hooks/normal/" /src/image/lb/inside.sh'
ok "the image: a list put back after the hook fails the check" 'printf "firmware-y\n" > /tmp/bin-h/live/filesystem.packages-remove; ! kcheck; rm -f /tmp/bin-h/live/filesystem.packages-remove'
ok "the image: lspci and lsusb for the hardware test and the diagnostics" 'pkg_list amd64 $PL | grep -qx pciutils && pkg_list arm64 $PL | grep -qx usbutils'
ok "UPDATE_GITHUB must be owner/repository" '! check x "UPDATE_GITHUB=not a repo"'
ok "the manager carries the same project key as the devices" '[ ! -f /src/management/windows/openthinrdp-release.asc ] || cmp -s /src/management/windows/openthinrdp-release.asc /src/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc'
# make-update.sh without -k: the package and LATEST.txt for the manager to sign (vault), never published unsigned
rm -rf /tmp/mu; cp -a /src /tmp/mu; rm -rf /tmp/mu/out
# the manager as build-release.ps1 leaves it (-m): a stand-in of each part
mgr(){ local d=/tmp/mgr-$1; mkdir -p $d/lang $d/commands; echo core > $d/OpenThinRDP-Manager.core; echo MZ > $d/OpenThinRDP-Manager.exe; cp $d/OpenThinRDP-Manager.exe $d/OpenThinRDP-Manager.launcher; echo stub > $d/OpenThinRDP-Manager.ps1; echo '@{}' > $d/lang/en.psd1; echo x > $d/commands/health-probe.ps1; echo "$1" > $d/VERSION; echo $d; }
ok "make-update without -k: LATEST.txt to sign in the manager, no signature" '/tmp/mu/management/publish/make-update.sh -v 9.0.1 -m "$(mgr 9.0.1)" >/tmp/mu.log 2>&1 &&
  grep -q "NOT signed yet" /tmp/mu.log && grep -qx "version=9.0.1" /tmp/mu/out/update-9.0.1/LATEST.txt && [ -f /tmp/mu/out/update-9.0.1/openthinrdp-update-9.0.1.tar.gz ] &&
  [ ! -e /tmp/mu/out/update-9.0.1/LATEST.txt.sig ]'
ok "make-update without -k does not publish into a management folder" 'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.2 -m "$(mgr 9.0.2)" -o /tmp/mu-share 2>&1); [ $? = 2 ] && echo "$O" | grep -q "^-o needs -k" && [ ! -e /tmp/mu-share/updates ]'
# with -k and -o: the manager of the same version in the release, the index of the version, pinned packages kept
mkdir -p /tmp/mu-share/updates /tmp/mu-share/config; printf 'UPDATE_TO=9.0.1\n' > /tmp/mu-share/config/thinclient-a.conf
for p in 8.0.0:4 9.0.1:3 9.0.0:2 9.0.2:1; do touch -d "-${p#*:} days" /tmp/mu-share/updates/openthinrdp-update-${p%:*}.tar.gz; done
/tmp/mu/management/publish/make-update.sh -v 9.0.3 -m "$(mgr 9.0.3)" -k p@example.invalid -o /tmp/mu-share >/tmp/mu.log 2>&1
MZ=/tmp/mu/out/update-9.0.3/openthinrdp-manager-9.0.3.zip
ok "make-update: the manager zip, named and hashed in the signed LATEST.txt" 'grep -qx "manager=openthinrdp-manager-9.0.3.zip" /tmp/mu-share/updates/LATEST.txt &&
  grep -qx "manager_sha256=$(sha256sum < $MZ | cut -c1-64)" /tmp/mu-share/updates/LATEST.txt &&
  sqv --keyring $OTR/keys/openthinrdp-release.asc /tmp/mu-share/updates/LATEST.txt.sig /tmp/mu-share/updates/LATEST.txt >/dev/null 2>&1'
ok "make-update: the zip has the manager as released, MANIFEST.txt signed, the launcher in the zip but not in MANIFEST.txt" 'python3 -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); n=z.namelist(); m=z.read(\"MANIFEST.txt\").decode(); sys.exit(not (\"OpenThinRDP-Manager.core\" in n and \"OpenThinRDP-Manager.exe\" in n and \"MANIFEST.txt.sig\" in n and \"lang/en.psd1\" in m and \"commands/health-probe.ps1\" in m and \".exe\" not in m and z.read(\"VERSION\").strip()==b\"9.0.3\"))" $MZ'
ok "make-update -o: the index of the version in updates/versions" 'cmp -s /tmp/mu-share/updates/LATEST.txt /tmp/mu-share/updates/versions/9.0.3.txt && cmp -s /tmp/mu-share/updates/LATEST.txt.sig /tmp/mu-share/updates/versions/9.0.3.txt.sig'
ok "make-update -o: the last 3 packages and the ones devices are set to are kept" '[ ! -e /tmp/mu-share/updates/openthinrdp-update-8.0.0.tar.gz ] &&
  [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.1.tar.gz ] && [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.3.tar.gz ] &&
[ -e /tmp/mu-share/updates/openthinrdp-update-9.0.2.tar.gz ] && [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.0.tar.gz ]'
# -q: the post-quantum signature too (sign-mldsa.sh)
/tmp/mu/management/publish/make-update.sh -v 9.0.4 -k p@example.invalid -q $PQ/project.key -o /tmp/mu-share >/tmp/mu.log 2>&1
ok "make-update -q: LATEST.txt.mldsa next to the index, in updates and updates/versions, good for the key" 'pq_verify /tmp/mu-share/updates/LATEST.txt /tmp/mu-share/updates/LATEST.txt.mldsa $PQ/project.pem &&
  cmp -s /tmp/mu-share/updates/LATEST.txt.mldsa /tmp/mu-share/updates/versions/9.0.4.txt.mldsa && grep -qx version=9.0.4 /tmp/mu-share/updates/LATEST.txt'
/tmp/mu/management/publish/make-update.sh -v 9.0.5 -k p@example.invalid -o /tmp/mu-share >/tmp/mu.log 2>&1
ok "make-update without -q: no .mldsa of before left next to the new index" '[ ! -e /tmp/mu-share/updates/LATEST.txt.mldsa ] && [ ! -e /tmp/mu-share/updates/versions/9.0.5.txt.mldsa ] && grep -qx version=9.0.5 /tmp/mu-share/updates/LATEST.txt'
ok "make-update -q without -k refused (the manager signs with both keys of its vault)" 'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.6 -q $PQ/project.key 2>&1); [ $? = 2 ] && echo "$O" | grep -q "^-q needs -k"'
ok "sign-mldsa.sh: a key other than the one the devices have is refused, nothing written" 'echo x > $PQ/n &&
  O=$(bash /src/management/publish/sign-mldsa.sh $PQ/site.key $PQ/n $PQ/project.pem 2>&1); [ $? = 1 ] && echo "$O" | grep -q "devices would refuse" && [ -s $PQ/site.key ] && [ ! -e $PQ/n.mldsa ] &&
  bash /src/management/publish/sign-mldsa.sh $PQ/project.key $PQ/n $PQ/project.pem >/dev/null && pq_verify $PQ/n $PQ/n.mldsa $PQ/project.pem'
ok "make-mldsa-key.sh: a key pair that signs and verifies, the private half readable by its owner only" '( D=$(mktemp -d)/k; bash /src/management/publish/make-mldsa-key.sh $D >/dev/null &&
  [ "$(stat -c %a $D/mldsa-private.pem)" = 600 ] && pq_key_ok $D/mldsa-public.pem && echo y > $D/m &&
  bash /src/management/publish/sign-mldsa.sh $D/mldsa-private.pem $D/m $D/mldsa-public.pem >/dev/null && pq_verify $D/m $D/m.mldsa $D/mldsa-public.pem &&
  ! bash /src/management/publish/make-mldsa-key.sh $D >/dev/null 2>&1; r=$?; rm -rf ${D%/k}; exit $r )'
rm -rf $PQ
# -f: the FreeRDP builds of every architecture, each in debs/<arch>/ (stand-in packages)
FC=$(. /tmp/mu/image/freerdp/freerdp.conf; echo $FREERDP_COMMIT)
mkdir -p /tmp/mu/out/freerdp/$FC; darch 9 amd64 /tmp/mu/out/freerdp/$FC/freerdp3-x11_9_amd64.deb; (cd /tmp/mu/out/freerdp/$FC && sha256sum *.deb > SHA256SUMS)
/tmp/mu/management/publish/make-update.sh -v 9.0.4 -m "$(mgr 9.0.4)" -f >/tmp/mu.log 2>&1
ok "make-update -f without an arm64 build: amd64 in debs/amd64, arm64 devices keep theirs" 'grep -q "no arm64 FreeRDP packages" /tmp/mu.log &&
  [ "$(tar -tzf /tmp/mu/out/update-9.0.4/openthinrdp-update-9.0.4.tar.gz | grep "\.deb$" | tr "\n" " ")" = "./debs/amd64/freerdp3-x11_9_amd64.deb " ]'
mkdir -p /tmp/mu/out/freerdp/$FC-arm64; darch 9 arm64 /tmp/mu/out/freerdp/$FC-arm64/freerdp3-x11_9_arm64.deb; (cd /tmp/mu/out/freerdp/$FC-arm64 && sha256sum *.deb > SHA256SUMS)
/tmp/mu/management/publish/make-update.sh -v 9.0.5 -m "$(mgr 9.0.5)" -f >/tmp/mu.log 2>&1
ok "make-update -f with the arm64 build too: both, each in its folder" '[ "$(tar -tzf /tmp/mu/out/update-9.0.5/openthinrdp-update-9.0.5.tar.gz | grep "\.deb$" | sort | tr "\n" " ")" = "./debs/amd64/freerdp3-x11_9_amd64.deb ./debs/arm64/freerdp3-x11_9_arm64.deb " ]'
echo broken >> /tmp/mu/out/freerdp/$FC-arm64/freerdp3-x11_9_arm64.deb
ok "make-update -f refuses an arm64 build that does not match its SHA256SUMS" 'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.6 -m "$(mgr 9.0.6)" -f 2>&1); [ $? = 2 ] && echo "$O" | grep -q "do not match their SHA256SUMS"'
# run on the copy (writable): a refusal is told from a build that failed for another reason by what it says and its status
mkdir -p /tmp/mgr-empty
ok "make-update -m with a folder without the manager as released is refused" 'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.7 -m /tmp/mgr-empty 2>&1); [ $? = 2 ] && echo "$O" | grep -q "^the manager as released is missing in /tmp/mgr-empty " && [ ! -e /tmp/mu/out/update-9.0.7 ]'
ok "make-update -m with the manager of another version is refused" 'O=$(/tmp/mu/management/publish/make-update.sh -v 9.0.8 -m "$(mgr 9.0.7)" 2>&1); [ $? = 2 ] && echo "$O" | grep -q "is not version 9.0.8" && [ ! -e /tmp/mu/out/update-9.0.8 ]'
rm -rf /tmp/mu /tmp/mu-share /tmp/mu.log /tmp/mgr-*
ok "make-update.sh reads the project key's fingerprint from the key file, none is written into the script" '! grep -qi "8552734B5C1B67D7C576F1AB79B23AE61CD4F6AF" /src/management/publish/make-update.sh'
# a failed key generation leaves no empty private key behind (a stand-in openssl that creates its output and fails)
MKB=$(mktemp -d); printf '#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -out ] && : > "$2"; shift; done\necho boom >&2\nexit 1\n' > $MKB/openssl; chmod +x $MKB/openssl
ok "make-mldsa-key.sh: when OpenSSL fails no empty mldsa-private.pem is left, and its error is shown" '! PATH=$MKB:$PATH bash /src/management/publish/make-mldsa-key.sh $MKB/k > $MKB/out 2>&1 &&
  [ ! -e $MKB/k/mldsa-private.pem ] && grep -q boom $MKB/out'
rm -rf $MKB
# the FreeRDP pins name the archive of the pinned commit (an archive of another commit would be downloaded, fail its
# checks and be built again, or a Raspberry Pi image would carry other packages than the PC image)
ok "the image: the FreeRDP archives named in SHA256SUMS and SHA256SUMS.arm64 are those of FREERDP_COMMIT" '( . /src/image/freerdp/freerdp.conf; for f in /src/image/freerdp/SHA256SUMS /src/image/freerdp/SHA256SUMS.arm64; do
  [ ! -s $f ] || grep -q "openthinrdp-freerdp-${FREERDP_COMMIT:0:9}" $f || exit 1; done; [ -s /src/image/freerdp/SHA256SUMS ] )'
ok "the image: the colours of the site are checked (#rrggbb), a wrong one stops the build naming the key" '( B=/src; S=/tmp/sc-site; mkdir -p $S; . /src/image/common.sh;
  printf "BG_TOP=#0a1b2c\nBG_BOTTOM=#ffffff\n" > $S/site.conf; site_colors && printf "BG_TOP=red\nBG_BOTTOM=#ffffff\n" > $S/site.conf && ! site_colors 2>/tmp/sc.err && grep -q "BG_TOP in site.conf must be" /tmp/sc.err &&
  printf "BG_TOP=#0a1b2c\nBG_BOTTOM=#12345\n" > $S/site.conf && ! site_colors 2>/tmp/sc.err && grep -q "BG_BOTTOM" /tmp/sc.err )'
ok "the image: site_copy says each file it copies and that there is none; freerdp_copy fails on a missing package" '( . /src/image/common.sh; d=/tmp/sc-d; rm -rf $d; mkdir -p $d/in $d/out; touch $d/in/a.crt $d/in/b.crt;
  [ "$(site_copy $d/in "*.crt" $d/out | grep -c "^site: ")" = 2 ] && [ -f $d/out/b.crt ] && site_copy $d/in "*.deb" $d/out | grep -q "^site: no \*.deb" &&
  for p in $FREERDP_REQUIRED; do touch $d/in/${p}_1_amd64.deb; done && touch $d/in/tpm2-openssl_1_amd64.deb &&
  [ "$(freerdp_copy $d/in $d/out 2>/dev/null)" = tpm2-openssl ] && rm $d/in/libwinpr3-3_1_amd64.deb && ! freerdp_copy $d/in $d/out 2>/tmp/sc.err >/dev/null && grep -q "libwinpr3-3 is missing" /tmp/sc.err )'
