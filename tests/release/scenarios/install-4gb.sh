# limit=1800
# A small flash disk of 4 GB: the installation fits and the system starts.
scenario() {
  DISK_SIZE=4G
  device uefi BROKER=10.0.2.2
  healthy uefi
  check "room left on the disk" gssh "test \$(df --output=avail / | tail -1) -gt 200000"
  vm_off
}
