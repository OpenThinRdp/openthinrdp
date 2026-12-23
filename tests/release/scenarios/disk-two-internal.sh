# limit=1800
# Two internal disks, the second with another system: the unattended installation takes the first, the second is not
# touched (byte for byte).
scenario(){
  local before
  qemu-img create -q -f qcow2 "$S/first.qcow2" 16G
  other_system "$S/second.img"; mv "$S/second.img" "$S/second.raw"; before=$(sum_of "$S/second.raw")
  unattended_install bios "$S/first.qcow2" "" --disk "$S/second.raw"
  check "the second disk is untouched" test "$(sum_of "$S/second.raw")" = "$before"
  check "the system is on the first disk" installed_here "$S/first.qcow2"
}
