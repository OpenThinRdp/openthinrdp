#!/bin/bash
# The Raspberry Pi side of an image, sourced by image/customize.sh (T, B, inch set): what an SD card image needs
# instead of an installer: partitions by label, boot command line, first-start growth of the root partition. Before
# chroot.sh: its update-initramfs and the raspi-firmware run below read these files.

# root and boot partitions by label: the same image boots from an SD card or a USB disk
cat >"$T/etc/fstab" <<'FSTAB'
# OpenThinRDP on a Raspberry Pi: partitions by label (image/build-rpi.sh)
LABEL=RASPIROOT  /               ext4  rw,noatime,errors=remount-ro  0 1
LABEL=RASPIFIRM  /boot/firmware  vfat  rw,noatime,umask=0022         0 2
FSTAB
# raspi-firmware writes config.txt and cmdline.txt from these files at every kernel update.
# CMA 256 MB: the display buffers of the Pi 4 come from it (64 MB, the default, is short for a 4K monitor or two
# monitors). Consoles: the serial port first, the screen last (the screen gets the boot messages and the splash).
cat >"$T/etc/default/raspi-firmware" <<'CONF'
# OpenThinRDP (image/rpi/customize.sh); see the comments of the Debian file in raspi-firmware
ROOTPART=LABEL=RASPIROOT
CMA=256M
CONSOLES="ttyS1,115200 tty1"
CONF
# silent boot, as boot.sh makes the GRUB command line of a PC
echo "quiet splash loglevel=3 rd.udev.log_level=3 systemd.show_status=false vt.global_cursor_default=0" >"$T/etc/default/raspi-extra-cmdline"
# config.txt: no rainbow square of the firmware before the kernel starts
printf 'disable_splash=1\n' >"$T/etc/default/raspi-firmware-custom"
install -m755 $B/image/rpi/openthinrdp-growroot "$T/usr/local/sbin/openthinrdp-growroot"
install -m644 $B/image/rpi/openthinrdp-growroot.service "$T/etc/systemd/system/openthinrdp-growroot.service"
inch systemctl enable openthinrdp-growroot.service

# after chroot.sh: kernel, initramfs, device trees, config.txt and cmdline.txt into /boot/firmware
rpi_boot_files() {
  inch env DEB_MAINT_PARAMS=configure /etc/kernel/postinst.d/z50-raspi-firmware
  grep -q 'root=LABEL=RASPIROOT' "$T/boot/firmware/cmdline.txt" || {
    echo "cmdline.txt without the root partition"; exit 1
  }
  ls "$T"/boot/firmware/bcm2711-rpi-4-b.dtb "$T"/boot/firmware/start4.elf "$T"/boot/firmware/vmlinuz-* "$T"/boot/firmware/initrd.img-* >/dev/null
}
