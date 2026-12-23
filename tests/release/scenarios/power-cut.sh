# limit=2400
# The power goes during the copy of the system: the next start of the stick installs on the same disk, and it works.
scenario() {
  qemu-img create -q -f qcow2 "$S/disk.qcow2" 16G
  vm_start --fw uefi --vars "$S/vars.fd" --disk "$S/disk.qcow2" --stick "$ISO" --no-reboot
  need 90 "the boot menu of the ISO" screen_has 'Unattended'
  vm_key u
  need 300 "the copy of the system runs" screen_has 'Copying'
  written() { [ "$(stat -c %s "$S/disk.qcow2")" -gt 500000000 ]; }
  need 600 "the copy is well under way" written
  vm_cut
  unattended_install uefi "$S/disk.qcow2" "$S/vars.fd"
  disk_access "$S/disk.qcow2" BROKER=10.0.2.2
  vm_start --fw uefi --vars "$S/vars.fd" --disk "$S/disk.qcow2"
  need 240 "ssh answers" vm_ssh true
  healthy uefi
  check "identity of its own" gssh "test -s /etc/machine-id && test \$(hostname) != localhost"
  vm_off
}
