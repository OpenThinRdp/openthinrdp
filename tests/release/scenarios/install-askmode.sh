# limit=2400
# An image built with AUTO_INSTALL=no, on a BIOS PC: the person answers keyboard, time zone and password and confirms
# the disk; the answers are on the installed system. The ISO under test gets that answer of build.conf as one more
# squashfs, which the live system stacks on its own.
scenario() {
  local iso=$S/ask.iso
  mkdir -p "$S/ask/etc/openthinrdp"
  echo AUTO_INSTALL=no >"$S/ask/etc/openthinrdp/install.conf"
  mksquashfs "$S/ask" "$S/zz.squashfs" -all-root -no-progress >/dev/null
  xorriso -indev "$ISO" -outdev "$iso" -boot_image any replay -map "$S/zz.squashfs" /live/zz.squashfs >/dev/null 2>&1 ||
    notrun "the ISO could not be rewritten"
  qemu-img create -q -f qcow2 "$S/disk.qcow2" 16G
  vm_start --fw bios --disk "$S/disk.qcow2" --stick "$iso" --no-reboot
  need 90 "the boot menu" screen_has 'Unattended'
  vm_key i
  answer 300 'Keyboard' it
  answer 60 'Time zone' Europe/Rome
  answer 60 'administrator account' 'Prova-0300!'
  answer 60 'it again' 'Prova-0300!'
  answer 60 'will be erased' 1
  need 900 "installed and restarted" vm_stopped
  wait "$VM_PID" 2>/dev/null
  VM_PID=""
  disk_mount "$S/disk.qcow2"
  check "the keyboard chosen" grep -q '^XKBLAYOUT="it"' "$S/mnt/etc/default/keyboard"
  check "the time zone chosen" grep -qx 'Europe/Rome' "$S/mnt/etc/timezone"
  check "the administrator has the password" sudo -n grep -q '^otradmin:\$' "$S/mnt/etc/shadow"
  disk_umount
  disk_access "$S/disk.qcow2" BROKER=10.0.2.2
  vm_start --fw bios --disk "$S/disk.qcow2"
  need 180 "ssh answers" vm_ssh true
  healthy bios
  vm_off
}
# answer LIMIT QUESTION TEXT: once the question is on the screen
answer() {
  need "$1" "asked: $2" screen_has "$2"
  vm_type "$3"
  vm_key ret
}
