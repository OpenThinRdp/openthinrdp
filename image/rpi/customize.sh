#!/bin/bash
# The Raspberry Pi side of an image, sourced by image/customize.sh (T, B, inch set): what an SD card image needs
# instead of an installer: partitions by label, the boot files of the firmware partition, first-start growth of the
# root partition. Before chroot.sh: its update-initramfs copies what it makes to the firmware partition.

# root and boot partitions by label: the same image boots from an SD card or a USB disk
cat >"$T/etc/fstab" <<'FSTAB'
# OpenThinRDP on a Raspberry Pi: partitions by label (image/build-rpi.sh)
LABEL=RASPIROOT  /               ext4  rw,noatime,errors=remount-ro  0 1
LABEL=RASPIFIRM  /boot/firmware  vfat  rw,noatime,umask=0022         0 2
FSTAB
# the archive of Raspberry Pi as a device has it, in place of the line the build added (common.sh otr_rootfs)
sed -i '/archive\.raspberrypi\.com/d' "$T/etc/apt/sources.list"
inch /opt/openthinrdp/run rpi repository
install -m755 "$B/image/rpi/openthinrdp-growroot" "$T/usr/local/sbin/openthinrdp-growroot"
install -m644 "$B/image/rpi/openthinrdp-growroot.service" "$T/etc/systemd/system/openthinrdp-growroot.service"
inch systemctl enable openthinrdp-growroot.service

# after chroot.sh: kernels, initramfs, device trees, config.txt and cmdline.txt into /boot/firmware
rpi_boot_files() {
  inch /opt/openthinrdp/run rpi boot
  boot=$T/boot/firmware
  ls "$boot"/bcm2711-rpi-4-b.dtb "$boot"/start4.elf "$boot"/overlays/vc4-kms-v3d.dtbo "$boot"/kernel8.img \
    "$boot"/initramfs8 "$boot"/kernel_2712.img "$boot"/initramfs_2712 >/dev/null
}
