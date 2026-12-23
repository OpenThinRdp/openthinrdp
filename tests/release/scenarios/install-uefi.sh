# limit=1800
# The unattended installation on a UEFI PC from a USB stick, then the first start, also
# on a PC whose UEFI has lost its boot entries: the disk starts by itself.
scenario() {
  device uefi BROKER=10.0.2.2
  healthy uefi
  vm_off
  vm_start --fw uefi --vars "$S/empty-vars.fd" --disk "$DISK"
  need 180 "the disk starts with empty UEFI variables" vm_ssh true
  vm_off
}
