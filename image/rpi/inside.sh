#!/bin/bash
# Runs inside a privileged debian:trixie container (image/build-rpi.sh): the Raspberry Pi SD card image.
# mmdebstrap installs Debian 13 arm64 with OpenThinRDP into a folder (common.sh otr_rootfs; kernel and boot firmware
# of Raspberry Pi), and the two partitions are made from the folder with
# mkfs.vfat/mtools and mke2fs -d: no loop device, no mount, no installer. The image boots as an installed system.
set -euo pipefail
B=/build
S=$B/site
W=/rpi
R=$W/root
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends mmdebstrap arch-test debian-archive-keyring \
  ca-certificates dosfstools mtools e2fsprogs fdisk pigz gpg >/dev/null
# the key of Raspberry Pi's archive (kernel and boot firmware come from it): their own, by its fingerprint
RPI_KEY=CF8A1AF502A2AA2D763BAE7E82B129927FA3303E
KEY=$B/rootfs/opt/openthinrdp/rpi/raspberrypi-archive.asc
[ "$(gpg --batch --with-colons --show-keys "$KEY" | awk -F: '/^fpr/ && !n++ {print $10}')" = $RPI_KEY ] || {
  echo "ERROR: $KEY is not the key of Raspberry Pi's archive ($RPI_KEY)"
  exit 1
}
install -m644 "$KEY" /usr/share/keyrings/openthinrdp-raspberrypi.asc
. "$S/build.conf"
V=$(cat "$B/VERSION")
OUTN=openthinrdp-$V-rpi-arm64
rm -rf "$W"
mkdir -p "$W"
# the image has its name only once it is whole (/out is another file system: the move is a copy), nor is the sum of the
# build before left
rm -f "/out/$OUTN.img.gz" "/out/$OUTN.img.gz.sha256" "/out/$OUTN.img.gz.part"

# the system: the packages of packages.list as they read on arm64, then OpenThinRDP (image/common.sh)
. "$B/image/common.sh"
echo "=== mmdebstrap $(date)"
otr_rootfs arm64 "$R"

echo "=== partitions $(date)"
# 1) RASPIFIRM, FAT32: what the Raspberry Pi firmware reads (start4.elf, config.txt, cmdline.txt, the device trees,
#    the kernel and the initramfs, copied there by raspi-firmware). 512 MB: room for two kernels during an update.
# 2) RASPIROOT, ext4: the system. Just larger than its content; the first boot grows it to the whole SD card
#    (openthinrdp-growroot). The labels are those of Debian's own Raspberry Pi images.
# 3) the settings of the site, 16 MB, type da, empty here: OpenThinRDP Manager and the Assistant write them there with
#    the card, and the first start takes them (otr/install/site.py). On the card it comes first: the root can then grow.
FIRST_MB=4 # where the first partition starts
SITE_MB=16
FW_MB=512
FW_AT=$((FIRST_MB + SITE_MB))
ROOT_AT=$((FW_AT + FW_MB))
mv "$R/boot/firmware" "$W/firmware"
mkdir -m755 "$R/boot/firmware"
mkfs.vfat -F 32 -n RASPIFIRM -C "$W/firmware.img" "$((FW_MB * 1024))" >/dev/null
mcopy -s -i "$W/firmware.img" "$W"/firmware/* ::/
USED=$(du -sm "$R" | cut -f1)
ROOT_MB=$((USED * 115 / 100 + 400))
mke2fs -q -t ext4 -L RASPIROOT -i 8192 -d "$R" "$W/root.img" "${ROOT_MB}M"
IMG=$W/$OUTN.img
truncate -s "$((ROOT_AT + ROOT_MB))M" "$IMG"
# MBR (what the boot ROM of the Pi 3/4 reads), partitions aligned to 4 MB (SD card erase blocks)
sfdisk -q "$IMG" <<EOF
label: dos
unit: sectors
start=$((FW_AT * 2048)), size=$((FW_MB * 2048)), type=c, bootable
start=$((ROOT_AT * 2048)), size=$((ROOT_MB * 2048)), type=83
start=$((FIRST_MB * 2048)), size=$((SITE_MB * 2048)), type=da
EOF
dd if="$W"/firmware.img of="$IMG" bs=1M seek="$FW_AT" conv=notrunc,sparse status=none
dd if="$W"/root.img of="$IMG" bs=1M seek="$ROOT_AT" conv=notrunc,sparse status=none
rm -f "$W/firmware.img" "$W/root.img"
# gzip: Windows reads it by itself, so the manager and the Assistant write the image as it was downloaded
echo "=== gzip $(date)"
pigz -9 -p 2 -f "$IMG"
mv "$IMG.gz" "/out/$OUTN.img.gz.part"
mv "/out/$OUTN.img.gz.part" "/out/$OUTN.img.gz"
cd /out && sha256sum "$OUTN.img.gz" >$OUTN.img.gz.sha256
# the package list of the image, for the release notes and to compare with the ISO
chroot "$R" dpkg-query -W -f '${Package}\t${Version}\n' >/out/$OUTN.packages.txt
[ -s /out/$OUTN.packages.txt ] || {
  echo "ERROR: the package list of the image is empty"
  exit 1
}
ls -l /out/"$OUTN".*
echo "=== done $(date): $USED MB of system, image $((ROOT_AT + ROOT_MB)) MB before compression"
