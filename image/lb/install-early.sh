#!/bin/sh
# Run by the installer before partitioning (preseed partman/early_command), from the medium: /cdrom/install/install-early.sh.
# Picks the internal disk (never a USB or removable one), sets the recipe for UEFI or BIOS, and the dual boot choices.
DISK=""
for d in $(list-devices disk); do
  n=${d##*/}
  case "$n" in *boot[0-9]|*rpmb) continue ;; esac
  readlink -f /sys/class/block/$n | grep -q /usb && continue
  [ "$(cat /sys/class/block/$n/removable 2>/dev/null)" = 1 ] && continue
  DISK=$d; break
done
if [ -n "$DISK" ]; then
  grep -q otr.dualboot /proc/cmdline || debconf-set partman-auto/disk "$DISK"
  debconf-set grub-installer/bootdev "$DISK"
fi
if [ -d /sys/firmware/efi ]; then
  debconf-set partman-auto/expert_recipe 'otr :: 300 300 300 free $primary{ } $iflabel{ msdos gpt } $reusemethod{ } method{ efi } format{ } . 1800 2000 -1 ext4 method{ format } format{ } use_filesystem{ } filesystem{ ext4 } mountpoint{ / } .'
else
  debconf-set grub-installer/skip true
  debconf-set partman-auto/expert_recipe 'otr :: 1 1 1 free $iflabel{ gpt } $reusemethod{ } method{ biosgrub } . 1800 2000 -1 ext4 $bootable{ } method{ format } format{ } use_filesystem{ } filesystem{ ext4 } mountpoint{ / } .'
fi
if grep -q otr.dualboot /proc/cmdline; then
  debconf-set partman-auto/method ""
  debconf-set partman-auto/init_automatically_partition biggest_free
fi
