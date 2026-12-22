#!/bin/sh
# Run by the installer before partitioning (preseed partman/early_command), from the medium: /cdrom/install/install-early.sh.
# Sets the recipe for UEFI or BIOS and the dual boot choices, and picks the disk that may be erased without asking
# which: internal, never the installation medium, never USB or removable, never an SD card while another disk is
# there. Nothing sure: nothing is partitioned or erased by itself, the person chooses in the partitioner.
# With the argument "ask" (AUTO_INSTALL=no, image/lb/preseed.sh) only what the end of the installation needs is set:
# the person answers the usual questions.
. "${0%/*}/install-disk.sh"
ASK=; [ "${1:-}" = ask ] && ASK=1
DUAL=; grep -q otr.dualboot "$PROC/cmdline" && DUAL=1
EFI=; [ -d "$SYS/firmware/efi" ] && EFI=1

MEDIUM=" $(otr_disks "$(otr_mounted /cdrom)" | tr '\n' ' ')"
DISK=""; SD=""; OTHER=""
for d in $(list-devices disk); do
  n=${d##*/}
  case "$n" in *boot[0-9]|*rpmb) continue ;; esac          # eMMC boot and RPMB areas are not disks
  case "$MEDIUM" in *" /dev/$n "*) continue ;; esac
  [ -e "$SYS/class/block/$n" ] || continue                 # nothing known about it: not sure
  if readlink -f "$SYS/class/block/$n" | grep -q /usb || [ "$(cat "$SYS/class/block/$n/removable" 2>/dev/null)" = 1 ]; then
    OTHER=1; continue
  fi
  # a card in a built-in reader is neither USB nor "removable": only the card type tells it from an eMMC ("MMC")
  case "$n" in mmcblk*) [ "$(cat "$SYS/class/block/$n/device/type" 2>/dev/null)" = MMC ] || { SD=${SD:-$d}; continue; } ;; esac
  DISK=$d; break
done
# an SD card only when it is all there is: with a USB or removable disk there too, which one is meant is not known
[ -n "$DISK" ] || [ -n "$OTHER" ] || DISK=$SD

if [ -z "$EFI" ]; then debconf-set grub-installer/skip true; fi   # grub-pc goes in at the end (install-late.sh)
if [ -z "$ASK" ]; then
  if [ -n "$DISK" ]; then
    [ -n "$DUAL" ] || debconf-set partman-auto/disk "$DISK"
    debconf-set grub-installer/bootdev "$DISK"
  fi
  if [ -n "$EFI" ]; then
    debconf-set partman-auto/expert_recipe 'otr :: 300 300 300 free $primary{ } $iflabel{ msdos gpt } $reusemethod{ } method{ efi } format{ } . 1800 2000 -1 ext4 method{ format } format{ } use_filesystem{ } filesystem{ ext4 } mountpoint{ / } .'
  else
    debconf-set partman-auto/expert_recipe 'otr :: 1 1 1 free $iflabel{ gpt } $reusemethod{ } method{ biosgrub } . 1800 2000 -1 ext4 $bootable{ } method{ format } format{ } use_filesystem{ } filesystem{ ext4 } mountpoint{ / } .'
  fi
fi
if [ -n "$DUAL" ]; then
  debconf-set partman-auto/method ""
  debconf-set partman-auto/init_automatically_partition biggest_free
elif [ -z "$ASK" ] && [ -z "$DISK" ]; then
  # partman-auto would take the disk by itself when the installer sees only one, a USB disk included: no method, no
  # automatic partitioning. And the answers given in advance (the "Unattended install" entry of the boot menu) are
  # taken back, so that the partition menu is shown and every erasing is asked
  debconf-set partman-auto/method ""
  for q in partman/confirm partman/confirm_nooverwrite partman/confirm_write_new_label partman-auto/purge_lvm_from_device \
    partman-lvm/device_remove_lvm partman-md/device_remove_md partman-lvm/confirm partman-lvm/confirm_nooverwrite partman-md/confirm; do
    debconf-set "$q" false
  done
  . "${OTR_CONFMODULE:-/usr/share/debconf/confmodule}"
  for q in partman/choose_partition partman/confirm partman/confirm_nooverwrite partman/confirm_write_new_label \
    partman-auto/purge_lvm_from_device partman-lvm/device_remove_lvm partman-md/device_remove_md partman-lvm/confirm \
    partman-lvm/confirm_nooverwrite partman-md/confirm; do
    db_fset "$q" seen false || true
  done
  logger -t otr-install "no internal disk found for sure: nothing is erased by itself, choose the disk in the partitioner"
fi
