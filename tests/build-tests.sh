# What guards a release: the check of the two squashfs of the ISO (image/check-firmware-split.sh) and the
# post-quantum signature of the release's LATEST.txt (management/publish/sign-release.sh, the workflow's). Sourced by
# run-tests.sh (ok).
BD=$(mktemp -d)
mkdir -p $BD/bin $BD/keys $BD/r $BD/gpg
chmod 700 $BD/gpg
# unsquashfs -l stood in for: FILE.squashfs lists what FILE.squashfs holds, one path per line; no file = it fails
printf '#!/bin/sh\n[ -f "$2" ] || { echo "Could not open $2" >&2; exit 1; }\nsed "s|^|squashfs-root/|" "$2"\n' \
  >$BD/bin/unsquashfs
chmod +x $BD/bin/unsquashfs
printf 'usr/lib/firmware/a.bin\nusr/lib/firmware/b.bin\n' >$BD/list
printf 'usr/bin/x\nusr/lib/firmware/regulatory.db\n' >$BD/sys
cp $BD/list $BD/fw
fwc() { (
  PATH=$BD/bin:$PATH
  . /src/image/check-firmware-split.sh
  fw_split_check $BD/list $BD/sys $BD/fw
) >$BD/out 2>&1; }
ok "ISO check: the system without the firmware files, the firmware squashfs with all of them: passes" 'fwc'
echo usr/lib/firmware/b.bin >>$BD/sys
ok "ISO check: a firmware file left in the system fails it, named" 'exits 1 fwc &&
  grep -q "firmware files still in .*/sys: usr/lib/firmware/b.bin" $BD/out'
printf 'usr/bin/x\n' >$BD/sys
echo usr/lib/firmware/a.bin >$BD/fw
ok "ISO check: a file missing from the firmware squashfs fails it, named" 'exits 1 fwc &&
  grep -q "lacks files: usr/lib/firmware/b.bin" $BD/out'
cp $BD/list $BD/fw
rm $BD/sys
ok "ISO check: a system squashfs that cannot be read fails it (not \"no firmware in it\")" 'exits 1 fwc &&
  grep -q "cannot be listed: Could not open" $BD/out'
: >$BD/sys
ok "ISO check: an empty list fails it" 'exits 1 fwc && grep -q "cannot be listed" $BD/out'
# the FreeRDP of an image: without ours it is not built
frp() { (
  OTR=$BD/frp
  eval "$(fn /src/image/chroot.sh freerdp)"
  freerdp
  echo built
); }
mkdir -p $BD/frp
printf '#!/bin/sh\necho "$*" >%s/asked; exit $FRP\n' $BD/frp >$BD/frp/run
chmod +x $BD/frp/run
ok "image: no image without the FreeRDP of OpenThinRDP" \
  '[ "$(FRP=0 frp)" = built ] && [ "$(cat $BD/frp/asked)" = "updates.packages freerdp" ] && o=$(FRP=1 exits 1 frp) &&
    [ "$o" = "" ]'
# the signature of a release, with keys of the test
(
  export GNUPGHOME=$BD/gpg
  gpg -q --batch --passphrase '' --quick-gen-key rel@example.invalid ed25519 sign never &&
    gpg -q --armor --export rel@example.invalid >$BD/keys/openthinrdp-release.asc
) 2>/dev/null
openssl genpkey -algorithm ML-DSA-65 -out $BD/pq.key 2>/dev/null
openssl pkey -in $BD/pq.key -pubout -out $BD/keys/openthinrdp-release-mldsa.pem 2>/dev/null
latest() {
  rm -f $BD/r/*
  printf 'version=%s\nfile=x.tar.gz\nsha256=0\n' $1 >$BD/r/LATEST.txt
  GNUPGHOME=$BD/gpg gpg -q --batch --armor --detach-sign -o $BD/r/LATEST.txt.sig $BD/r/LATEST.txt 2>/dev/null
}
sigrel() { SIGN_KEYS=$BD/keys bash /src/management/publish/sign-release.sh "$1" $BD/r $BD/pq.key >$BD/out 2>&1; }
latest 9.1.0
ok "release signature: LATEST.txt of the version of the tag, with the project's signature, gets the post-quantum one" \
  'sigrel v9.1.0 && pq_verify $BD/r/LATEST.txt $BD/r/LATEST.txt.mldsa $BD/keys/openthinrdp-release-mldsa.pem'
latest 9.0.0
ok "release signature: an older signed LATEST.txt attached to a newer release is not signed" 'exits 1 sigrel v9.1.0 &&
  grep -q "is of version 9.0.0: not signed" $BD/out && [ ! -e $BD/r/LATEST.txt.mldsa ]'
latest 9.1.0
echo "security=yes" >>$BD/r/LATEST.txt
ok "release signature: a LATEST.txt changed after its signature is not signed" 'exits 1 sigrel v9.1.0 &&
  grep -q "no good signature of the project key" $BD/out && [ ! -e $BD/r/LATEST.txt.mldsa ]'
latest 9.1.0
mv $BD/keys/openthinrdp-release-mldsa.pem $BD/pq.pem
ok "release signature: without the public key the devices have, there is nothing to compare with: not signed" \
  'exits 1 sigrel v9.1.0 && [ ! -e $BD/r/LATEST.txt.mldsa ]'
mv $BD/pq.pem $BD/keys/openthinrdp-release-mldsa.pem
# the source of a package of Debian, from an archive that is a folder
SRC=$BD/archive/pool/main/t/tool
mkdir -p $SRC $BD/unpack
echo changes >$SRC/tool_1.debian.tar.xz
printf 'Checksums-Sha256:\n %s 8 tool_1.debian.tar.xz\nFiles:\n' "$(sha256sum <$SRC/tool_1.debian.tar.xz |
  cut -d' ' -f1)" >$SRC/tool_1.dsc
fetch() (
  dpkg-source() { mkdir "$3" && cp tool_1.debian.tar.xz "$3"; }
  cd $BD/unpack && rm -rf ./* && . /src/image/debian-source.sh
  MIRROR=file://$BD/archive
  curl() { cp "${6#file://}" "$5" 2>/dev/null; } # curl -fsSL --retry 3 -o FILE ADDRESS
  debian_source tool 1 "$1"
) >$BD/out 2>&1
ok "Debian source: the version asked, by the sum of its .dsc, unpacked in a folder of its name" \
  'fetch "$(sha256sum <$SRC/tool_1.dsc | cut -d" " -f1)" && [ -s $BD/unpack/tool/tool_1.debian.tar.xz ]'
ok "Debian source: another sum stops the build, nothing is unpacked" 'exits 1 fetch 1234 &&
  grep -q "tool 1 not found with its SHA-256" $BD/out && [ ! -e $BD/unpack/tool ]'
# the workflow cannot run here (GitHub): source checks of what protects the key
W=/src/.github/workflows/release-pq-sign.yml
ok "release workflow: action by commit, image by digest, no network with the key mounted, signed by sign-release.sh" \
  'lacks "$(grep -E "uses: " $W)" -vE "uses: [^@]+@[0-9a-f]{40}( |$)" &&
  grep -q "FROM debian:trixie@sha256:[0-9a-f]\{64\}" $W &&
  [ "$(grep -c "docker run" $W)" = 1 ] && grep -q "docker run --rm --network none " $W &&
    grep -q "bash /src/management/publish/sign-release.sh \"\$TAG\" /w/r /w/k.pem" $W &&
  [ "$(grep -n "docker build" $W | cut -d: -f1)" -lt "$(grep -n "> \"\$W/k.pem\"" $W | cut -d: -f1)" ]'
ok "ISO build from a git checkout: the script build.sh runs by itself is executable" \
  '[ -x /src/image/x11-tools/build-deb.sh ]'
rm -rf $BD
