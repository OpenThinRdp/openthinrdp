# The packages of the image, the start of the stick of a site, an update on a BIOS PC. Sourced by run-tests.sh
# (ok, $OTR).
IT=$(mktemp -d)
chmod 755 $IT
PL=/src/image/packages.list
ok "image: zstd for the initramfs and zram instead of a swap partition, on every architecture; xinit no more" 'pkg_list amd64 $PL | grep -qx zstd && pkg_list arm64 $PL | grep -qx zstd &&
  pkg_list amd64 $PL | grep -qx systemd-zram-generator && ! pkg_list amd64 $PL | grep -qx xinit &&
  grep -qx "zram-size = min(ram / 2, 4096)" /src/rootfs/etc/systemd/zram-generator.conf && grep -qx "compression-algorithm = zstd" /src/rootfs/etc/systemd/zram-generator.conf'
ok "the kiosk account exists in the image" 'grep -q "useradd -m -s /bin/bash kiosk" /src/image/chroot.sh'
ok "site on the stick: the live system before the secrets, the boot and the session" 'U=/src/rootfs/etc/systemd/system/openthinrdp-site-stick.service; grep -q "^Before=openthinrdp-secrets.service openthinrdp-boot.service openthinrdp-session.service" $U &&
  grep -qx "ConditionPathIsDirectory=|/run/live/medium" $U'
# --- install.sh (an update): never the Secure Boot chain on a PC started with a legacy BIOS (its installation removed
# it, every update put it back); the restart of the kiosk by the update is not a start of the device
IS=/src/management/publish/install.sh
eval "$(fn $IS efi_only)"
ok "update: a BIOS PC does not get shim-signed and grub-efi-amd64-signed back, a UEFI one keeps the list whole" '[ "$(printf "%s\n" zstd shim-signed grub-efi-amd64-signed os-prober | INSTALL_EFI=/nonexistent efi_only | tr "\n" " ")" = "zstd os-prober " ] &&
  mkdir -p $IT/efi && [ "$(printf "%s\n" zstd shim-signed grub-efi-amd64-signed | INSTALL_EFI=$IT/efi efi_only | tr "\n" " ")" = "zstd shim-signed grub-efi-amd64-signed " ]'
rm -rf $IT
