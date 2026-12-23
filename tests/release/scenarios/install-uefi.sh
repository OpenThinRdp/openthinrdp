# limit=1800
# The unattended installation on a UEFI PC from a USB stick, then the first start.
scenario(){
  device uefi BROKER=10.0.2.2
  healthy uefi
  vm_off
}
