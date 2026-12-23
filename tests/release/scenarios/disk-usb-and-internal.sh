# limit=1800
# A USB disk plugged in next to the internal one: the unattended installation takes the internal disk.
scenario() {
  local before
  qemu-img create -q -f qcow2 "$S/internal.qcow2" 16G
  other_system "$S/usb.raw"
  before=$(sum_of "$S/usb.raw")
  unattended_install bios "$S/internal.qcow2" "" --usb "$S/usb.raw"
  check "the USB disk is untouched" test "$(sum_of "$S/usb.raw")" = "$before"
  check "the system is on the internal disk" installed_here "$S/internal.qcow2"
}
