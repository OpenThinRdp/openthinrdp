# a site folder named is there, and is given to the engine by its whole path
F=$(mktemp -d)
bs() { (
  set -euo pipefail
  . /src/image/common.sh
  engine_find() { :; }
  HERE=$F/here ROOT=$F/root
  cd "$F"
  build_start "$1" >$F/out || exit 1
  echo "$SITE"
); }
mkdir -p "$F/here/site.example" "$F/sites/acme"
touch "$F/here/site.example/build.conf" "$F/sites/acme/build.conf"
ok "the image: a site folder that is not there stops the build, the example is for no folder at all" \
  'exits 1 bs $F/sites/acm && [ "$(bs "")" = $F/here/site.example ]'
ok "the image: a relative site folder is mounted by its whole path" \
  '[ "$(bs sites/acme)" = $F/sites/acme ] && [ "$(bs acme 2>/dev/null)" = "" ]'
rm -rf "$F"
# TIMEZONE, KEYBOARD and LOCALE of build.conf name something that is there
LG=$(mktemp -d)
mkdir -p "$LG/share/zoneinfo/Europe" "$LG/share/X11/xkb/symbols" "$LG/etc/default"
touch "$LG/share/zoneinfo/Europe/Rome" "$LG/share/zoneinfo/zone.tab" "$LG"/share/X11/xkb/symbols/{it,us}
echo "# it_IT.UTF-8 UTF-8" >$LG/etc/locale.gen
lang() { (
  set -e
  locale-gen() { :; }
  update-locale() { :; }
  eval "$(fn /src/image/chroot.sh language | sed "s|/usr/share|$LG/share|g; s|/etc/|$LG/etc/|g")"
  TIMEZONE=$1 KEYBOARD=$2 LOCALE=$3
  language
) >$LG/out 2>&1; }
ok "the image: the zone, the keyboard and the locale of build.conf are set when they are there" \
  'lang Europe/Rome it,us it_IT.UTF-8 && grep -q "^it_IT.UTF-8 UTF-8" $LG/etc/locale.gen'
for a in "Europe/Roma it it_IT.UTF-8" "zone.tab it it_IT.UTF-8" "Europe/Rome itt it_IT.UTF-8" \
  "Europe/Rome it,itt it_IT.UTF-8" "Europe/Rome it it_IT.utf8"; do
  ok "the image: build.conf with $a stops the build" 'exits 1 lang $a'
done
rm -rf "$LG"
# the commit the sources are of: a new file is a change, and a git that fails says nothing is known
CM=$(mktemp -d)
printf '%s\n' '#!/bin/sh' 'case "$1" in rev-parse) printf "%040d\n" 1 ;; diff) exit 0 ;;' \
  'status) printf "%b" "$GS"; exit ${GR:-0} ;; esac' >$CM/git
chmod +x "$CM/git"
cm() { PATH=$CM:$PATH GS=$1 GR=$2 bash /src/image/commit.sh; }
ok "the image: a new file not in git marks the commit -dirty, a clean tree does not" \
  'cm "?? rootfs/new\n" 0 | grep -q -- -dirty && lacks "$(cm "" 0)" -- -'
ok "the image: git status that fails: the commit is not said to be clean" 'cm "" 128 | grep -q -- -dirty'
rm -rf "$CM"
# the packages a site brings, and the lists of the image: none left out without a word
PD=$(mktemp -d)
mkdir -p "$PD/in" "$PD/out" "$PD/b/image" "$PD/b/rootfs"
darch 1 amd64 "$PD/in/own.deb"
darch 1 arm64 "$PD/in/other.deb"
debs_of() { (
  set -euo pipefail
  . /src/image/common.sh
  site_debs amd64 "$PD/in" "$PD/out"
); }
ok "the image: the packages of a site for this architecture, the others said" \
  'debs_of | grep -q "skipped (not amd64): other.deb" && [ -f $PD/out/own.deb ] && [ ! -e $PD/out/other.deb ]'
echo broken >$PD/in/bad.deb
ok "the image: a package of a site that cannot be read stops the build" 'exits 1 debs_of'
echo pciutils >$PD/b/image/packages.list
# a shell of its own: inside a check errexit is off
ok "the image: a package list that is not there stops the build" 'B=$PD/b LOCALE=en_US.UTF-8 exits 2 bash -c \
  "set -euo pipefail; . /src/image/common.sh; mmdebstrap() { :; }; otr_rootfs amd64 $PD/out" 2>/dev/null'
rm -rf "$PD"
# the files of a site are read by the device whatever the modes of the folder they come from (umask 077)
SF=$(mktemp -d)
mkdir -p "$SF/in" "$SF/out"
echo x >$SF/in/a.crt
chmod 600 "$SF/in/a.crt"
printf 'BG_TOP=#0a1b2c\r\n' >$SF/in/site.conf
ok "the image: a certificate of the site is readable by all on the device" \
  '( . /src/image/common.sh; site_copy $SF/in "*.crt" $SF/out >/dev/null ) && [ "$(stat -c %a $SF/out/a.crt)" = 644 ]'
ok "the image: a site.conf with the line ends of Windows gives its colours" \
  '( B=/src S=$SF/in; . /src/image/common.sh; [ "$(get BG_TOP)" = "#0a1b2c" ] )'
# customize.sh whole, into an empty system: chroot stands in, the packages are empty files
mkdir -p "$SF/bin" "$SF/t/etc/apt/apt.conf.d" /build/site /out/freerdp /out/x11-tools
printf '#!/bin/sh\nexit 0\n' >$SF/bin/chroot
chmod +x "$SF/bin/chroot"
for d in rootfs translations image VERSION; do ln -sfn "/src/$d" "/build/$d"; done
(
  . /src/image/freerdp/freerdp.conf
  . /src/image/x11-tools/x11-tools.conf
  . /src/image/common.sh
  mkdir -p "/out/freerdp/$FREERDP_COMMIT" "/out/x11-tools/$X11T_VERSION"
  for p in $FREERDP_REQUIRED; do : >/out/freerdp/$FREERDP_COMMIT/${p}_1_amd64.deb; done
  : >/out/x11-tools/$X11T_VERSION/openthinrdp-x11-tools_1_amd64.deb
)
printf 'LOCALE=en_US.UTF-8\nTIMEZONE=Etc/UTC\nKEYBOARD=us\n' >/build/site/build.conf
for f in site.conf logo.png authorized_keys smb.cred; do
  : >/build/site/$f
  chmod 600 "/build/site/$f"
done
PATH=$SF/bin:$PATH bash /src/image/customize.sh "$SF/t" amd64 >$SF/custom.log 2>&1
r=$?
ok "the image: the site files written with umask 077 are readable on the device, the password of the folder by root" \
  '[ $r = 0 ] && [ "$(cd $SF/t && stat -c %a etc/openthinrdp/{site.conf,authorized_keys,smb.cred} \
    opt/openthinrdp/branding/logo.png | tr "\n" " ")" = "644 644 600 644 " ] || { tail -3 $SF/custom.log; false; }'
ok "the image: the day it was built is on it (otr/licensing.py)" \
  '[ "$(cat $SF/t/opt/openthinrdp/BUILT)" = "$(date -u +%F)" ]'
rm -rf "$SF" /build /out/freerdp /out/x11-tools
# x11-tools built from another recipe are built again
XT=$(mktemp -d)
cp -a /src/image "$XT/"
XV=$(. /src/image/x11-tools/x11-tools.conf && echo "$X11T_VERSION")
mkdir -p "$XT/bin"
printf '#!/bin/sh\necho run >>%s/runs\n' "$XT" >$XT/bin/docker
chmod +x "$XT/bin/docker"
xt() { PATH=$XT/bin:$PATH bash "$XT/image/x11-tools/build-deb.sh" "$@" >/dev/null 2>&1; }
ok "the image: x11-tools built once from a recipe, again after the recipe changed" \
  'xt && touch $XT/out/x11-tools/$XV/SHA256SUMS && xt && [ $(wc -l <$XT/runs) = 1 ] &&
  echo "# changed" >>$XT/image/x11-tools/inside-deb.sh && xt && [ $(wc -l <$XT/runs) = 2 ]'
# a script of the build or of a release takes no argument it does not know
for s in "/src/management/publish/check-release.sh -v 1.0.0 1.0.1" \
  "/src/management/publish/make-notice.sh -i a -f 1.0.0 -t x -k k -q q stray" \
  "/src/management/publish/make-mldsa-key.sh $XT/k stray" "/src/management/publish/sign-mldsa.sh a b c stray" \
  "/src/management/publish/sign-release.sh v1 a b stray" "$XT/image/x11-tools/build-deb.sh arm64" \
  "$XT/image/build.sh a stray" "$XT/image/build-rpi.sh a stray"; do
  ok "${s##*/}: an argument too many is refused" 'O=$(PATH=$XT/bin:$PATH timeout 20 bash $s 2>&1); [ $? = 2 ] &&
    grep -q "too many arguments" <<<"$O"'
done
# a PC without the emulation of arm64: the Raspberry Pi image is not started (no engine run, no packages)
printf '#!/bin/sh\necho x86_64\n' >$XT/bin/uname
printf '#!/bin/sh\nexit 1\n' >$XT/bin/grep
chmod +x "$XT/bin/uname" "$XT/bin/grep"
rm -f "$XT/runs"
ok "the image: the Raspberry Pi one is not built on a PC that cannot run arm64 programs" \
  'O=$(PATH=$XT/bin:$PATH timeout 20 bash $XT/image/build-rpi.sh 2>&1); [ $? = 1 ] && [ ! -e $XT/runs ] &&
    [[ $O == *"cannot run arm64 programs"* ]]'
rm -rf "$XT"
# What guards a release: the check of the two squashfs of the ISO (image/check-firmware-split.sh) and the
# post-quantum signature of the release's LATEST.txt (management/publish/sign-release.sh, the workflow's). Sourced by
# run-tests.sh (ok).
BD=$(mktemp -d)
mkdir -p "$BD/bin" "$BD/keys" "$BD/r" "$BD/gpg"
chmod 700 "$BD/gpg"
# unsquashfs -l stood in for: FILE.squashfs lists what FILE.squashfs holds, one path per line; no file = it fails
printf '#!/bin/sh\n[ -f "$2" ] || { echo "Could not open $2" >&2; exit 1; }\nsed "s|^|squashfs-root/|" "$2"\n' \
  >$BD/bin/unsquashfs
chmod +x "$BD/bin/unsquashfs"
printf 'usr/lib/firmware/a.bin\nusr/lib/firmware/b.bin\n' >$BD/list
printf 'usr/bin/x\nusr/lib/firmware/regulatory.db\n' >$BD/sys
cp "$BD/list" "$BD/fw"
fwc() { (
  PATH=$BD/bin:$PATH
  . /src/image/check-firmware-split.sh
  fw_split_check "$BD/list" "$BD/sys" "$BD/fw"
) >$BD/out 2>&1; }
ok "ISO check: the system without the firmware files, the firmware squashfs with all of them: passes" 'fwc'
echo usr/lib/firmware/b.bin >>$BD/sys
ok "ISO check: a firmware file left in the system fails it, named" 'exits 1 fwc &&
  grep -q "firmware files still in .*/sys: usr/lib/firmware/b.bin" $BD/out'
printf 'usr/bin/x\n' >$BD/sys
echo usr/lib/firmware/a.bin >$BD/fw
ok "ISO check: a file missing from the firmware squashfs fails it, named" 'exits 1 fwc &&
  grep -q "lacks files: usr/lib/firmware/b.bin" $BD/out'
cp "$BD/list" "$BD/fw"
rm "$BD/sys"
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
mkdir -p "$BD/frp"
printf '#!/bin/sh\necho "$*" >%s/asked; exit $FRP\n' "$BD/frp" >$BD/frp/run
chmod +x "$BD/frp/run"
ok "image: no image without the FreeRDP of OpenThinRDP" \
  '[ "$(FRP=0 frp)" = built ] && [ "$(cat $BD/frp/asked)" = "updates.packages freerdp" ] && o=$(FRP=1 exits 1 frp) &&
    [ "$o" = "" ]'
# the signature of a release, with keys of the test
(
  export GNUPGHOME=$BD/gpg
  gpg -q --batch --passphrase '' --quick-gen-key rel@example.invalid ed25519 sign never &&
    gpg -q --armor --export rel@example.invalid >$BD/keys/openthinrdp-release.asc
) 2>/dev/null
openssl genpkey -algorithm ML-DSA-65 -out "$BD/pq.key" 2>/dev/null
openssl pkey -in "$BD/pq.key" -pubout -out "$BD/keys/openthinrdp-release-mldsa.pem" 2>/dev/null
latest() {
  rm -f "$BD"/r/*
  printf 'version=%s\nfile=x.tar.gz\nsha256=0\n' "$1" >$BD/r/LATEST.txt
  GNUPGHOME=$BD/gpg gpg -q --batch --armor --detach-sign -o "$BD/r/LATEST.txt.sig" "$BD/r/LATEST.txt" 2>/dev/null
}
sigrel() { SIGN_KEYS=$BD/keys bash /src/management/publish/sign-release.sh "$1" "$BD/r" "$BD/pq.key" >$BD/out 2>&1; }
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
mv "$BD/keys/openthinrdp-release-mldsa.pem" "$BD/pq.pem"
ok "release signature: without the public key the devices have, there is nothing to compare with: not signed" \
  'exits 1 sigrel v9.1.0 && [ ! -e $BD/r/LATEST.txt.mldsa ]'
mv "$BD/pq.pem" "$BD/keys/openthinrdp-release-mldsa.pem"
# the accounts of the image and what must differ from one device to another
AC=$(mktemp -d)
mkdir -p "$AC/etc/ssh" "$AC/var/lib/dbus" "$AC/var/log"
acc() { (
  set -e
  id() { :; }
  usermod() { :; }
  cp() { :; }
  chown() { :; }
  chmod() { :; }
  passwd() { echo "passwd $*" >>$AC/calls; }
  ADMIN_PASSWORD_HASH=""
  eval "$(fn /src/image/chroot.sh accounts)"
  accounts
); }
ok "the image: the kiosk and root accounts are locked, never with an empty password" \
  'acc && grep -qx "passwd -l kiosk" $AC/calls && grep -qx "passwd -l root" $AC/calls && none -e -d $AC/calls'
touch "$AC/etc/ssh/ssh_host_ed25519_key" "$AC/var/lib/dbus/machine-id"
echo id >$AC/etc/machine-id
(
  apt-get() { :; }
  find() { :; }
  eval "$(fn /src/image/chroot.sh clean_up | sed "s|/etc/|$AC/etc/|g; s|/var/|$AC/var/|g")"
  clean_up
)
ok "the image: no SSH host key nor machine id of the build is left in it" \
  '[ ! -e $AC/etc/ssh/ssh_host_ed25519_key ] && [ ! -e $AC/var/lib/dbus/machine-id ] && [ ! -s $AC/etc/machine-id ]'
# files of the image outside /home owned by a user account stop the ISO
owned() { (
  R=$AC/r
  eval "$(sed -n '/^BAD=/,/^}/p' /src/image/iso/inside.sh | xne)"
); }
mkdir -p "$AC/r/home/kiosk" "$AC/r/etc"
touch "$AC/r/home/kiosk/a" "$AC/r/etc/b"
chown 1000 "$AC/r/home/kiosk/a"
ok "the image: a file of a user account outside /home stops the ISO, one in /home does not" \
  'owned && chown 1000 $AC/r/etc/b && exits 1 owned >$AC/out && grep -q "/r/etc/b" $AC/out'
# the Raspberry Pi: the root partition is the last one (it grows at the first start), its command line names it
ok "the Raspberry Pi image: the root is the last partition of the card, the site one is there" '(
  eval "$(sed -n "/^FIRST_MB=/,/^ROOT_AT=/p" /src/image/rpi/inside.sh | xne)"
  ROOT_MB=1000 IMG=x
  sfdisk() { cat >$AC/table; }
  eval "$(sed -n "/^sfdisk -q/,/^EOF/p" /src/image/rpi/inside.sh | xne)"
  [ "$(sed -n "s/^start=\([0-9]*\),.*/\1 &/p" $AC/table | sort -n | tail -1 | grep -c "type=83")" = 1 ] &&
    grep -q "type=da" $AC/table )'
bootf() { (
  T=$AC/pi
  inch() { :; }
  eval "$(fn /src/image/rpi/customize.sh rpi_boot_files)"
  rpi_boot_files
); }
mkdir -p "$AC/pi/boot/firmware"
mkdir -p "$AC/pi/boot/firmware/overlays"
touch "$AC"/pi/boot/firmware/{bcm2711-rpi-4-b.dtb,start4.elf,overlays/vc4-kms-v3d.dtbo,kernel8.img,initramfs8} \
  "$AC"/pi/boot/firmware/{kernel_2712.img,initramfs_2712}
ok "the Raspberry Pi image: a firmware partition without the display overlay stops the build" \
  'bootf && rm $AC/pi/boot/firmware/overlays/vc4-kms-v3d.dtbo && exits 2 bootf 2>/dev/null'
# the packages built here: a step that fails stops the build
mkdir -p "$AC"/x/{xrandr,xset,xhost}
for t in xrandr xset xhost; do printf '#!/bin/sh\n' >$AC/x/$t/configure; done
chmod +x "$AC"/x/*/configure
printf '%s\n' 'set -euo pipefail' "cd $AC/x && P=$AC/p" 'make() { return ${MK:-0}; }' 'nproc() { echo 1; }' \
  'install() { :; }' "$(fn /src/image/x11-tools/inside-deb.sh build)" build >$AC/x11.sh
ok "x11-tools: a program that does not compile stops the package" \
  'bash $AC/x11.sh >/dev/null 2>&1 && MK=1 exits 1 bash $AC/x11.sh >/dev/null 2>&1'
xsrc() { (
  set -euo pipefail
  apt-get() { :; }
  patch() { cat >>$AC/patched; } # not in this container: what it is given
  debian_source() {
    mkdir -p x11-xserver-utils/debian/patches && cd x11-xserver-utils
    printf -- '--- a/f\n+++ b/f\n@@ -1 +1 @@\n-old\n+fixed\n' >debian/patches/fix
    printf '# c\nfix\n' >debian/patches/series
    cd ..
  }
  X11T_SOURCE=1 X11T_SHA256=0
  eval "$(fn /src/image/x11-tools/inside-deb.sh source_tree | sed "s|/b |$AC/b |; s|cd /b$|cd $AC/b|")"
  source_tree
  grep -qx +fixed "$AC/patched"
) >$AC/out 2>&1; }
ok "x11-tools: Debian's own changes are applied to the source" 'xsrc'
frd() { (
  set -euo pipefail
  cd "$AC/x"
  eval "$(fn /src/image/freerdp/inside-debs.sh build | sed "s|/b/|$AC/x/|g")"
  dch() { :; }
  dpkg-buildpackage() { return "${BP:-0}"; }
  FREERDP_VERSION_BASE=3 DATE=1 SHORT=a FREERDP_OTR_REVISION=1 FREERDP_COMMIT=c
  build
) >$AC/out 2>&1; }
mkdir -p "$AC/x/debian"
echo "	dh_auto_configure -- -DX=1" >$AC/x/debian/rules
ok "FreeRDP: built with UDP; a build that fails stops, so does a recipe where UDP cannot be turned on" \
  'frd && grep -q WITH_RDPEUDP=ON $AC/x/debian/rules && BP=1 exits 1 frd && echo other >$AC/x/debian/rules && exits 1 frd &&
    grep -q "could not turn UDP on" $AC/out'
frp2() { (
  set -euo pipefail
  eval "$(fn /src/image/freerdp/inside-debs.sh packages | sed "s|/b$|$AC/x|; s|/out|$AC/o|g")"
  FREERDP_REQUIRED="nothere"
  dpkg-deb() { echo Version; }
  packages
) >$AC/out 2>&1; }
# another package of the build is there: without the stop, the list of sums would be made and the build taken
mkdir -p "$AC/o" && touch "$AC/o/other.deb"
ok "FreeRDP: a package that was not built stops the build" \
  'exits 1 frp2 && grep -q "the package nothere was not built" $AC/out'
ok "Kerberos for the PIN: a step that fails stops it, with its log" '(
  eval "$(fn /src/image/freerdp/inside-krb5.sh logged | sed "s|/k/|$AC/|g")"
  logged echo fine && exits 1 eval "(logged ls /nowhere-at-all) >$AC/out" && grep -q nowhere-at-all $AC/out )'
ok "tpm2-openssl: a build that fails stops it, no package taken" '(
  dpkg-buildpackage() { echo broke; return 1; }
  V=1
  B=$(sed -n "/^DEB_BUILD_OPTIONS=/,/^}/p" /src/image/freerdp/inside-tpm2-openssl.sh | sed "s|/t/|$AC/|g" | xne)
  exits 1 eval "($B) >$AC/out" && grep -q broke $AC/out )'
# the check of the FreeRDP packages: the wrong architecture or no UDP fails it
mkdir -p "$AC/bin" /out
printf '#!/bin/sh\necho ${DEBA:-amd64}\n' >$AC/bin/dpkg-deb
printf '#!/bin/sh\nexit 0\n' >$AC/bin/apt-get
printf '#!/bin/sh\n[ "$1" = --buildconfig ] && echo WITH_RDPEUDP=${UDP:-ON} || echo 3\n' >$AC/bin/xfreerdp3
chmod +x "$AC"/bin/*
touch /out/p.deb
ic() { PATH=$AC/bin:$PATH ARCH=amd64 bash /src/image/freerdp/inside-check.sh >$AC/out 2>&1; }
ok "FreeRDP check: packages of another architecture or without UDP are refused" \
  'ic && DEBA=arm64 exits 1 ic && grep -q "is for arm64" $AC/out && UDP=OFF exits 1 ic &&
    grep -q "no UDP transport" $AC/out'
rm -f /out/p.deb
# build-debs.sh and build.sh in a copy of the sources, the engine stood in for
mkdir -p "$AC/s"
cp -a /src/image "$AC/s/"
cat >$AC/bin/docker <<S
#!/bin/sh
echo "\$*" >>$AC/engine
out=\$(echo "\$*" | sed -n 's|.* -v \([^ ]*\):/out.*|\1|p')
case "\$*" in
  *inside-check.sh*) exit \${CHECK:-0} ;;
  *inside-debs.sh*) echo x >\$out/a.deb; echo "0  a.deb" >\$out/SHA256SUMS ;;
esac
S
chmod +x "$AC/bin/docker"
bd() { PATH=$AC/bin:$PATH ARCH=amd64 bash "$AC/s/image/freerdp/build-debs.sh" >$AC/out 2>&1; }
ok "FreeRDP: a build whose check fails is never taken for built; checked again, not built again" \
  'CHECK=1 exits 1 bd && silent find $AC/s/out -name SHA256SUMS &&
    bd && [ -n "$(find $AC/s/out -name SHA256SUMS)" ] && [ $(grep -c inside-debs $AC/engine) = 1 ]'
printf '%040d\n' 7 >$AC/s/image/COMMIT
echo 'freerdp_debs() { :; }' >>$AC/s/image/common.sh
: >$AC/engine
PATH=$AC/bin:$PATH bash "$AC/s/image/build.sh" >$AC/out 2>&1
ok "the image: the ISO is told the commit of the sources it is built from" \
  'grep -q -- "-e COMMIT=$(printf %040d 7) " $AC/engine'
rm -rf "$AC"
# the source of a package of Debian, from an archive that is a folder
SRC=$BD/archive/pool/main/t/tool
mkdir -p "$SRC" "$BD/unpack"
echo changes >$SRC/tool_1.debian.tar.xz
printf 'Checksums-Sha256:\n %s 8 tool_1.debian.tar.xz\nFiles:\n' "$(sha256sum <$SRC/tool_1.debian.tar.xz |
  cut -d' ' -f1)" >$SRC/tool_1.dsc
fetch() (
  dpkg-source() { mkdir "$3" && cp tool_1.debian.tar.xz "$3"; }
  cd "$BD/unpack" && rm -rf ./* && . /src/image/debian-source.sh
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
rm -rf "$BD"
