# limit=2400
# "Install alongside Windows" on a BIOS PC: an MBR disk with another system and free space. Cancel is the default;
# the other partition stays byte for byte, OpenThinRDP starts and its boot menu is there.
scenario() {
  local before
  truncate -s 12G "$S/disk.raw"
  echo 'label: dos
,4G,83,*' | /usr/sbin/sfdisk -q "$S/disk.raw" || fail "no pretend disk"
  mkdir -p "$S/other/Windows"
  head -c 8M /dev/urandom >"$S/other/Windows/system.bin"
  /usr/sbin/mkfs.ext4 -q -F -E offset=1048576 -d "$S/other" "$S/disk.raw" 4G || fail "no pretend file system"
  part_sum() { dd if="$S/disk.raw" bs=1M skip=1 count=4096 status=none | sha256sum | cut -c1-64; }
  before=$(part_sum)
  vm_start --fw bios --disk "$S/disk.raw" --stick "$ISO" --no-reboot
  need 90 "the boot menu of the ISO" screen_has 'alongside'
  vm_key w
  need 300 "it says only the free space is used" screen_has 'free space'
  vm_shot ask-alongside
  vm_key 1 ret
  need 900 "installed and restarted" vm_stopped
  wait "$VM_PID" 2>/dev/null
  VM_PID=""
  check "the other system is untouched" test "$(part_sum)" = "$before"
  /usr/sbin/sfdisk -d "$S/disk.raw" | tee "$S/table.txt"
  local start
  start=$(sed -n 's/.*disk.raw2 : start= *\([0-9]*\).*/\1/p' "$S/table.txt")
  [ -n "$start" ] || fail "no second partition"
  mkdir -p "$S/mnt"
  sudo -n mount -o "loop,offset=$((start * 512))" "$S/disk.raw" "$S/mnt" || fail "cannot mount the new system"
  sudo -n cat "$S/mnt/boot/grub/grub.cfg" >"$S/grub.cfg"
  sudo -n cat "$S/mnt/etc/fstab"
  sudo -n install -D -m 644 "$KEY.pub" "$S/mnt/etc/openthinrdp/authorized_keys"
  printf '%s\n' SSH=on BROKER=10.0.2.2 | sudo -n tee -a "$S/mnt/etc/openthinrdp/site.conf" >/dev/null
  sudo -n umount "$S/mnt"
  check "the menu shows its 5 seconds" grep -q 'set timeout=5' "$S/grub.cfg"
  vm_start --fw bios --disk "$S/disk.raw"
  need 240 "ssh answers" vm_ssh true
  healthy bios
  vm_off
}
