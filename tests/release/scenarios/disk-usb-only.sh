# limit=900
# "Unattended install" with only a USB disk as a target: nothing is erased, the person is told.
scenario() {
  local before
  other_system "$S/usb.raw"
  before=$(sum_of "$S/usb.raw")
  vm_start --fw bios --usb "$S/usb.raw" --stick "$ISO" --no-reboot
  need 90 "the boot menu of the ISO" screen_has 'Unattended'
  vm_key u
  need 600 "no disk to install on" screen_has 'No internal disk'
  vm_shot nodisk
  vm_cut
  check "the USB disk is untouched" test "$(sum_of "$S/usb.raw")" = "$before"
}
