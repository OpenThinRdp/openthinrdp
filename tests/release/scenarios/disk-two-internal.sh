# limit=2400
# Two internal disks, the second with another system: the unattended installation asks which one, and Cancel (the
# default) changes neither; then the first is chosen and the second stays byte for byte.
scenario() {
  local before
  qemu-img create -q -f qcow2 "$S/first.qcow2" 16G
  other_system "$S/second.img"
  mv "$S/second.img" "$S/second.raw"
  before=$(sum_of "$S/second.raw")
  vm_start --fw bios --disk "$S/first.qcow2" --disk "$S/second.raw" --stick "$ISO" --no-reboot
  need 90 "the boot menu of the ISO" screen_has 'Unattended'
  vm_key u
  need 300 "it asks which disk" screen_has 'which disk'
  vm_shot ask-which
  vm_key 1 ret
  need 30 "and asks before erasing" screen_has 'will be erased'
  vm_shot ask-erase
  vm_key 1 ret
  need 900 "installed and restarted" vm_stopped
  wait "$VM_PID" 2>/dev/null
  VM_PID=""
  check "the second disk is untouched" test "$(sum_of "$S/second.raw")" = "$before"
  check "the system is on the first disk" installed_here "$S/first.qcow2"
}
