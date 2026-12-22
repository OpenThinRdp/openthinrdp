# limit=1800
# The unattended installation on a PC with a classic BIOS, then the first start.
scenario(){
  device bios BROKER=10.0.2.2
  healthy bios
  vm_off
}
