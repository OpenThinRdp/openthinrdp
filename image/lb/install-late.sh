#!/bin/sh
# Run by the installer after the installation (preseed preseed/late_command), from the medium: /cdrom/install/install-late.sh.
# See the comments in preseed.cfg for what it does and why (BIOS boot loader, firmware squashfs, install-finish.sh).
if [ ! -d /sys/firmware/efi ]; then
  DISK=$(debconf-get grub-installer/bootdev)
  if [ -z "$DISK" ]; then logger -t otr-install "no internal disk chosen, grub-pc not installed"; echo "OpenThinRDP: no internal disk chosen, no boot loader written" >&2; exit 1; else
  in-target dpkg --purge --force-remove-protected --force-depends shim-signed shim-helpers-amd64-signed grub-efi-amd64-signed grub-efi-amd64-bin grub-efi-amd64 || logger -t otr-install "the EFI packages were not all removed"
  echo "grub-pc grub-pc/install_devices multiselect $DISK" > /target/tmp/grub-pc.seed
  in-target debconf-set-selections /tmp/grub-pc.seed; rm -f /target/tmp/grub-pc.seed
  apt-install grub-pc && in-target grub-install --target=i386-pc "$DISK" && in-target update-grub || { logger -t otr-install "the boot loader was not installed on $DISK"; echo "OpenThinRDP: the boot loader was not installed on $DISK" >&2; exit 1; }
  fi
fi
CD=$(awk '$2 == "/cdrom" {print $1; exit}' /proc/mounts); FW=""
if [ -f /cdrom/live/firmware.squashfs ]; then
  mkdir -p /target/mnt/otr-firmware
  mount -t squashfs -o loop,ro /cdrom/live/firmware.squashfs /target/mnt/otr-firmware && FW=/mnt/otr-firmware || { logger -t otr-install "firmware.squashfs could not be mounted"; echo "OpenThinRDP: firmware.squashfs could not be mounted" >&2; exit 1; }
fi
in-target /opt/openthinrdp/install-finish.sh "$CD" "$FW" || { logger -t otr-install "install-finish.sh failed"; echo "OpenThinRDP: the end of the installation failed" >&2; exit 1; }
if [ -n "$FW" ]; then umount /target/mnt/otr-firmware; fi
rmdir /target/mnt/otr-firmware 2>/dev/null
