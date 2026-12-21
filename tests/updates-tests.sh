# Tests of branding, signed software updates, post-quantum signatures, the signed manifest, packages by architecture.
# Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
# --- logo and boot image of the management folder (branding.sh), and the boot splash that follows
# png FILE WIDTH HEIGHT: a valid RGBA PNG of that size
png(){ python3 -c 'import sys,zlib,struct
w,h=int(sys.argv[2]),int(sys.argv[3])
def c(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xffffffff)
raw=b"".join(b"\0"+b"\0\0\x80\xff"*w for _ in range(h))
open(sys.argv[1],"wb").write(b"\x89PNG\r\n\x1a\n"+c(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+c(b"IDAT",zlib.compress(raw))+c(b"IEND",b""))' "$@"; }
M=/tmp/mgmt; H=$(hostname); B=$OTR_LIB/branding; mkdir -p $M/config/branding/$H $OTR/branding
cp /src/image/branding/logo.png /src/image/branding/splash.png $OTR/branding/
png $M/config/branding/logo.png 200 80; $OTR/branding.sh sync $M
ok "common logo copied" 'cmp -s $M/config/branding/logo.png $B/logo.png && grep -qx logo=common $B/source'
ok "the kiosk uses it" '[ "$(otr_logo)" = $B/logo.png ]'
ok "no boot image in the folder: the image's own" '[ "$(otr_splash)" = $OTR/branding/splash.png ] && grep -qx splash=image $B/source'
png $M/config/branding/$H/logo.png 100 40; $OTR/branding.sh sync $M
ok "the logo of the device wins" 'cmp -s $M/config/branding/$H/logo.png $B/logo.png && grep -qx logo=device $B/source'
cp $B/logo.png /tmp/prev-logo.png
png $M/config/branding/splash.png 2000 300; $OTR/branding.sh sync $M; $OTR/branding.sh sync $M
ok "a background picture over the size limit is refused, reported once" '[ ! -f $B/splash.png ] && [ "$(grep -c "background picture of the management folder REJECTED" $OTR_EVENTS)" = 1 ]'
echo "not a picture" > $M/config/branding/$H/logo.png; $OTR/branding.sh sync $M
ok "a broken logo keeps the previous one" 'cmp -s /tmp/prev-logo.png $B/logo.png && grep -qx logo=device $B/source && grep -q "logo of the management folder REJECTED (device)" $OTR_EVENTS'
# boot splash: an installed system (grub, theme), update-initramfs and systemd-run as stand-ins
TH=/usr/share/plymouth/themes/openthinrdp; mkdir -p /boot/grub $TH; touch /etc/default/grub
cp $OTR/branding/splash.png $TH/logo.png
sed -e 's/@TOP@/0.106, 0.153, 0.200/' -e 's/@BOTTOM@/0.000, 0.000, 0.000/' /src/image/lb/plymouth/openthinrdp.script > $TH/openthinrdp.script
printf '#!/bin/bash\necho "$@" > /tmp/systemd-run.args\n' > /usr/local/bin/systemd-run
printf '#!/bin/bash\necho run >> /tmp/initramfs.runs\n' > /usr/local/bin/update-initramfs; chmod 755 /usr/local/bin/systemd-run /usr/local/bin/update-initramfs
printf 'BG_TOP=#1b2733\nBG_BOTTOM=#000000\n' >> $OTR_CONF
$OTR/branding.sh splash
ok "first run: what the theme shows counts as applied, nothing rebuilt" '[ -s $B/splash-applied ] && [ ! -f /tmp/systemd-run.args ]'
png $M/config/branding/splash.png 640 360; $OTR/branding.sh sync $M
sed -i 's/^BG_TOP=.*/BG_TOP=#336699/' $OTR_CONF; $OTR/branding.sh splash
ok "background picture and colors of the site never touch the boot splash" '[ "$(otr_splash)" = $B/splash.png ] && [ ! -f /tmp/systemd-run.args ] && cmp -s $OTR/branding/splash.png $TH/logo.png'
# a device whose boot splash carries the folder's picture
cp $M/config/branding/splash.png $TH/logo.png; rm -f $B/splash-applied; $OTR/branding.sh splash
ok "a boot splash carrying the folder's picture is rebuilt in the background" 'grep -q "branding.sh splash-now" /tmp/systemd-run.args'
$OTR/branding.sh splash-now; rm -f /tmp/systemd-run.args; $OTR/branding.sh splash
ok "the image's own picture and colors again, initramfs rebuilt once, then in line" 'cmp -s $OTR/branding/splash.png $TH/logo.png &&
  grep -q "^Window.SetBackgroundTopColor(0.106, 0.153, 0.200);" $TH/openthinrdp.script && [ "$(wc -l < /tmp/initramfs.runs)" = 1 ] && grep -q "boot splash: the image.s own again" $OTR_EVENTS &&
  [ ! -f /tmp/systemd-run.args ]'
sed -i '/^BG_/d' $OTR_CONF; rm -rf /boot/grub /etc/default/grub /usr/local/bin/systemd-run /usr/local/bin/update-initramfs $TH /tmp/prev-logo.png /tmp/systemd-run.args /tmp/initramfs.runs
rm -rf $M/config/branding/$H $M/config/branding/*.png; $OTR/branding.sh sync $M
ok "removed from the folder: back to the image's own" '[ ! -f $B/logo.png ] && [ ! -f $B/splash.png ] && [ "$(otr_logo)" = "$(cfg LOGO)" ] && grep -q "logo removed from the management folder" $OTR_EVENTS'
reportrun
ok "the status says where they come from" 'grep -qx "BRANDING=logo=image splash=image" /run/openthinrdp-status.txt'

# --- signed software updates: throw-away keys, a "release" in local files
GNUPGHOME=$(mktemp -d); export GNUPGHOME
gpg -q --batch --passphrase '' --quick-gen-key "project <p@example.invalid>" ed25519 sign never
gpg -q --batch --passphrase '' --quick-gen-key "site <s@example.invalid>" ed25519 sign never
gpg -q --batch --passphrase '' --quick-gen-key "stranger <x@example.invalid>" ed25519 sign never
mkdir -p $OTR/keys; gpg -q --armor --export p@example.invalid > $OTR/keys/openthinrdp-release.asc
# the post-quantum key of the project in the image is not one of these: away, the tests put their own when they need it
rm -f $OTR/keys/openthinrdp-release-mldsa.pem
gpg -q --armor --export s@example.invalid > /etc/openthinrdp/update-key.asc
echo 0.1.0 > $OTR/VERSION
# release VERSION signed by KEY into DIR [MAJOR: the newest major update, major= of LATEST.txt]
release(){ local v=$1 k=$2 d=$3 s; s=$(mktemp -d); rm -rf "$d"; mkdir -p "$d"
  printf '#!/bin/bash\nexit 0\n' > $s/install.sh
  printf '# Changelog\n\n## %s (2026-01-01)\n\n- **New** in %s\n\n## 0.1.5 (2025-12-01)\n\n- between\n\n## 0.1.0 (2025-11-01)\n\n- the image\n' "$v" "$v" > $s/CHANGELOG.md
  tar -czf "$d/openthinrdp-update-$v.tar.gz" -C $s .
  printf 'version=%s\nfile=openthinrdp-update-%s.tar.gz\nsha256=%s\n' "$v" "$v" "$(sha256sum < "$d/openthinrdp-update-$v.tar.gz" | cut -c1-64)" > "$d/LATEST.txt"
  [ -n "${4:-}" ] && echo "major=$4" >> "$d/LATEST.txt"
  gpg -q --batch --yes --local-user "$k" --armor --detach-sign -o "$d/LATEST.txt.sig" "$d/LATEST.txt"
  # the signature is really there and is the one of the key asked for: the tests of a wrong key rest on it (REL_OK)
  REL_OK=0; [ -s "$d/LATEST.txt.sig" ] && gpg --batch --status-fd 1 --verify "$d/LATEST.txt.sig" "$d/LATEST.txt" 2>/dev/null | grep -q "GOODSIG .* <$k>" && REL_OK=1
  [ $REL_OK = 1 ] || echo "ERROR: release $v: no good signature of $k was made" >&2; }
U=$OTR_LIB/update; github_check(){ rm -f $U/github-checked; $OTR/auto-update.sh check-github; }
# the unit of the install: a stand-in for systemd-run (no systemd in the container), refusing while /tmp/sdrun.fail is there
printf '#!/bin/bash\necho "$@" >> /tmp/sdrun.args\nls /var/lib/openthinrdp/update/attempts-* >/dev/null 2>&1 && echo counted >> /tmp/sdrun.att\n[ ! -f /tmp/sdrun.fail ]\n' > /usr/local/bin/systemd-run; chmod 755 /usr/local/bin/systemd-run
release 0.2.0 x@example.invalid /tmp/otr-release; github_check
ok "github: a release signed by another key is ignored" '[ "$REL_OK" = 1 ] && grep -q "^IGNORED: invalid signature" $U/status && [ ! -d $U/pkg-0.2.0 ]'
release 0.2.0 s@example.invalid /tmp/otr-release; github_check
ok "github: the site key is not enough" '[ "$REL_OK" = 1 ] && grep -q "^IGNORED: invalid signature" $U/status'
release 0.0.9 p@example.invalid /tmp/otr-release; github_check
ok "github: older than the image (no update installed yet) is ignored" 'grep -q "older: ignored" $U/status'
# no management folder (no central settings): a normal update installs by itself, as on the devices of a folder;
# a major one is asked on the device, with its changes
[ -f $OTR_LIB/central-common.conf ] && mv $OTR_LIB/central-common.conf /tmp/cc.keep
release 0.2.0 p@example.invalid /tmp/otr-release; github_check
ok "no management folder: a normal release installs by itself, nothing asked" 'grep -q "^found 0.2.0 (github): install started" $U/status && [ -f $U/pkg-0.2.0/install.sh ] && [ ! -f /run/openthinrdp-update-offer ]'
rm -rf $U/pkg-* $U/attempts-*
release 0.2.0 p@example.invalid /tmp/otr-release 0.2.0; github_check
ok "no management folder: a major release is offered on the device, not installed (downloaded, not unpacked)" 'grep -q "^found 0.2.0 (github): asked on the device at the sign-in, major update$" $U/status &&
  [ "$(cat /run/openthinrdp-update-offer)" = "0.2.0 0.1.0 0.2.0" ] && [ -f $U/openthinrdp-update-0.2.0.tar.gz ] && [ ! -d $U/pkg-0.2.0 ] && [ ! -f $U/attempts-0.2.0 ] &&
  [ ! -e /run/openthinrdp-update-checked ]'
ok "no management folder: the changes since the installed version, as plain text" 'grep -qx -- "- New in 0.2.0" /run/openthinrdp-update-notes && grep -q between /run/openthinrdp-update-notes &&
  ! grep -q "the image" /run/openthinrdp-update-notes && ! grep -q "\*\*" /run/openthinrdp-update-notes'
touch -d "-11 min" /run/openthinrdp-update-offer; github_check
ok "no management folder: nobody answering on the device never installs it by itself" 'grep -q "asked on the device at the sign-in" $U/status && [ ! -f $U/attempts-0.2.0 ]'
touch $OTR_KRUN/openthinrdp-update-declined; $OTR/auto-update.sh check-github
ok "no management folder: not now on the device, kept until the next start" 'grep -q "^kept 0.1.0 by choice on the device" $U/status && [ ! -f $U/attempts-0.2.0 ] && [ ! -f /run/openthinrdp-update-offer ]'
rm -f $OTR_KRUN/openthinrdp-update-declined; echo 0.1.9 > $OTR_KRUN/openthinrdp-update-accepted; github_check
ok "no management folder: a yes for another version is not one for this" 'grep -q "asked on the device" $U/status && [ ! -f $U/attempts-0.2.0 ]'
rm -f $U/attempts-0.2.0; echo 0.2.0 > $OTR_KRUN/openthinrdp-update-accepted; github_check
ok "github: a release signed by the project key is taken" 'grep -q "^found 0.2.0 (github): install started" $U/status && [ -f $U/pkg-0.2.0/install.sh ]'
echo x > $U/status; $OTR/auto-update.sh check-github
ok "github: asked again only after 3 hours" '[ "$(cat $U/status)" = x ]'
rm -rf $U/pkg-* $U/attempts-*; touch -d "-4 hours" $U/github-checked; $OTR/auto-update.sh check-github
ok "github: a check older than 3 hours asks again" '[ "$(cat $U/status)" != x ]'
# the beta channel: the newest of the release and of the beta (tag "beta"), its package from there; stable never
# sees the beta; a release newer than the beta wins
rm -rf $U/pkg-* $U/attempts-*; release 0.2.0 p@example.invalid /tmp/otr-release; release 0.2.1 p@example.invalid /tmp/otr-beta
export OTR_UPDATE_BETA_URL=file:///tmp/otr-beta
github_check
ok "beta channel: a device on stable never sees the beta" 'grep -q "^found 0.2.0 (github): install started" $U/status && [ ! -d $U/pkg-0.2.1 ]'
rm -rf $U/pkg-* $U/attempts-*; echo UPDATE_CHANNEL=beta >> $OTR_CONF; github_check
ok "beta channel: a device on beta takes the newer beta, its package from the beta" 'grep -q "^found 0.2.1 (github, beta): install started" $U/status && [ -f $U/pkg-0.2.1/install.sh ]'
rm -rf $U/pkg-* $U/attempts-*; release 0.2.2 p@example.invalid /tmp/otr-release; github_check
ok "beta channel: a release newer than the beta wins" 'grep -q "^found 0.2.2 (github): install started" $U/status'
rm -rf $U/pkg-* $U/attempts-*; release 0.2.3 x@example.invalid /tmp/otr-beta; github_check
ok "beta channel: a beta signed by another key is refused as any release" '[ "$REL_OK" = 1 ] && grep -q "IGNORED: invalid signature" $U/status && [ ! -d $U/pkg-0.2.3 ]'
sed -i '/^UPDATE_CHANNEL=/d' $OTR_CONF; unset OTR_UPDATE_BETA_URL; rm -rf /tmp/otr-beta $U/pkg-* $U/attempts-*; release 0.2.0 p@example.invalid /tmp/otr-release
rm -rf /tmp/otr-release; github_check
ok "github: not reachable is retried at the next run" 'grep -q "not reachable" $U/status && [ ! -f $U/github-checked ]'
rm -rf $U/pkg-* $U/attempts-* $OTR_KRUN/openthinrdp-update-accepted /run/openthinrdp-update-offer
# from here a managed device: central settings from the management folder, no question on the device
printf '# the central settings of the folder\n' > $OTR_LIB/central-common.conf
mkdir -p /tmp/share; release 0.3.0 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share: the site key is accepted" 'grep -q "^found 0.3.0 (share)" $U/status'
# no room on the disk: nothing downloaded, the reason in the status and once in the events, no attempt used up
rm -rf $U/pkg-* $U/attempts-* $U/*.tar.gz; : > $OTR_EVENTS
for i in 1 2; do OTR_DISK_RESERVE_MB=100000000 $OTR/auto-update.sh check /tmp/share; done
ok "share: an update that does not fit waits, says why once, uses up no attempt" 'grep -q "^SKIPPED 0.3.0: not enough room on the disk: [0-9]* MB free, [0-9]* MB needed (share)$" $U/status &&
  [ "$(grep -c "software update 0.3.0 waits: not enough room on the disk" $OTR_EVENTS)" = 1 ] && [ ! -f $U/attempts-0.3.0 ] && [ ! -d $U/pkg-0.3.0 ] && ! ls $U/*.tar.gz >/dev/null 2>&1'
$OTR/auto-update.sh check /tmp/share
ok "share: with room again it goes ahead" 'grep -q "^found 0.3.0 (share)" $U/status && [ ! -f $U/room-0.3.0 ]'
# a live system without its settings partition in use: nothing downloaded into the memory, to be lost at the next start
rm -rf $U/pkg-* $U/attempts-* $U/*.tar.gz; mkdir -p /run/live/medium; $OTR/auto-update.sh check /tmp/share; rm -rf /run/live
ok "live system that keeps nothing: no update downloaded, the reason in the status" 'grep -q "^SKIPPED: a live system that keeps nothing" $U/status && [ ! -d $U/pkg-0.3.0 ] && ! ls $U/*.tar.gz >/dev/null 2>&1'
$OTR/auto-update.sh check /tmp/share
rm -rf $U/pkg-* $U/attempts-*
release 0.3.1 p@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share: a release copied by the manager (project key) is accepted" 'grep -q "^found 0.3.1 (share)" $U/status'
# UPDATE_KEY=site: the manager re-signs the releases with the site key, the project key alone is not enough
rm -rf $U/pkg-* $U/attempts-*; printf 'UPDATE_KEY=site\n' >> $OTR_CONF
release 0.3.2 p@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site: a package signed by the project key only is ignored" '[ "$REL_OK" = 1 ] && grep -q "^IGNORED: invalid signature" $U/status && [ ! -d $U/pkg-0.3.2 ]'
release 0.3.2 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site: the same release re-signed with the site key is taken" 'grep -q "^found 0.3.2 (share)" $U/status'
rm -rf $U/pkg-* $U/attempts-*; mv /etc/openthinrdp/update-key.asc /tmp/site-key.asc
release 0.3.3 p@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site on a device without a site key: the project key still counts" 'grep -q "^found 0.3.3 (share)" $U/status'
mv /tmp/site-key.asc /etc/openthinrdp/update-key.asc; sed -i '/^UPDATE_KEY=/d' $OTR_CONF; rm -rf $U/pkg-* $U/attempts-*
ok "the device reports the fingerprint of its site key" '[ "$(key_fingerprint /etc/openthinrdp/update-key.asc)" = "$(gpg --with-colons --fingerprint s@example.invalid | awk -F: "/^fpr/{print \$10; exit}")" ] && ! key_fingerprint /nonexistent'
gpg -q --armor --export x@example.invalid > /tmp/x-pub.asc; cp /etc/openthinrdp/update-key.asc /tmp/s-pub.asc; : > $OTR_EVENTS
ok "site-key.sh: a public key sent by the manager is installed and logged" '$OTR/site-key.sh install < /tmp/x-pub.asc | grep -q "^OK=" &&
  [ "$($OTR/site-key.sh show)" = "$(key_fingerprint /tmp/x-pub.asc)" ] && grep -q "site key of the updates: $(key_fingerprint /tmp/x-pub.asc)" $OTR_EVENTS'
ok "site-key.sh: a secret key or anything else is refused, the key in place stays" 'gpg -q --batch --pinentry-mode loopback --passphrase "" --armor --export-secret-keys x@example.invalid > /tmp/x-sec.asc; ! $OTR/site-key.sh install < /tmp/x-sec.asc >/dev/null &&
  ! echo garbage | $OTR/site-key.sh install >/dev/null && [ "$($OTR/site-key.sh show)" = "$(key_fingerprint /tmp/x-pub.asc)" ]'
$OTR/site-key.sh install < /tmp/s-pub.asc >/dev/null; rm -f /tmp/x-pub.asc /tmp/x-sec.asc /tmp/s-pub.asc
ok "UPDATE_KEY site or any" '$OTR/save-config.sh "$T" --print >/dev/null 2>&1; printf "UPDATE_KEY=Sito\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_KEY=site" &&
  printf "UPDATE_KEY=garbage\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_KEY=any"'
ok "UPDATE_FROM share needs a management folder (with no credentials file: the account case is in settings-tests)" 'CF=$(. $OTR/lib/secrets.sh; secret_path smb.cred); [ -f "$CF" ] && mv "$CF" "$CF.k"; ! check x "$(printf "UPDATE_FROM=share
MGMT_SHARE=
")"; r=$?; [ -f "$CF.k" ] && mv "$CF.k" "$CF"; [ $r = 0 ]'
# UPDATE_TO: one version, also an older one (pilot groups, going back)
ok "UPDATE_TO latest or a version" 'printf "UPDATE_TO=Ultima\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_TO=latest" && printf "UPDATE_TO=0.1.20\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_TO=0.1.20" && ! check x "UPDATE_TO=0.1 20!"'
to(){ sed -i '/^UPDATE_TO=/d' $OTR_CONF; [ -n "$1" ] && echo "UPDATE_TO=$1" >> $OTR_CONF; rm -rf $U/pkg-* $U/attempts-*; }
version_index(){ mkdir -p /tmp/share/updates/versions; cp /tmp/r/LATEST.txt /tmp/share/updates/versions/$1.txt; cp /tmp/r/LATEST.txt.sig /tmp/share/updates/versions/$1.txt.sig; cp /tmp/r/*.tar.gz /tmp/share/updates/; }
release 0.3.1 p@example.invalid /tmp/r; version_index 0.3.1; echo 0.3.3 > $OTR/VERSION
to 0.3.1; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO older than the installed version: going back" 'grep -q "^found 0.3.1 (share, UPDATE_TO=0.3.1): going back from 0.3.3, install started" $U/status &&
  [ -f $U/pkg-0.3.1/install.sh ] && grep -q "going back from 0.3.3 to 0.3.1" $OTR_EVENTS'
to 0.3.0; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO a version not in the folder: said, nothing installed" 'grep -q "^UPDATE_TO=0.3.0: this version is not in the management folder" $U/status && [ ! -d $U/pkg-0.3.0 ]'
cp /tmp/share/updates/versions/0.3.1.txt /tmp/share/updates/versions/0.3.0.txt; cp /tmp/share/updates/versions/0.3.1.txt.sig /tmp/share/updates/versions/0.3.0.txt.sig; $OTR/auto-update.sh check /tmp/share
ok "share, an index under the name of another version is ignored" 'grep -q "^IGNORED: UPDATE_TO=0.3.0 but the index found is for 0.3.1" $U/status && [ ! -d $U/pkg-0.3.1 ]'
release 0.3.3 p@example.invalid /tmp/r; version_index 0.3.3; to 0.3.3; $OTR/auto-update.sh check /tmp/share
ok "UPDATE_TO the installed version: up to date, nothing newer" 'grep -q "^up to date: 0.3.3 (share, UPDATE_TO=0.3.3" $U/status'
to 0.1.5; $OTR/auto-update.sh check /tmp/share
ok "UPDATE_TO below the first version that knows it: refused" 'grep -q "^IGNORED: UPDATE_TO=0.1.5, going back is possible to 0.2.0 or later" $U/status'
export OTR_UPDATE_TAG_URL=file:///tmp/otr-tags/v%s
release 0.3.1 p@example.invalid /tmp/otr-tags/v0.3.1; release 0.4.0 p@example.invalid /tmp/otr-release
to ""; github_check; rm -rf $U/pkg-* $U/attempts-*
to 0.3.1; $OTR/auto-update.sh check-github
ok "github: a changed UPDATE_TO is asked at once, the release v<version> is taken" 'grep -q "^found 0.3.1 (github, UPDATE_TO=0.3.1): going back from 0.3.3" $U/status && [ -f $U/pkg-0.3.1/install.sh ]'
release 0.3.1 s@example.invalid /tmp/otr-tags/v0.3.1; to 0.3.1; github_check
ok "github: the release of one version needs the project signature too" '[ "$REL_OK" = 1 ] && grep -q "^IGNORED: invalid signature" $U/status'
unset OTR_UPDATE_TAG_URL; rm -rf /tmp/otr-tags /tmp/r
# going back puts back the .deb of that version (install.sh alone installs only newer ones)
dummy(){ local d; d=$(mktemp -d); mkdir -p $d/DEBIAN; printf 'Package: otr-dummy\nVersion: %s\nArchitecture: all\nMaintainer: t <t@example.invalid>\nDescription: test\n' "$1" > $d/DEBIAN/control; dpkg-deb -b $d "$2" >/dev/null; }
dummy 2.0 /tmp/otr-dummy-2.deb; dpkg -i /tmp/otr-dummy-2.deb >/dev/null 2>&1
# (its install.sh puts its VERSION in place, as the real one does: the version running from then on)
rm -rf $U/pkg-0.3.1; mkdir -p $U/pkg-0.3.1/debs; printf '#!/bin/bash\ncp VERSION /opt/openthinrdp/VERSION\n' > $U/pkg-0.3.1/install.sh; echo 0.3.1 > $U/pkg-0.3.1/VERSION; dummy 1.0 $U/pkg-0.3.1/debs/otr-dummy_1.0_all.deb
echo "0.3.0 0.2.9 " > /run/openthinrdp-update-offer; echo notes > /run/openthinrdp-update-notes
$OTR/auto-update.sh install 0.3.1 downgrade
ok "going back: the older .deb of the package is put back, the version recorded" '[ "$(dpkg-query -W -f "\${Version}" otr-dummy)" = 1.0 ] && [ "$(cat $OTR_LIB/update-version)" = 0.3.1 ] &&
  [ "$(cat $OTR/VERSION)" = 0.3.1 ] && grep -q "^up to date: 0.3.1" $U/status'
ok "an install done: the offer waiting for the screen (of before it) is gone" '[ ! -f /run/openthinrdp-update-offer ] && [ ! -f /run/openthinrdp-update-notes ]'
# the kiosk never asks for an offer that is not newer than the version running (installed another way meanwhile)
uq(){ rm -f $OTR_KRUN/openthinrdp-update-declined; ( kload; otr_lang_load "$OTR/lang/en.txt"; ui(){ echo ASKED; return ${UQRC:-0}; }; ev(){ echo "EV $*"; }; update_install(){ echo "INSTALL $1"; }
  echo "$1 0.2.0 $2" > /run/openthinrdp-update-offer; : > /run/openthinrdp-update-notes; update_question ) 2>/dev/null; }
rm -f $OTR_KRUN/openthinrdp-update-declined $OTR_KRUN/openthinrdp-update-accepted
ok "kiosk: an offer of an older or the same version as the one running is never asked, a newer one is" '[ -z "$(uq 0.3.0)" ] && [ -z "$(uq 0.3.1 0.3.0)" ] && [ "$(uq 0.3.2 | head -1)" = ASKED ] && [ "$(uq 0.10.0 0.4.0 | head -1)" = ASKED ]'
# no screen to ask on (ui gives UI_NONE, 125): a normal update installs as after 30 s without an answer, a major
# one is not installed until the next start; never read as "not now" or as a yes
ok "kiosk: without a screen a normal update installs, a major one waits for the next start" 'o=$(UQRC=125 uq 0.3.2) && echo "$o" | grep -qx "INSTALL 0.3.2" &&
  [ ! -f $OTR_KRUN/openthinrdp-update-declined ] && o=$(UQRC=125 uq 0.3.2 0.3.0) && ! echo "$o" | grep -q INSTALL &&
  echo "$o" | grep -q "^EV software update 0.3.2 (major) not installed: nobody can be asked" && [ -f $OTR_KRUN/openthinrdp-update-declined ] && o=$(UQRC=0 uq 0.3.2) && ! echo "$o" | grep -q INSTALL &&
  o=$(UQRC=70 uq 0.3.2) && echo "$o" | grep -qx "INSTALL 0.3.2"'
# the notes file missing: the failed redirect of the screen must never be read as the button "Get" (code 1)
unq(){ rm -f $OTR_KRUN/openthinrdp-update-declined; ( kload; otr_lang_load "$OTR/lang/en.txt"; ui(){ echo ASKED; return 0; }; ev(){ echo "EV $*"; }; update_install(){ echo "INSTALL $1"; }
  echo "$1 0.2.0 $2" > /run/openthinrdp-update-offer; rm -f /run/openthinrdp-update-notes; update_question ) 2>/dev/null; }
ok "kiosk: notes of an update missing: the screen is still asked and nothing is installed without a yes (normal and major)" 'o=$(unq 0.3.2 0.3.0) && echo "$o" | grep -qx ASKED && ! echo "$o" | grep -q INSTALL &&
  o=$(unq 0.3.2) && echo "$o" | grep -qx ASKED && ! echo "$o" | grep -q INSTALL'
rm -f /run/openthinrdp-update-offer /run/openthinrdp-update-notes $OTR_KRUN/openthinrdp-update-declined
# going back on a device of another architecture: only its own .deb (debs/<arch>/), never the other one
dummy 2.0 /tmp/otr-dummy-2.deb; dpkg -i /tmp/otr-dummy-2.deb >/dev/null 2>&1
darch(){ local d; d=$(mktemp -d); mkdir -p $d/DEBIAN; printf 'Package: otr-dummy\nVersion: %s\nArchitecture: %s\nMaintainer: t <t@example.invalid>\nDescription: test\n' "$1" "$2" > $d/DEBIAN/control; dpkg-deb -b $d "$3" >/dev/null; }
rm -rf $U/pkg-0.3.1; mkdir -p $U/pkg-0.3.1/debs/amd64 $U/pkg-0.3.1/debs/arm64; printf '#!/bin/bash\nexit 0\n' > $U/pkg-0.3.1/install.sh
darch 1.5 amd64 $U/pkg-0.3.1/debs/amd64/otr-dummy_1.5_amd64.deb; darch 1.0 arm64 $U/pkg-0.3.1/debs/arm64/otr-dummy_1.0_arm64.deb
echo "stand-in-package" > $OTR_LIB/packages-missing; $OTR/auto-update.sh install 0.3.1 downgrade
ok "an install that left packages missing says so in its status at once, not only at the next check" 'grep -q "^up to date: 0.3.1 .*DEGRADED: missing packages stand-in-package" $U/status'
rm -f $OTR_LIB/packages-missing
ok "going back: the .deb of this architecture in debs/<arch>/ is put back, the other one ignored" '[ "$(dpkg-query -W -f "\${Version}" otr-dummy)" = 1.5 ] && grep -q "^up to date: 0.3.1" $U/status'
dpkg -r otr-dummy >/dev/null 2>&1; rm -f /tmp/otr-dummy-2.deb; to ""
# --- post-quantum signatures (ML-DSA-65) next to the OpenPGP ones: throw-away keys of OpenSSL (lib/common.sh pq_check)
PQ=$(mktemp -d); for n in project site stranger; do openssl genpkey -algorithm ML-DSA-65 -out $PQ/$n.key 2>/dev/null; openssl pkey -in $PQ/$n.key -pubout -out $PQ/$n.pem 2>/dev/null; done
openssl genpkey -algorithm ed25519 -out $PQ/ed.key 2>/dev/null; openssl pkey -in $PQ/ed.key -pubout -out $PQ/ed.pem 2>/dev/null
pqs(){ bash /src/management/publish/sign-mldsa.sh "$1" "$2" >/dev/null 2>&1; }
pqclean(){ rm -rf $U/pkg-* $U/attempts-* $U/bad-signature; }
ok "ML-DSA: the OpenSSL of the device checks ML-DSA-65 signatures (pq_verify); a changed file, another key, an Ed25519 key fail" 'echo data > $PQ/m && pqs $PQ/site.key $PQ/m &&
  head -1 $PQ/m.mldsa | grep -qx "OTR-MLDSA65 1" && [ $(wc -l < $PQ/m.mldsa) = 2 ] && pq_verify $PQ/m $PQ/m.mldsa $PQ/site.pem && ! pq_verify $PQ/m $PQ/m.mldsa $PQ/stranger.pem &&
  pq_verify $PQ/m $PQ/m.mldsa $PQ/stranger.pem $PQ/site.pem && pq_key_ok $PQ/site.pem && ! pq_key_ok $PQ/ed.pem && echo more >> $PQ/m && ! pq_verify $PQ/m $PQ/m.mldsa $PQ/site.pem'
ok "ML-DSA: a signature made by Windows (CNG, the manager) verifies with the OpenSSL of the device, its key reads as ML-DSA-65" 'X=/src/tests/fixtures/mldsa; pq_key_ok $X/windows-cng-test-only.pem &&
  pq_verify $X/windows-cng-message $X/windows-cng-message.mldsa $X/windows-cng-test-only.pem &&
  [ "$(pq_fingerprint $X/windows-cng-test-only.pem)" = 31F60BB46E8A01132ACEAE28B75C07C821AF5C3DFE5D1376D21F2C331D48628C ] &&
  ! pq_verify $X/windows-cng-message $X/windows-cng-message.mldsa $PQ/site.pem'
ok "ML-DSA: a .mldsa without its header line, or cut short, is not good" 'echo data > $PQ/m && pqs $PQ/site.key $PQ/m && sed -n 2p $PQ/m.mldsa > $PQ/m.b && ! pq_verify $PQ/m $PQ/m.b $PQ/site.pem &&
  { echo "OTR-MLDSA65 1"; sed -n 2p $PQ/m.mldsa | cut -c5-; } > $PQ/m.c && ! pq_verify $PQ/m $PQ/m.c $PQ/site.pem && { echo "OTR-MLDSA65 2"; sed -n 2p $PQ/m.mldsa; } > $PQ/m.d &&
  ! pq_verify $PQ/m $PQ/m.d $PQ/site.pem'
ok "SIGN_PQ auto or required, never off" 'printf "SIGN_PQ=Required\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "SIGN_PQ=required" && printf "SIGN_PQ=off\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "SIGN_PQ=auto" && sed -n "s/^&fixed //p" $OTR/settings.schema | tr " " "\n" | grep -qx SIGN_PQ'
# the fleet of today: no post-quantum key on the device
pqclean; release 0.6.0 s@example.invalid /tmp/share/updates; printf 'OTR-MLDSA65 1\ngarbage\n' > /tmp/share/updates/LATEST.txt.mldsa; $OTR/auto-update.sh check /tmp/share
ok "no post-quantum key on the device (the devices of today): as before, a .mldsa is not even read" 'grep -q "^found 0.6.0 (share)" $U/status && [ ! -e $OTR_LIB/pq-required.share ] && [ -z "$(pq_required)" ] && [ ! -e $U/LATEST.txt.mldsa ]'
pqclean; printf 'SIGN_PQ=required\n' >> $OTR_CONF; $OTR/auto-update.sh check /tmp/share
ok "SIGN_PQ=required on a device without a post-quantum key: nothing taken, said" 'grep -q "^IGNORED: LATEST.txt (share): SIGN_PQ=required but this device has no post-quantum key" $U/status && [ ! -d $U/pkg-0.6.0 ]'
sed -i '/^SIGN_PQ=/d' $OTR_CONF
# the post-quantum site key, sent by the manager over SSH (site-key.sh install-pq)
ok "site-key.sh install-pq: an ML-DSA-65 public key installed, shown, logged" '[ "$($OTR/site-key.sh show-pq)" = none ] && $OTR/site-key.sh install-pq < $PQ/site.pem | grep -q "^OK-PQ=" &&
  [ "$($OTR/site-key.sh show-pq)" = "$(openssl pkey -pubin -in $PQ/site.pem -outform DER | sha256sum | cut -c1-64 | tr a-f A-F)" ] &&
  grep -q "post-quantum site key of the updates: $($OTR/site-key.sh show-pq) (was none)" $OTR_EVENTS && $OTR/site-key.sh install-pq < $PQ/site.pem | grep -q "already in place"'
ok "site-key.sh install-pq: a private key, an Ed25519 key or garbage refused, the key in place stays" '! $OTR/site-key.sh install-pq < $PQ/stranger.key >/dev/null &&
  ! $OTR/site-key.sh install-pq < $PQ/ed.pem >/dev/null && ! echo garbage | $OTR/site-key.sh install-pq >/dev/null && [ "$($OTR/site-key.sh show-pq)" = "$(pq_fingerprint $PQ/site.pem)" ]'
pqclean; release 0.6.1 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, with the post-quantum site key, no .mldsa ever seen: still taken (SIGN_PQ=auto)" 'grep -q "^found 0.6.1 (share)" $U/status && [ ! -e $OTR_LIB/pq-required.share ]'
pqclean; release 0.6.2 s@example.invalid /tmp/share/updates; pqs $PQ/stranger.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share: a .mldsa of another key is refused like a bad .sig" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -d $U/pkg-0.6.2 ] &&
  grep -q "update from share refused: its post-quantum signature" $OTR_EVENTS'
pqclean; pqs $PQ/site.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share: a good .mldsa of the site key taken, and from then on required on this channel" 'grep -q "^found 0.6.2 (share)" $U/status && [ -f $OTR_LIB/pq-required.share ] &&
  grep -q "post-quantum signature (share): a good one found, required from now on" $OTR_EVENTS && [ "$(pq_required)" = share ]'
cp /tmp/share/updates/LATEST.txt.mldsa $PQ/old.mldsa; pqclean; release 0.6.3 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share: the .mldsa taken away (back to the OpenPGP signature alone): refused" 'grep -q "^IGNORED: LATEST.txt (share): no post-quantum signature (.mldsa), and this device has had good ones" $U/status && [ ! -d $U/pkg-0.6.3 ]'
cp $PQ/old.mldsa /tmp/share/updates/LATEST.txt.mldsa; pqclean; $OTR/auto-update.sh check /tmp/share
ok "share: the good .mldsa of an older index next to a new one: refused" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -d $U/pkg-0.6.3 ]'
release 0.6.3 s@example.invalid /tmp/r; pqs $PQ/site.key /tmp/r/LATEST.txt; mkdir -p /tmp/share/updates/versions; cp /tmp/r/*.tar.gz /tmp/share/updates/
for x in "" .sig .mldsa; do cp /tmp/r/LATEST.txt$x /tmp/share/updates/versions/0.6.3.txt$x; done; to 0.6.3; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO: versions/<version>.txt.mldsa checked as LATEST.txt.mldsa" 'grep -q "^found 0.6.3 (share, UPDATE_TO=0.6.3)" $U/status'
rm /tmp/share/updates/versions/0.6.3.txt.mldsa; to 0.6.3; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO: its .mldsa taken away, refused" 'grep -q "^IGNORED: LATEST.txt (share): no post-quantum signature" $U/status && [ ! -d $U/pkg-0.6.3 ]'
to ""; cp $PQ/project.pem $OTR_PQ_PROJECT; printf 'UPDATE_KEY=site\n' >> $OTR_CONF; pqclean; release 0.6.4 s@example.invalid /tmp/share/updates; pqs $PQ/project.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site: a .mldsa of the project key is not enough" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status'
sed -i '/^UPDATE_KEY=/d' $OTR_CONF; pqclean; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=any: OpenPGP of the site with the ML-DSA of the project (two keys that do not belong together): refused" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -d $U/pkg-0.6.4 ]'
pqclean; pqs $PQ/site.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=any: OpenPGP and ML-DSA of the same signer (the site): taken" 'grep -q "^found 0.6.4 (share)" $U/status'
# GitHub: the project post-quantum key in the image
pqclean; release 0.7.0 p@example.invalid /tmp/otr-release; pqs $PQ/site.key /tmp/otr-release/LATEST.txt; github_check
ok "github: a .mldsa of the site key is not the project one: refused" 'grep -q "^IGNORED: LATEST.txt (github): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -e $OTR_LIB/pq-required.github ]'
pqclean; pqs $PQ/project.key /tmp/otr-release/LATEST.txt; github_check
ok "github: a good .mldsa of the project key taken, required from now on" 'grep -q "^found 0.7.0 (github)" $U/status && [ -f $OTR_LIB/pq-required.github ]'
reportrun
ok "the status file: the post-quantum keys, where a post-quantum signature is required, SIGN_PQ" 'grep -qx "SITE_KEY_PQ=$(pq_fingerprint $PQ/site.pem)" /run/openthinrdp-status.txt &&
  grep -qx "PROJECT_KEY_PQ=$(pq_fingerprint $PQ/project.pem)" /run/openthinrdp-status.txt && grep -qx "PQ_REQUIRED=github share" /run/openthinrdp-status.txt &&
  grep -qx "CFG_SIGN_PQ=auto" /run/openthinrdp-status.txt'
rm -f $OTR_PQ_PROJECT $OTR_PQ_SITE; pqclean; release 0.7.1 p@example.invalid /tmp/otr-release; github_check
ok "a device whose post-quantum keys are gone works on OpenPGP alone again (nothing to check with)" 'grep -q "^found 0.7.1 (github)" $U/status'
rm -f $OTR_LIB/pq-required.*; pqclean; rm -rf /tmp/otr-release /tmp/r; reportrun
ok "the status file without post-quantum keys: none" 'grep -qx "SITE_KEY_PQ=none" /run/openthinrdp-status.txt && grep -qx "PROJECT_KEY_PQ=none" /run/openthinrdp-status.txt && grep -qx "PQ_REQUIRED=" /run/openthinrdp-status.txt'
# the user of the device asked before the remote screen (REMOTE_CONSENT=ask): no yes = nothing starts
ok "REMOTE_CONSENT: ask or off" 'printf "REMOTE_CONSENT=chiedi\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "REMOTE_CONSENT=ask" && printf "REMOTE_CONSENT=x\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "REMOTE_CONSENT=off"'
ok "remote screen: with REMOTE_CONSENT=ask the question comes before x11vnc, and anything but a yes is ERROR=REFUSED" 'a=$(grep -n "cfg REMOTE_CONSENT)\" = ask" $OTR/remote-screen.sh | cut -d: -f1); b=$(grep -n "systemd-run --unit=\$U" $OTR/remote-screen.sh | cut -d: -f1); [ -n "$a" ] &&
  [ "$a" -lt "$b" ] && grep -q "ui.py\" ask " $OTR/remote-screen.sh && grep -q "\[ \$a = 0 \] || {.*ERROR=REFUSED\"; exit 8; }" $OTR/remote-screen.sh'
ok "ui.py: the question at the top (ask) compiles, a popup above the session, no keyboard focus" 'python3 -m py_compile $OTR/ui.py && grep -q "^if MODE == .ask.:" $OTR/ui.py &&
  sed -n "/^def run_ask():/,/sys.exit(code)/p" $OTR/ui.py | grep -q "WindowType.POPUP" && sed -n "/^def run_ask():/,/sys.exit(code)/p" $OTR/ui.py | grep -q "set_can_focus(False)"'
for l in en de fr it nl; do ok "lang $l: the question of the remote screen" "grep -q '^REMOTE_ASK_T = ' $OTR/lang/$l.txt && grep -q '^REMOTE_ASK = ' $OTR/lang/$l.txt && grep -q '^REMOTE_ASK_YES = ' $OTR/lang/$l.txt && grep -q '^REMOTE_ASK_NO = ' $OTR/lang/$l.txt"; done
# signed central configuration (CONFIG_SIGNED=required): a file of the folder only with the signature of the site key
ok "CONFIG_SIGNED: required or off" 'printf "CONFIG_SIGNED=Required\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "CONFIG_SIGNED=required" && printf "CONFIG_SIGNED=x\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "CONFIG_SIGNED=off"'
eval "$(sed -n '/^    SIGNED=0; \[ "\$(cfg CONFIG_SIGNED)" = required \]/,/^      \[ "\$(cat "\$m" 2>\/dev\/null)" = "\$t" \]/p' $OTR/lib/report-trust.sh | sed 's/^    //' | xne)"
printf 'TITLE=signed\n' > /tmp/sc.conf; gpg -q --batch --yes --local-user s@example.invalid --armor --detach-sign -o /tmp/sc.conf.sig /tmp/sc.conf
ok "signed configuration: a file signed with the site key taken, a changed one or one without signature not" 'SIGNED=1; signed_ok /tmp/sc.conf &&
  { echo "TITLE=evil" >> /tmp/sc.conf; ! signed_ok /tmp/sc.conf; } && { rm -f /tmp/sc.conf.sig; ! signed_ok /tmp/sc.conf; } && { SIGNED=0; signed_ok /tmp/sc.conf; }'
# --- the signed manifest of the central configuration (config\MANIFEST.conf): the part of report.sh that takes
# config\, run as it is, one round per call, its state kept in $MT between rounds
# (the bodies of the parts of report.sh, in the order it runs them)
CS=$(for p in trust lang settings ca keys; do sed -n "/^report_$p(){/,/^}/p" $OTR/lib/report-$p.sh | sed '1d;$d'; done)
mt(){ ( OTR_LIB=$MT/lib; OTR_LANG_USER=$MT/lib/lang; OTR_ETC=$MT/etc; OTR_PQ_SITE=$MT/etc/update-key-mldsa.pem; OTR_CONF=$MT/etc/conf; OTR_EVENTS=$MT/ev; MNT=$MT/share; H=thin1; CRED=/nonexistent; eval "$CS" ) >/dev/null 2>&1; }
mtnew(){ MT=$(mktemp -d); mkdir -p $MT/lib $MT/etc/ca $MT/share/config/groups/sales $MT/share/config/groups/admins; cp /etc/openthinrdp/update-key.asc $MT/etc/; : > $MT/etc/conf; : > $MT/ev; }
sgn(){ gpg -q --batch --yes --local-user s@example.invalid --armor --detach-sign -o "$1.sig" "$1"; }
put(){ printf "$2" > $MT/share/$1; rm -f $MT/share/$1.sig; [ "${3-}" = unsigned ] || sgn $MT/share/$1; }
mkman(){ local s=$1 c=$2 f; shift 2; { echo "# test"; echo FORMAT=1; echo SERIAL=$s; echo CONFIG_SIGNED=$c; for f in "$@"; do echo "FILE $(sha256sum < $MT/share/$f | cut -c1-64) $f"; done; } > $MT/share/config/MANIFEST.conf; sgn $MT/share/config/MANIFEST.conf; }
cc(){ sed -n "s/^TITLE=//p" $MT/lib/central-$1.conf 2>/dev/null; }
mtnew; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; put config/thin1.conf 'TITLE=host1\n'; mkman 100 required config/common.conf config/thin1.conf; mt
ok "manifest: a valid one is taken, its files taken by their sha256, signing required kept on the device" '[ "$(cc common)" = one ] && [ "$(cc host)" = host1 ] &&
  [ "$(cat $MT/lib/manifest.serial)" = 100 ] && [ -f $MT/lib/manifest.seen ] && [ -f $MT/lib/signed.required ]'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=evil\n'; put config/jobs.conf '0 3 * * * reboot\n'; mt
ok "manifest: a file with another sha256 than listed (even with its own .sig) and a file not listed are not taken, with the reason" '[ "$(cc common)" = one ] && [ ! -f $MT/lib/jobs.conf ] &&
  grep -q "config/common.conf is not the file the signed manifest lists (another sha256)" $MT/ev && grep -q "config/jobs.conf is not in the signed manifest" $MT/ev'
mkman 50 required config/common.conf config/thin1.conf config/jobs.conf; mt
ok "manifest: an older SERIAL is refused, and then nothing of config is taken, the last good copies stay" '[ "$(cc common)" = one ] && [ ! -f $MT/lib/jobs.conf ] &&
  [ "$(cat $MT/lib/manifest.serial)" = 100 ] && grep -q "manifest of the folder (config.MANIFEST.conf) not taken: older than the one already taken (SERIAL 50 < 100)" $MT/ev &&
  grep -q "signing required and no valid manifest in the folder: nothing taken" $MT/ev'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=two\n'; mkman 101 required config/common.conf config/thin1.conf config/jobs.conf; mt
ok "manifest: a newer one takes what it lists" '[ "$(cc common)" = two ] && [ -f $MT/lib/jobs.conf ] && [ "$(cat $MT/lib/manifest.serial)" = 101 ]'
rm $MT/share/config/jobs.conf*; mt
ok "manifest: a file listed but missing from the folder keeps its last copy, said" '[ -f $MT/lib/jobs.conf ] && grep -q "in the signed manifest but not in the folder, their last copies kept: config/jobs.conf" $MT/ev'
mkman 102 required config/common.conf config/thin1.conf; mt
ok "manifest: a file the manifest leaves out and the folder lacks is removed (removed by the manager)" '[ ! -f $MT/lib/jobs.conf ]'
rm $MT/share/config/MANIFEST.conf*; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=three\n'; mt
ok "manifest: a device that took one and finds none takes nothing, even files with a good .sig" '[ "$(cc common)" = two ]'
put config/groups/admins/_group.conf 'TITLE=admins\n'; cp $MT/share/config/thin1.conf $MT/share/config/groups/admins/thin1.conf; mkman 103 required config/common.conf config/thin1.conf config/groups/admins/_group.conf; mt
ok "manifest: a copy of the file of the device put in the folder of another group does not move it there" '[ ! -f $MT/lib/central-group.conf ] && [ "$(cc host)" = host1 ]'
rm -f $MT/share/config/groups/admins/thin1.conf
printf 'FORMAT=1\nSERIAL=104\nCONFIG_SIGNED=required\nrm -rf /\n' > $MT/share/config/MANIFEST.conf; sgn $MT/share/config/MANIFEST.conf; mt
ok "manifest: a line it does not know makes it invalid" 'grep -q "not taken: line 4 not understood" $MT/ev && [ "$(cat $MT/lib/manifest.serial)" = 103 ]'
mkman 105 required config/common.conf config/thin1.conf; echo "x" >> $MT/share/config/MANIFEST.conf; mt
ok "manifest: changed after it was signed, not taken" 'grep -q "not taken: not signed with the key of the site" $MT/ev && [ "$(cat $MT/lib/manifest.serial)" = 103 ]'
put config/common.conf 'CONFIG_SIGNED=off\nTITLE=free\n'; mkman 106 off config/common.conf config/thin1.conf; mt
ok "manifest: a valid one saying CONFIG_SIGNED=off turns signing off" '[ ! -f $MT/lib/signed.required ] && [ "$(cc common)" = free ]'
rm -rf $MT
# the manifest with its post-quantum signature (config\MANIFEST.conf.mldsa), checked once the device has the post-quantum site key
mtnew; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; put config/thin1.conf 'TITLE=host1\n'; mkman 100 required config/common.conf config/thin1.conf; printf 'OTR-MLDSA65 1\ngarbage\n' > $MT/share/config/MANIFEST.conf.mldsa; mt
ok "manifest, no post-quantum key on the device (the devices of today): as before, taken, its .mldsa not read" '[ "$(cc common)" = one ] && [ ! -f $MT/lib/pq-required.config ]'
cp $PQ/site.pem $MT/etc/update-key-mldsa.pem; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=two\n'; mkman 101 required config/common.conf config/thin1.conf; mt
ok "manifest, with the post-quantum site key: a bad .mldsa makes it invalid, nothing taken" '[ "$(cc common)" = one ] && grep -q "not taken: its post-quantum signature (.mldsa) is not good" $MT/ev && [ "$(cat $MT/lib/manifest.serial)" = 100 ]'
pqs $PQ/site.key $MT/share/config/MANIFEST.conf; mt
ok "manifest: with a good .mldsa taken, and from then on the configuration needs one" '[ "$(cc common)" = two ] && [ -f $MT/lib/pq-required.config ]'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=three\n'; mkman 102 required config/common.conf config/thin1.conf; rm -f $MT/share/config/MANIFEST.conf.mldsa; mt
ok "manifest: without its .mldsa after a good one, not taken, the last good settings stay" '[ "$(cc common)" = two ] && grep -q "not taken: no post-quantum signature (.mldsa), and this device has had good ones" $MT/ev'
rm -rf $MT
# before any manifest: the .mldsa of each file, as its .sig
mtnew; cp $PQ/site.pem $MT/etc/update-key-mldsa.pem; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; mt
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=two\n'; pqs $PQ/site.key $MT/share/config/common.conf; mt
ok "no manifest, the post-quantum site key: a file with a good .sig and .mldsa taken" '[ "$(cc common)" = two ] && [ -f $MT/lib/signed.required ] && [ -f $MT/lib/pq-required.config ]'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=three\n'; rm -f $MT/share/config/common.conf.mldsa; mt
ok "no manifest: then a file with its .sig but no .mldsa is refused, with the reason" '[ "$(cc common)" = two ] && grep -q "config/common.conf is signed, but no post-quantum signature (.mldsa)" $MT/ev'
rm -rf $MT
# before any manifest (a manager that writes none): every file with its .sig, and signing required sticks
mtnew; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; mt
ok "no manifest: a signed common.conf saying required makes signing sticky" '[ "$(cc common)" = one ] && [ -f $MT/lib/signed.required ] && [ ! -f $MT/lib/manifest.seen ]'
put config/common.conf 'TITLE=host1\n'; mt; put config/common.conf 'TITLE=unsigned\n' unsigned; mt
ok "no manifest: a signed host file put as common.conf no longer turns signing off (an unsigned one after it is still refused)" '[ "$(cc common)" = host1 ] && [ -f $MT/lib/signed.required ] &&
  grep -q "config/common.conf is not signed with the site key" $MT/ev'
put config/common.conf 'CONFIG_SIGNED=off\nTITLE=off\n'; mt
ok "no manifest: a common.conf signed with the key of the site saying CONFIG_SIGNED=off turns it off" '[ ! -f $MT/lib/signed.required ] && [ "$(cc common)" = off ] && grep -q "signing turned off by the signed common.conf" $MT/ev'
put config/common.conf 'TITLE=plain\n' unsigned; put config/jobs.conf '0 3 * * * reboot\n' unsigned; mt
ok "no signing: as before, every file taken, signed or not" '[ "$(cc common)" = plain ] && [ -f $MT/lib/jobs.conf ]'
rm -rf $MT
# the pictures (branding.sh) with a manifest in force: only the listed one with its sha256, from a copy of root
python3 -c 'import zlib,struct
def c(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xffffffff)
for n,v in (("a",0),("b",255)): open("/tmp/otr-%s.png"%n,"wb").write(b"\x89PNG\r\n\x1a\n"+c(b"IHDR",struct.pack(">IIBBBBB",1,1,8,0,0,0,0))+c(b"IDAT",zlib.compress(bytes([0,v])))+c(b"IEND",b""))'
BM=$(mktemp -d); mkdir -p $BM/config/branding; cp /tmp/otr-b.png $BM/config/branding/logo.png; echo "$(sha256sum < /tmp/otr-a.png | cut -c1-64) config/branding/logo.png" > $BM/tab
OTR_CENTRAL_MODE=manifest OTR_MANIFEST=$BM/tab $OTR/branding.sh sync $BM
ok "branding with a manifest: a picture with another sha256 than listed is refused" '! cmp -s $B/logo.png /tmp/otr-b.png && grep -q "logo of the management folder REJECTED (common): not the file the signed manifest lists" $OTR_EVENTS'
cp /tmp/otr-a.png $BM/config/branding/logo.png; OTR_CENTRAL_MODE=manifest OTR_MANIFEST=$BM/tab $OTR/branding.sh sync $BM
ok "branding with a manifest: the listed picture taken; listed and missing, it stays" 'cmp -s $B/logo.png /tmp/otr-a.png && rm $BM/config/branding/logo.png &&
  OTR_CENTRAL_MODE=manifest OTR_MANIFEST=$BM/tab $OTR/branding.sh sync $BM && cmp -s $B/logo.png /tmp/otr-a.png'
{ cat /tmp/otr-b.png; echo c; } > $BM/config/branding/logo.png; OTR_CENTRAL_MODE=sig OTR_SIGN_KEY=/nonexistent $OTR/branding.sh sync $BM   # another file: a refusal is said once per file
ok "branding with signing required and no manifest yet: a picture without its signature is refused (as a settings file), the one in use stays" 'cmp -s $B/logo.png /tmp/otr-a.png &&
  grep -q "logo of the management folder REJECTED (common): not signed with the key of the site" $OTR_EVENTS'
$OTR/branding.sh sync $BM; rm -rf $BM /tmp/otr-a.png /tmp/otr-b.png
ok "branding: the picture is checked and used from a copy of root, not read twice from the folder" 'grep -qF "cp \"\$m/\$rel\" \"\$P/\$f.png\"" $OTR/branding.sh && grep -qF "png_ok \"\$src\"" $OTR/branding.sh'
unset -f mt mtnew sgn put mkman cc
rm -f /tmp/sc.conf /tmp/sc.conf.sig
# major updates: LATEST.txt names the newest one (major=); crossing it needs UPDATE_MAJOR, written by the manager
ok "UPDATE_MAJOR a version or empty" 'check x "UPDATE_MAJOR=0.4.1" && check x "UPDATE_MAJOR=" && ! check x "UPDATE_MAJOR=0.4 1!"'
echo 0.4.0 > $OTR/VERSION; release 0.4.2 p@example.invalid /tmp/share/updates 0.4.1; $OTR/auto-update.sh check /tmp/share
ok "major update, managed: crossing it without UPDATE_MAJOR from the manager, not installed (nor unpacked at every check)" 'grep -q "^found 0.4.2 (share): major update (0.4.1), installed once it is released from the manager" $U/status &&
  [ ! -f $U/attempts-0.4.2 ] && [ ! -f /run/openthinrdp-update-offer ] && [ ! -d $U/pkg-0.4.2 ]'
echo UPDATE_MAJOR=0.4.0 >> $OTR_CONF; $OTR/auto-update.sh check /tmp/share
ok "major update, managed: an older UPDATE_MAJOR is not enough" 'grep -q "major update (0.4.1), installed once it is released" $U/status && [ ! -f $U/attempts-0.4.2 ]'
sed -i '/^UPDATE_MAJOR=/d' $OTR_CONF; echo UPDATE_MAJOR=0.4.1 >> $OTR_CONF; $OTR/auto-update.sh check /tmp/share
ok "major update, managed: released by the manager (UPDATE_MAJOR), installed" 'grep -q "^found 0.4.2 (share): install started" $U/status'
sed -i '/^UPDATE_MAJOR=/d' $OTR_CONF; rm -rf $U/pkg-* $U/attempts-*; echo 0.4.1 > $OTR/VERSION; rm -f /tmp/sdrun.att; $OTR/auto-update.sh check /tmp/share
ok "major update already installed: the next ones install by themselves" 'grep -q "^found 0.4.2 (share): install started" $U/status'
ok "the attempt is counted before systemd-run starts the install (its failure message reads the count)" '[ -s /tmp/sdrun.att ]'
rm -rf $U/pkg-* $U/attempts-*; : > /tmp/sdrun.fail; $OTR/auto-update.sh check /tmp/share; rm -f /tmp/sdrun.fail
ok "an install systemd does not start uses up no attempt, and is said" 'grep -q "^ERROR 0.4.2: the install could not be started (systemd-run)" $U/status && [ ! -f $U/attempts-0.4.2 ]'
rm -rf $U/pkg-* $U/attempts-*; echo 0.4.2 > $OTR/VERSION; echo "stand-in-package" > $OTR_LIB/packages-missing; touch $U/packages-retry; $OTR/auto-update.sh check /tmp/share
ok "an update that left packages missing says so in its status (DEGRADED)" 'grep -q "^up to date: 0.4.2 .*DEGRADED: missing packages stand-in-package" $U/status'
rm -f $OTR_LIB/packages-missing $U/packages-retry
r=0; for a in "install ../x" "install 1.0 sideways"; do $OTR/auto-update.sh $a >/dev/null 2>&1 && r=1; done
ok "auto-update.sh install refuses a version that is not a version, and a mode that is not downgrade" '[ $r = 0 ]'
rm -rf $U/pkg-* $U/attempts-*; echo 0.4.0 > $OTR/VERSION; mv $OTR_LIB/central-common.conf /tmp/cc2; $OTR/auto-update.sh check /tmp/share
ok "major update, no management folder: offered on the device as a major one" 'grep -q "asked on the device at the sign-in, major update$" $U/status && [ "$(cat /run/openthinrdp-update-offer)" = "0.4.2 0.4.0 0.4.1" ]'
mv /tmp/cc2 $OTR_LIB/central-common.conf; rm -rf $U/pkg-* $U/attempts-* /run/openthinrdp-update-offer /run/openthinrdp-update-notes /tmp/share/updates
if [ -f /tmp/cc.keep ]; then mv /tmp/cc.keep $OTR_LIB/central-common.conf; else rm -f $OTR_LIB/central-common.conf; fi
rm -f /usr/local/bin/systemd-run /tmp/sdrun.args /tmp/sdrun.att
# the update question only without central settings, at every round of the sign-in loop; the sign-in screen drawn again
# when an offer comes (form_sig: what the screen showing was drawn from, the watcher compares)
ok "kiosk: the update question only without central settings, at every sign-in round; the form redrawn for an offer" '( kload; mv $OTR_LIB/central-common.conf /tmp/cc.m 2>/dev/null; ! managed &&
  echo x=1 > $OTR_LIB/central-common.conf && managed; r=$?; rm -f $OTR_LIB/central-common.conf; mv /tmp/cc.m $OTR_LIB/central-common.conf 2>/dev/null; [ $r = 0 ] ) &&
  sed -n "/^start_update_check(){/,/^}/p" $KSH | grep -qF "  if managed || [ \"\$u\" = off ]; then return 0; fi" && sed -n "/^sign_in_loop(){/,/^}/p" $KSH | grep -qx "    update_question" &&
  ( kload; rm -f /run/openthinrdp-update-offer; a=$(form_sig); echo "0.9.9 0.4.3" > /run/openthinrdp-update-offer; b=$(form_sig); rm -f /run/openthinrdp-update-offer; [ "$a" != "$b" ] && [ -n "$a" ] )'

# --- packages by architecture (lib/common.sh): the package list and the .deb files of an update package
PL=/src/image/lb/packages.list
ok "package list on amd64: GRUB, shim and the Intel driver, nothing of the Raspberry Pi" 'pkg_list amd64 $PL | grep -qx grub-efi-amd64-signed && pkg_list amd64 $PL | grep -qx shim-signed &&
  pkg_list amd64 $PL | grep -qx intel-media-va-driver && ! pkg_list amd64 $PL | grep -qx raspi-firmware && ! pkg_list amd64 $PL | grep -q "^#"'
ok "package list on arm64: the Pi firmware and kernel, nothing of the PC" 'pkg_list arm64 $PL | grep -qx raspi-firmware && pkg_list arm64 $PL | grep -qx linux-image-arm64 &&
  ! pkg_list arm64 $PL | grep -qE "^(grub|shim|intel-|firmware-intel|firmware-sof)"'
ok "package list: what is not tied to an architecture is in both" '( for a in amd64 arm64; do pkg_list $a $PL | grep -qx xserver-xorg && pkg_list $a $PL | grep -qx openssh-server && pkg_list $a $PL | grep -qx firmware-realtek || exit 1; done )'
ok "package list: #nif, and #if with more architectures" 'printf "a\n#if ARCHITECTURES arm64 armhf\nb\n#endif\n#nif ARCHITECTURES arm64\nc\n#endif\nd\n" > /tmp/pl &&
  [ "$(pkg_list armhf /tmp/pl | tr "\n" " ")" = "a b c d " ] && [ "$(pkg_list arm64 /tmp/pl | tr "\n" " ")" = "a b d " ] && [ "$(pkg_list amd64 /tmp/pl | tr "\n" " ")" = "a c d " ]'
PD=/tmp/pd; rm -rf $PD; mkdir -p $PD/debs/amd64 $PD/debs/arm64
darch 1 all $PD/debs/x_all.deb; darch 1 amd64 $PD/debs/site_amd64.deb; darch 1 amd64 $PD/debs/amd64/f_amd64.deb; darch 1 arm64 $PD/debs/arm64/f_arm64.deb
ok "debs of an update package on amd64: its own and the ones for all" '[ "$(OTR_ARCH=amd64 pkg_debs $PD | xargs -n1 basename | sort | tr "\n" " ")" = "f_amd64.deb site_amd64.deb x_all.deb " ]'
ok "debs of an update package on arm64: never an amd64 one" '[ "$(OTR_ARCH=arm64 pkg_debs $PD | xargs -n1 basename | sort | tr "\n" " ")" = "f_arm64.deb x_all.deb " ]'
ok "x11-tools: xrandr, xset and xhost are openthinrdp-x11-tools in both images and every update, x11-xserver-utils is not in the image" '! grep -qx "x11-xserver-utils" /src/image/lb/packages.list &&
  grep -q "x11-tools/build-deb.sh" /src/image/build.sh && grep -q "ARCH=arm64 \"\$HERE/x11-tools/build-deb.sh\"" /src/image/build-rpi.sh &&
  grep -qx "echo openthinrdp-x11-tools >> config/package-lists/openthinrdp-site.list.chroot" /src/image/lb/inside.sh && grep -q "out/x11-tools/.*-arm64/\*.deb" /src/image/rpi/customize.sh &&
  grep -q "for x in \"\${FRDPA\[@\]}\" \"\${X11T\[@\]}\"; do" /src/management/publish/make-update.sh && grep -q "apt_drop_orphans \"\$ORPH\"" /src/management/publish/install.sh &&
  grep -q "^Conflicts: x11-xserver-utils" /src/image/x11-tools/inside-deb.sh'
SL=$( . /src/image/common.sh; dpkg_slim zh_CN.UTF-8 )
ok "images: one dpkg filter for both (image/common.sh), the languages en, it and both forms of the locale kept, licenses kept" '[ "$(grep -c "^path-include=/usr/share/locale/" <<< "$SL")" = 5 ] &&
  grep -qx "path-include=/usr/share/locale/zh_CN/\*" <<< "$SL" && grep -qx "path-include=/usr/share/locale/zh/\*" <<< "$SL" && grep -qx "path-include=/usr/share/doc/\*/copyright" <<< "$SL" &&
  grep -qx "path-exclude=/usr/share/doc/\*" <<< "$SL" && grep -q "^dpkg_slim \"\$LOCALE\" >" /src/image/lb/inside.sh && grep -q "^dpkg_slim \"\$LOCALE\" >" /src/image/rpi/inside.sh &&
  [ "$(grep -l "^get()\|^rgb()" -r /src/image)" = /src/image/common.sh ]'
ok "install.sh takes the package list and the .deb files by architecture" 'grep -q "pkg_list \"\$ARCH\" packages.list" /src/management/publish/install.sh &&
  grep -q "DEBS=\$(pkg_debs .)" /src/management/publish/install.sh && bash -n /src/management/publish/install.sh'
rm -rf $PD /tmp/pl
# one place checks a release index: the signature, the post-quantum one, its fields (lib/update-fetch.sh), for the updater of
# the device and for the step through 0.4.4 (update-bridge.sh, which runs from its package on a device of before 0.4.3: it takes the
# library of that package, never the one installed)
ok "release index: auto-update.sh and update-bridge.sh check it with the same two functions; the bridge sources the library of its own package" '! cat $OTR/auto-update.sh $OTR/update-bridge.sh | grep -v "^[[:space:]]*#" | grep -qE "sig_verify|pq_check|pq_key_ok" &&
  grep -q "^ *upd_verify_index get" $OTR/auto-update.sh $OTR/update-bridge.sh && grep -q "upd_index_fields" $OTR/auto-update.sh $OTR/update-bridge.sh &&
  grep -qxF ". \"\$HERE/lib/update-fetch.sh\"" $OTR/update-bridge.sh && ! grep -v "^[[:space:]]*#" $OTR/update-bridge.sh | grep -q "/opt/openthinrdp/lib\|\$OTR/lib" &&
  grep -q "^HERE=\$(cd \"\$(dirname \"\$0\")\" && pwd)" $OTR/update-bridge.sh && grep -q "bash rootfs/opt/openthinrdp/update-bridge.sh \"\$BRIDGE\"" /src/management/publish/install.sh'
ui=/tmp/ui.idx; printf 'version=1.2.3\nfile=openthinrdp-update-1.2.3.tar.gz\nsha256=%s\n' "$(printf x | sha256sum | cut -c1-64)" > $ui
ok "release index fields: version, package and hash read, anything else than a name, a .tar.gz and 64 hex digits refused" '( . $OTR/lib/update-fetch.sh; upd_index_fields $ui && [ "$UPD_V $UPD_F" = "1.2.3 openthinrdp-update-1.2.3.tar.gz" ] && [ ${#UPD_H} = 64 ] &&
  ! { sed "s/^version=.*/version=1 2/" $ui > $ui.b; upd_index_fields $ui.b; } && ! { sed "s/^file=.*/file=..\/x.tar.gz/" $ui > $ui.b; upd_index_fields $ui.b; } &&
  ! { sed "s/^file=.*/file=x.zip/" $ui > $ui.b; upd_index_fields $ui.b; } && ! { sed "s/^sha256=\(.\{63\}\).*/sha256=\1/" $ui > $ui.b; upd_index_fields $ui.b; } && ! upd_index_fields /nonexistent )'
rm -f $ui $ui.b
# upd_verify_index with stand-ins for the checks themselves (tested with the real keys above): its order and its answers
ok "release index: a bad signature ends it before anything post-quantum is fetched (1); a bad post-quantum one is 3; no answer for it is said in UPD_PQ_RC; no key, nothing fetched" '( . $OTR/lib/update-fetch.sh; d=$(mktemp -d); echo x > $d/LATEST.txt; KS=(k1); PS=(p1); GOT=""
  get(){ GOT+="$1 "; [ "${GETRC:-0}" = 0 ] && echo got > "$2"; return ${GETRC:-0}; }
  sig_verify(){ [ "${SIGOK:-1}" = 1 ]; }; pq_key_ok(){ [ "${PQKEY:-1}" = 1 ]; }; pq_check(){ PQWHY="no good"; [ "${PQOK:-1}" = 1 ]; }
  upd_verify_index get versions/1.2.txt github $d KS PS; a=$?; ga=$GOT; GOT=""
  SIGOK=0 upd_verify_index get LATEST.txt github $d KS PS; b=$?; gb=$GOT; GOT=""
  PQOK=0 upd_verify_index get LATEST.txt github $d KS PS; c=$?; GOT=""
  GETRC=1 upd_verify_index get LATEST.txt github $d KS PS; e=$?; erc=$UPD_PQ_RC; GOT=""
  PQKEY=0 upd_verify_index get LATEST.txt share $d KS PS; f=$?; gf=$GOT; frc=$UPD_PQ_RC; rm -rf $d
  [ $a = 0 ] && [ "$ga" = "versions/1.2.txt.sig versions/1.2.txt.mldsa " ] && [ $b = 1 ] && [ "$gb" = "LATEST.txt.sig " ] && [ $c = 3 ] && [ $e = 0 ] && [ $erc = 1 ] && [ $f = 0 ] && [ "$gf" = "LATEST.txt.sig " ] && [ $frc = 0 ] )'
