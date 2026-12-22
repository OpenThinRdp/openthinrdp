#!/bin/sh
# Run by the installer after the installation (preseed preseed/late_command), from a copy in /tmp of the
# medium's install/ folder.
# See the comments in preseed.cfg for what it does and why (BIOS boot loader, firmware squashfs, install-finish.sh).
# OTR_TARGET, OTR_CDROM: other places, for the tests.
. "${0%/*}/install-disk.sh"
TARGET=${OTR_TARGET:-/target}; CDROM=${OTR_CDROM:-/cdrom}
fail(){ logger -t otr-install "$1"; echo "OpenThinRDP: $1" >&2; exit 1; }
if [ ! -d "$SYS/firmware/efi" ]; then
  # the boot loader goes to the disk the person installed on: the one that holds /boot of the new system
  SRC=$(otr_mounted "$TARGET/boot"); [ -n "$SRC" ] || SRC=$(otr_mounted "$TARGET")
  DISKS=$(otr_disks "$SRC" | sort -u)
  DISK=$DISKS
  if [ "$(printf '%s\n' "$DISKS" | grep -c .)" -gt 1 ]; then
    # LVM or RAID over several disks: the one chosen before the partitioning, when it is one of them
    DISK=$(debconf-get grub-installer/bootdev)
    printf '%s\n' "$DISKS" | grep -qxF "$DISK" || DISK=""
  fi
  # alongside Windows the free space can be on another disk than the one the PC starts from: the boot loader goes to
  # the first internal disk, the one chosen before the partitioning (a real disk there, not "default")
  if grep -q otr.dualboot "$PROC/cmdline"; then
    B=$(debconf-get grub-installer/bootdev)
    [ -n "$B" ] && [ "$(otr_disks "$B")" = "$B" ] && DISK=$B
  fi
  [ -n "$DISK" ] || fail "the disk of the new system could not be told, grub-pc not installed, no boot loader written"
  in-target dpkg --purge --force-remove-protected --force-depends shim-signed shim-helpers-amd64-signed grub-efi-amd64-signed grub-efi-amd64-bin grub-efi-amd64 || logger -t otr-install "the EFI packages were not all removed"
  echo "grub-pc grub-pc/install_devices multiselect $DISK" > "$TARGET/tmp/grub-pc.seed"
  in-target debconf-set-selections /tmp/grub-pc.seed; rm -f "$TARGET/tmp/grub-pc.seed"
  apt-install grub-pc && in-target grub-install --target=i386-pc "$DISK" && in-target update-grub || fail "the boot loader was not installed on $DISK"
fi
CD=$(otr_mounted "$CDROM"); FW=""
if [ -f "$CDROM/live/firmware.squashfs" ]; then
  mkdir -p "$TARGET/mnt/otr-firmware"
  mount -t squashfs -o loop,ro "$CDROM/live/firmware.squashfs" "$TARGET/mnt/otr-firmware" || fail "firmware.squashfs could not be mounted"
  FW=/mnt/otr-firmware
fi
in-target /opt/openthinrdp/install-finish.sh "$CD" "$FW" || fail "the end of the installation failed: install-finish.sh"
if [ -n "$FW" ]; then umount "$TARGET/mnt/otr-firmware"; fi
rmdir "$TARGET/mnt/otr-firmware" 2>/dev/null
# The medium is not asked for again: in a virtual machine the installer's next step installs the guest tools of the
# hypervisor (finish-install 08hw-detect), and its apt-install then asks to insert the CD, for ever, because the CD can
# no longer be mounted in the new system (its line in /etc/fstab is gone, install-finish.sh). Without this file
# apt-install leaves the CD alone.
rm -f "${OTR_CDID:-/var/lib/install-cd.id}"
exit 0
