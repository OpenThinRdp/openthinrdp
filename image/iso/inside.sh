#!/bin/bash
# Runs inside a privileged debian:trixie container (image/build.sh): the ISO. mmdebstrap makes the one system of the
# image (common.sh otr_rootfs); its squashfs is what the live stick runs and what the installer copies to the disk.
# GRUB starts it on both firmware types: with Debian's signed shim and GRUB on UEFI (Secure Boot), with GRUB's own
# boot sector on a classic BIOS.
set -euo pipefail
B=/build
S=$B/site
W=/iso
R=$W/root
I=$W/cd
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends mmdebstrap debian-archive-keyring ca-certificates \
  squashfs-tools xorriso mtools dosfstools grub-common grub-pc-bin grub-efi-amd64-bin grub-efi-amd64-signed \
  shim-signed librsvg2-bin >/dev/null
. "$S/build.conf"
V=$(cat "$B/VERSION")
. "$B/image/common.sh"
. "$B/image/check-firmware-split.sh"
site_colors
rm -rf "$W"
# the ISO has its name only once it is whole: a build cut or failed leaves no file that looks like one, nor the sum of
# the build before
ISO=/out/openthinrdp-$V.iso
rm -f "$ISO" "$ISO.sha256" "$ISO.part"
mkdir -p "$I/.disk" "$I/live" "$I/pool" "$I/EFI/boot" "$I/boot/grub/i386-pc" "$I/boot/grub/x86_64-efi"

echo "=== mmdebstrap $(date)"
# the packages of GRUB the installer puts on the disk (the one of the PC's firmware) go on the ISO. The device asks
# Debian's own mirrors, whatever mirror the image was built from
otr_rootfs amd64 "$R" \
  --customize-hook="chroot \"\$1\" sh -c 'apt-get update -qq && cd /tmp && apt-get download grub-pc grub-efi-amd64'" \
  --customize-hook="mv \"\$1\"/tmp/*.deb $I/pool/ && rm -f \"\$1\"/etc/apt/sources.list" \
  --customize-hook="cp $B/image/iso/debian.sources \"\$1\"/etc/apt/sources.list.d/"

# outside /home no file may belong to a user account
BAD=$(find "$R" -xdev -uid +999 ! -uid 65534 ! -path "$R/home/*" ! -path "$R/var/log/openthinrdp/*" | sed -n 1,5p)
[ -z "$BAD" ] || {
  echo "ERROR: files of the image owned by a user account:"
  echo "$BAD"
  exit 1
}
cp "$R"/boot/vmlinuz-* "$I/live/vmlinuz"
cp "$R"/boot/initrd.img-* "$I/live/initrd.img"
dpkg-query "--admindir=$R/var/lib/dpkg" -W -f '${Package}\t${Version}\n' >/out/openthinrdp-$V.packages.txt

# The firmware packages are about half of the system (about 1.1 of 2.3 GB): on a 4 GB flash disk, copied whole, they
# would leave no room for updates. Their files go into a squashfs of their own, live/firmware.squashfs: live-boot stacks
# every .squashfs of live/, so the live system has them all, while the installer copies filesystem.squashfs only, and
# then takes from firmware.squashfs what the hardware of that device uses (otr/firmware/from_stick.py). Only the
# files of the firmware-* packages: /usr/lib/firmware also holds the microcode and wireless-regdb's regulatory.db, which
# stay. Paths are made /usr/lib/... (dpkg may list /lib/..., a link in trixie: a real lib/ in the firmware layer would
# hide it).
echo "=== squashfs $(date)"
FWL=$W/firmware.files
dpkg-query "--admindir=$R/var/lib/dpkg" -W -f '${db:Status-Status} ${Package}\n' 'firmware-*' |
  awk '$1 == "installed" {print $2}' |
  xargs -r dpkg-query "--admindir=$R/var/lib/dpkg" -L | sed -n 's|^/\(usr/\)\{0,1\}lib/firmware/|usr/lib/firmware/|p' |
  LC_ALL=C sort -u |
  while IFS= read -r f; do if [ -L "$R/$f" ] || [ -f "$R/$f" ]; then printf '%s\n' "$f"; fi; done >$FWL
[ -s $FWL ] || {
  echo "ERROR: no firmware files found in the image"
  exit 1
}
mkdir "$W/firmware"
tar -C "$R" -cf - --verbatim-files-from -T "$FWL" | tar -C "$W/firmware" -xf -
squash() { mksquashfs "$@" -comp zstd -Xcompression-level 15 -no-progress >/dev/null; }
squash "$W/firmware" "$I/live/firmware.squashfs" -all-root
# mksquashfs -wildcards: the characters it would take as a pattern are escaped (an exclude names one file exactly)
sed 's/[][*?\\]/\\&/g' "$FWL" >$W/excludes
squash "$R" "$I/live/filesystem.squashfs" -wildcards -ef "$W/excludes"
fw_split_check "$FWL" "$I/live/filesystem.squashfs" "$I/live/firmware.squashfs"
echo "firmware split off: $(wc -l <$FWL) files, $(du -m "$I/live/firmware.squashfs" | cut -f1) MB compressed"

echo "=== ISO $(date)"
# the menu, over the splash on the colours of the site
LOGO=$(base64 -w0 "$R/usr/share/plymouth/themes/openthinrdp/logo.png") # in the text below a failure is not seen
rsvg-convert -o "$I/boot/grub/splash.png" <<SVG
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
  width="800" height="600" viewBox="0 0 800 600">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="$(get BG_TOP)"/><stop offset="1" stop-color="$(get BG_BOTTOM)"/>
</linearGradient></defs>
<rect width="800" height="600" fill="url(#g)"/>
<image x="180" y="0" width="440" height="330" preserveAspectRatio="xMidYMid meet"
  xlink:href="data:image/png;base64,$LOGO"/>
</svg>
SVG
cp "$B/image/iso/grub.cfg" "$B/image/iso/theme.txt" "$I/boot/grub/"
echo 'source /boot/grub/grub.cfg' >$I/boot/grub/loopback.cfg
cp /usr/share/grub/unicode.pf2 "$I/boot/grub/"
cp /usr/lib/grub/i386-pc/*.mod /usr/lib/grub/i386-pc/*.lst "$I/boot/grub/i386-pc/"
cp /usr/lib/grub/x86_64-efi/*.mod /usr/lib/grub/x86_64-efi/*.lst "$I/boot/grub/x86_64-efi/"
grub-mkimage -O i386-pc-eltorito -p /boot/grub -o "$I/boot/grub/grub_eltorito" biosdisk iso9660
# UEFI: Microsoft signs shim, Debian signs shim's GRUB of removable media, which looks for /.disk/info
echo "OpenThinRDP $V" >$I/.disk/info
echo "$COMMIT" >$I/.disk/commit
cp /usr/lib/shim/shimx64.efi.signed "$I/EFI/boot/bootx64.efi"
cp /usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed "$I/EFI/boot/grubx64.efi"
printf '%s\n' 'search --set=root --file /.disk/info' 'set prefix=($root)/boot/grub' \
  'configfile ($root)/boot/grub/grub.cfg' >$W/esp.cfg
ESP=$I/boot/grub/efi.img
mkfs.vfat -C "$ESP" "$(($(du -cbL "$I"/EFI/boot/*.efi | tail -1 | cut -f1) / 1024 + 512))" >/dev/null
mmd -i "$ESP" ::/EFI ::/EFI/boot ::/boot ::/boot/grub
mcopy -i "$ESP" "$I"/EFI/boot/*.efi ::/EFI/boot/
mcopy -i "$ESP" "$W/esp.cfg" ::/boot/grub/grub.cfg
# The layout of Debian's own live images: an MBR, partition 1 the whole image and mountable as such, the EFI partition
# appended. The stick keeps its settings on a partition of its own (otr/install/stick.py), which needs the image
# mounted from a partition of the stick: with a GPT the whole disk is mounted and no partition of it can be made or
# mounted.
xorriso -as mkisofs -r -J -l -V "OpenThinRDP $V" -A OpenThinRDP -o "$ISO.part" \
  --grub2-mbr /usr/lib/grub/i386-pc/boot_hybrid.img -partition_offset 16 --mbr-force-bootable -partition_cyl_align off \
  -append_partition 2 0xef "$ESP" -iso_mbr_part_type 0xcd \
  -c boot.catalog -b boot/grub/grub_eltorito -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
  -eltorito-alt-boot -e boot/grub/efi.img -no-emul-boot "$I"
mv "$ISO.part" "$ISO"
cd /out && sha256sum "openthinrdp-$V.iso" >openthinrdp-$V.iso.sha256 && ls -lh
echo "=== done $(date)"
