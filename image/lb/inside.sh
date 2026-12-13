#!/bin/bash
# Runs inside a debian:trixie container (build.sh): assembles the live-build configuration and builds the ISO.
set -euo pipefail
B=/build; S=$B/site
export DEBIAN_FRONTEND=noninteractive
# squashfs-tools: the firmware squashfs and the checks of the ISO run here, not in the chroot (live-build has its own there)
apt-get update -qq && apt-get install -y -qq live-build squashfs-tools >/dev/null
# The stick keeps its settings on a partition of its own (persist.sh), and that needs the image mounted from a
# partition: live-build's GPT for GRUB splits the image around efi.img, no partition holds all of it, live-boot
# mounts the whole disk and the kernel then lets no partition of it be formatted or mounted. With GRUB as BIOS
# loader the layout becomes the one of Debian's own images: an MBR, partition 1 the whole image (mountable thanks
# to -partition_offset 16), the EFI partition appended after it. Only where GRUB is the BIOS loader (not arm64).
L=/usr/lib/live/build/binary_iso
grep -q -- '-efi-boot-part --efi-boot-image' $L && grep -q -- ' -isohybrid-gpt-basdat -isohybrid-apm-hfsplus' $L || { echo "live-build: binary_iso changed, check the ISO layout"; exit 1; }
sed -i -e 's|-efi-boot-part --efi-boot-image"|-partition_offset 16 -append_partition 2 0xef binary/boot/grub/efi.img"; OTR_MBR=1|' \
  -e 's|^\(\t*\)\(XORRISO_OPTIONS="${XORRISO_OPTIONS} -isohybrid-gpt-basdat -isohybrid-apm-hfsplus"\)|\1[ -n "${OTR_MBR:-}" ] \|\| \2|' $L
. "$S/build.conf"
V=$(cat $B/VERSION)
# live-build's firmware list includes two packages that download their firmware in the postinst: see the script
bash $B/image/lb/patch-chroot-firmware.sh
# The installer removes from the disk the packages of live/filesystem.packages-remove, which live-build writes as
# every package whose name OR VERSION differs between the end of the install pass and the end of the build. Any
# package a hook installs or upgrades lands there: in 0.4.1 the firmware the hook takes from trixie-backports, so
# disks installed from that ISO had no firmware at all (#266). OpenThinRDP has no live-only package (no
# *.list.chroot_live): the installed system is the live one, the list stays empty, and the build checks it below.
M=/usr/lib/live/build/binary_manifest
grep -q '^diff chroot.packages.live chroot.packages.install |' $M || { echo "live-build: binary_manifest changed, check the list of packages the installer removes"; exit 1; }
sed -i 's/^diff chroot.packages.live chroot.packages.install |/true |/' $M
get(){ sed -n "s/^$1=//p" "$S/site.conf" "$B/rootfs/opt/openthinrdp/defaults.conf" 2>/dev/null | grep -v '^$' | head -1; }
# #rrggbb -> "r, g, b" between 0 and 1, as Plymouth wants it
rgb(){ local h=${1#\#}
       awk -v h="$h" 'BEGIN{ for(i=0;i<3;i++){ x=substr(h,i*2+1,2); v=0; for(j=1;j<=2;j++){ c=index("0123456789abcdef", tolower(substr(x,j,1)))-1; v=v*16+c }; printf "%s%.3f", (i?", ":""), v/255 } }'; }
mkdir -p /lb && cd /lb
# an array, not $( ... ): the install options contain spaces and must reach lb config as ONE argument,
# otherwise the installer starts without the preseed and stops at the first question
CFG=(--distribution trixie --architectures amd64
  --archive-areas "main contrib non-free non-free-firmware" --backports true
  --debian-installer live --debian-installer-gui false --memtest none --loadlin false --win32-loader false
  # GRUB for both firmware types: PCs with a legacy BIOS (old thin clients) get the same menu as UEFI ones (our
  # entries, the 10 s timeout), not isolinux with Debian's
  --bootloaders "grub-pc,grub-efi"
  # FIRMWARE=all: every firmware package, so the image runs on any PC (the downloadable ISO);
  # FIRMWARE=thinclient: only the set in packages.list, ~600 MB less. The installer copy of the firmware is
  # never needed: the installation is offline. No recommended packages, fast compression.
  --firmware-chroot "$([ "${FIRMWARE:-all}" = thinclient ] && echo false || echo true)" --firmware-binary false --apt-recommends false
  --apt-indices false
  --chroot-squashfs-compression-type zstd --chroot-squashfs-compression-level 15
  --iso-volume "OpenThinRDP $V" --iso-application OpenThinRDP --image-name openthinrdp
  --bootappend-live "boot=live components persistence quiet splash loglevel=3 systemd.show_status=false username=kiosk noroot hostname=thinclient vt.global_cursor_default=0")
if [ "${AUTO_INSTALL:-yes}" = yes ]; then
  L=${LOCALE%%.*}
  # keymap= is the CONSOLE keymap of the installer, not the X11 layout of KEYBOARD (that one reaches the installed
  # system through /etc/default/keyboard, image/lb/hook.chroot): the console has no Chinese keymap, a Chinese keyboard
  # is a US one (XKB "cn" includes "us(basic)"), so it asks for us and does not fail on a name kbd does not have.
  KKEY=$KEYBOARD; case "$KKEY" in zh|cn) KKEY=us ;; esac
  CFG+=(--bootappend-install "auto=true priority=critical preseed/file=/cdrom/install/preseed.cfg language=${L%%_*} country=${L#*_} locale=$LOCALE keymap=$KKEY")
fi
# MIRROR / MIRROR_SECURITY (build.conf): your own Debian mirror, e.g. https://mirrors.ustc.edu.cn/debian, for a build
# from a place where deb.debian.org is slow. Empty = what live-build uses by default. Both the mirror that ends up in
# the image (--mirror-*) and the parent mirror the packages are fetched from (--parent-mirror-*, used by the debootstrap
# stage in live-build 2025: setting only the first left the bootstrap on deb.debian.org). The security archive has its
# own address, so it needs its own setting (MIRROR_SECURITY, e.g. https://mirrors.ustc.edu.cn/debian-security).
if [ -n "${MIRROR:-}" ]; then
  CFG+=(--mirror-bootstrap "$MIRROR" --mirror-chroot "$MIRROR" --mirror-binary "$MIRROR"
        --parent-mirror-bootstrap "$MIRROR" --parent-mirror-chroot "$MIRROR" --parent-mirror-binary "$MIRROR")
fi
if [ -n "${MIRROR_SECURITY:-}" ]; then
  CFG+=(--mirror-chroot-security "$MIRROR_SECURITY" --mirror-binary-security "$MIRROR_SECURITY"
        --parent-mirror-chroot-security "$MIRROR_SECURITY" --parent-mirror-binary-security "$MIRROR_SECURITY")
fi
lb config "${CFG[@]}"
C=config/includes.chroot
mkdir -p config/package-lists config/hooks/normal config/packages.chroot config/includes.binary/install \
  $C/etc/openthinrdp/ca $C/opt/openthinrdp/branding $C/usr/share/plymouth/themes/openthinrdp
cp $B/image/lb/packages.list config/package-lists/openthinrdp.list.chroot
# optional parts (build.conf): Chromium for the web button, extra firmware
{ [ "${INCLUDE_BROWSER:-no}" = yes ] && printf 'chromium\nfonts-liberation2\nfonts-noto-color-emoji\n'
  for f in ${EXTRA_FIRMWARE:-}; do echo "$f"; done; } > config/package-lists/openthinrdp-site.list.chroot
# no documentation, manuals or translations a thin client never shows (licenses and the build languages
# kept). In place before the packages are installed, and kept in the system for later updates.
# ${LOCALE%%.*} as well as ${LOCALE%%_*}: the gettext folder of a language is named after the whole locale (zh_CN,
# pt_BR), so "zh" alone kept no Chinese message at all and the system stayed English with LANG=zh_CN.UTF-8;
# the two-letter form keeps the folders of the languages that have only that (it, nl).
LANGS="en it ${LOCALE%%.*} ${LOCALE%%_*}"
mkdir -p config/includes.chroot_before_packages/etc/dpkg/dpkg.cfg.d $C/etc/dpkg/dpkg.cfg.d
{ echo "# OpenThinRDP: no documentation, manuals or translations on a thin client (licenses kept)"
  # quoted: these are dpkg patterns, the shell must not expand them against the build container
  printf 'path-exclude=%s\n' '/usr/share/doc/*' '/usr/share/man/*' '/usr/share/info/*' '/usr/share/help/*' \
    '/usr/share/locale/*' '/usr/lib/chromium/locales/*'
  echo "path-include=/usr/share/doc/*/copyright"; echo "path-include=/usr/share/locale/locale.alias"
  for l in $(echo $LANGS | tr ' ' '\n' | sort -u); do echo "path-include=/usr/share/locale/$l/*"; echo "path-include=/usr/lib/chromium/locales/$l*.pak"; done; } \
  > config/includes.chroot_before_packages/etc/dpkg/dpkg.cfg.d/01-openthinrdp-slim
cp config/includes.chroot_before_packages/etc/dpkg/dpkg.cfg.d/01-openthinrdp-slim $C/etc/dpkg/dpkg.cfg.d/
cp -a $B/rootfs/. $C/
# the texts: the one file of each language (translations/), which every program of OpenThinRDP reads
mkdir -p $C/opt/openthinrdp/lang && cp $B/translations/*.txt $C/opt/openthinrdp/lang/
echo "$V" > $C/opt/openthinrdp/VERSION
# site: settings, branding, certificates, credentials, keys, packages
[ -f $S/site.conf ] && cp $S/site.conf $C/etc/openthinrdp/site.conf
for f in logo splash; do if [ -f $S/$f.png ]; then cp $S/$f.png $C/opt/openthinrdp/branding/; else cp $B/image/branding/$f.png $C/opt/openthinrdp/branding/; fi; done
# the project's logo on its dark card for light site colours (lib/common.sh otr_image_splash); not with a site picture
[ -f $S/splash.png ] || cp $B/image/branding/splash-card.png $C/opt/openthinrdp/branding/
SPL=$( . $C/opt/openthinrdp/lib/common.sh; OTR=$C/opt/openthinrdp; otr_image_splash "$(get BG_TOP)" "$(get BG_BOTTOM)" )
cp "$SPL" $C/usr/share/plymouth/themes/openthinrdp/logo.png
cp $B/image/lb/plymouth/openthinrdp.plymouth $C/usr/share/plymouth/themes/openthinrdp/
sed -e "s/@TOP@/$(rgb "$(get BG_TOP)")/" -e "s/@BOTTOM@/$(rgb "$(get BG_BOTTOM)")/" $B/image/lb/plymouth/openthinrdp.script > $C/usr/share/plymouth/themes/openthinrdp/openthinrdp.script
# boot menu of the ISO: our menu files over live-build's templates (live system first, starting by itself), and a
# background with the splash on the site colors instead of the Debian one (live-build renders config/bootloaders/
# splash.svg for GRUB and isolinux)
mkdir -p config/bootloaders
cp -a $B/image/lb/bootloaders/grub-pc config/bootloaders/
SW=$(od -An -tu1 -j16 -N4 "$SPL" | awk '{print $1*16777216 + $2*65536 + $3*256 + $4}')
SH=$(od -An -tu1 -j20 -N4 "$SPL" | awk '{print $1*16777216 + $2*65536 + $3*256 + $4}')
IW=440; IH=$(( SH * IW / SW ))
{ printf '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="800" height="600" viewBox="0 0 800 600">\n'
  printf '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient></defs>\n' "$(get BG_TOP)" "$(get BG_BOTTOM)"
  printf '<rect width="800" height="600" fill="url(#g)"/>\n'
  printf '<image x="%d" y="%d" width="%d" height="%d" xlink:href="data:image/png;base64,%s"/>\n</svg>\n' $(( (800 - IW) / 2 )) $(( (330 - IH) / 2 )) $IW $IH "$(base64 -w0 "$SPL")"
} > config/bootloaders/splash.svg
cp $S/ca/*.crt $C/etc/openthinrdp/ca/ 2>/dev/null || true
for f in smb.cred update-key.asc update-key-mldsa.pem authorized_keys; do [ -f $S/$f ] && cp $S/$f $C/etc/openthinrdp/; done
cp $S/debs/*.deb config/packages.chroot/ 2>/dev/null || true
# FreeRDP with UDP (build.sh fetched or built it); the debug symbols in debug/ stay out of the image
if [ "$FREERDP_FROM" = openthinrdp ]; then
  . $B/image/freerdp/freerdp.conf
  cp /out/freerdp/$FREERDP_COMMIT/*.deb config/packages.chroot/
  echo freerdp3-x11 >> config/package-lists/openthinrdp-site.list.chroot
fi
# %q: the password hash is full of "$" and the hook sources this file (with %s the live system got a broken hash)
printf 'LOCALE=%q\nTIMEZONE=%q\nKEYBOARD=%q\nFREERDP_FROM=%q\nADMIN_PASSWORD_HASH=%q\n' "$LOCALE" "$TIMEZONE" "$KEYBOARD" "$FREERDP_FROM" "${ADMIN_PASSWORD_HASH:-}" > $C/etc/openthinrdp/build.env
cp $B/image/lb/hook.chroot config/hooks/normal/0100-openthinrdp.hook.chroot
# after live-build's own 1020-create-locales-files, which writes LANG=C.UTF-8 into /etc/default/locale. The locale is
# substituted here: the 0100 hook removes /etc/openthinrdp/build.env on purpose, so this one cannot read it.
# Only for an image in Chinese (#201): elsewhere the system keeps the C locale of live-build, which the scripts that
# read the numbers of other programs expect (a decimal comma under it_IT, for one)
[ "${LOCALE%%_*}" = zh ] && sed -e "s|@LOCALE@|$LOCALE|" $B/image/lb/locale.hook.chroot > config/hooks/normal/1030-openthinrdp-locale.hook.chroot
sed -e "s|@LOCALE@|$LOCALE|" -e "s|@KEYBOARD@|$KEYBOARD|" -e "s|@TIMEZONE@|$TIMEZONE|" \
  $B/image/lb/preseed.cfg.in > config/includes.binary/install/preseed.cfg
chmod +x config/hooks/normal/*.hook.chroot
# the cache of the base system (cache/bootstrap) copied by a normal user is no cache: its files belong to that user,
# and in the image to the kiosk account, uid 1000 (the ISO 0.3.7 at least). Such a cache is dropped and made again
if [ -d cache/bootstrap ] && [ -n "$(find cache/bootstrap -xdev ! -uid 0 -print -quit 2>/dev/null)" ]; then
  echo "cache/bootstrap has files not owned by root: made again"; rm -rf cache/bootstrap
fi
echo "=== lb build $(date)"
# lb build in its stages (bootstrap, chroot, installer, binary), to split the firmware off in between (0.4.3, #271).
# The firmware packages are about half of the system (1.1 of 2.3 GB in 0.4.2), and Debian's live installer copies
# filesystem.squashfs to the disk whole (a tar of it, nothing can be left out) before anything else can run: on a
# 4 GB flash disk that hardly fits, and left no room for updates. So the files of the firmware-* packages go into a
# squashfs of their own, live/firmware.squashfs: live-boot stacks every .squashfs of live/ (no .module file), so the
# live system has all of them as before, while the installer copies filesystem.squashfs only, and the end of the
# installation (preseed late_command, firmware.sh install) takes from firmware.squashfs just what the hardware of
# that device uses. Only the files of the firmware-* packages: /usr/lib/firmware also holds the microcode and
# wireless-regdb's regulatory.db, which stay. Paths are made /usr/lib/... (dpkg may list /lib/..., a link in trixie:
# a real lib/ in the firmware layer would hide that link in the live system).
lb bootstrap
lb chroot
FWL=/lb/firmware.files
dpkg-query --admindir=chroot/var/lib/dpkg -W -f '${db:Status-Status} ${Package}\n' 'firmware-*' | awk '$1 == "installed" {print $2}' \
  | xargs -r dpkg-query --admindir=chroot/var/lib/dpkg -L | sed -n 's|^/\(usr/\)\{0,1\}lib/firmware/|usr/lib/firmware/|p' | LC_ALL=C sort -u \
  | while IFS= read -r f; do if [ -L "chroot/$f" ] || [ -f "chroot/$f" ]; then printf '%s\n' "$f"; fi; done > $FWL
[ -s $FWL ] || { echo "ERROR: no firmware files found in the image"; exit 1; }
# mksquashfs -wildcards: the characters it would take as a pattern are escaped (an exclude names one file exactly)
mkdir -p config/rootfs && sed 's/[][*?\\]/\\&/g' $FWL > config/rootfs/excludes
rm -rf /lb/firmware.tree /lb/firmware.squashfs && mkdir -p /lb/firmware.tree
tar -C chroot -cf - --verbatim-files-from -T $FWL | tar -C /lb/firmware.tree -xf -
mksquashfs /lb/firmware.tree /lb/firmware.squashfs -comp zstd -Xcompression-level 15 -no-progress -all-root >/dev/null
rm -rf /lb/firmware.tree
echo "firmware split off: $(wc -l < $FWL) files, $(du -m /lb/firmware.squashfs | cut -f1) MB compressed"
# it goes into the ISO with a binary hook (after the image is made, before the checksums and the ISO itself)
printf '#!/bin/sh\nset -e\ncp /lb/firmware.squashfs live/firmware.squashfs\n' > config/hooks/normal/9000-openthinrdp-firmware.hook.binary
chmod +x config/hooks/normal/9000-openthinrdp-firmware.hook.binary
lb installer
lb binary
# and checked: the installer's image without a single firmware file, the firmware layer with all of them
[ -s binary/live/firmware.squashfs ] || { echo "ERROR: live/firmware.squashfs is missing from the ISO"; exit 1; }
FIN=$(unsquashfs -l binary/live/filesystem.squashfs 2>/dev/null | sed 's|^squashfs-root/||' | LC_ALL=C sort | LC_ALL=C comm -12 - $FWL | head -3 || true)
[ -z "$FIN" ] || { echo "ERROR: firmware files still in filesystem.squashfs: $FIN"; exit 1; }
[ "$(unsquashfs -l binary/live/firmware.squashfs 2>/dev/null | grep -c .)" -ge "$(wc -l < $FWL)" ] || { echo "ERROR: firmware.squashfs lacks files"; exit 1; }
# and the image is checked: outside /home no file may belong to a user account
BAD=$(find chroot -xdev -uid +999 ! -path 'chroot/home/*' ! -path 'chroot/var/log/openthinrdp/*' 2>/dev/null | head -5)
[ -z "$BAD" ] || { echo "ERROR: files of the image owned by a user account:"; echo "$BAD"; exit 1; }
# and the installer removes nothing from the disk (#266)
[ ! -e binary/live/filesystem.packages-remove ] || { echo "ERROR: the installer would remove these packages from the disk:"; cat binary/live/filesystem.packages-remove; exit 1; }
cp live-image-amd64.hybrid.iso /out/openthinrdp-$V.iso 2>/dev/null || cp openthinrdp*.iso /out/openthinrdp-$V.iso
# the list of the packages of the image, published with each ISO (name and version, one per line)
{ cp live-image-amd64.packages /out/openthinrdp-$V.packages.txt 2>/dev/null && [ -s /out/openthinrdp-$V.packages.txt ]; } \
  || dpkg-query --admindir=chroot/var/lib/dpkg -W -f '${Package}\t${Version}\n' > /out/openthinrdp-$V.packages.txt
cd /out && sha256sum openthinrdp-$V.iso > openthinrdp-$V.iso.sha256 && ls -lh
