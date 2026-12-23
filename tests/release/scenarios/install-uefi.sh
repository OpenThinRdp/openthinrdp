# limit=1800
# The unattended installation on a UEFI PC from a USB stick, then the first start, also
# on a PC whose UEFI has lost its boot entries: the disk starts by itself.
scenario() {
  device uefi BROKER=10.0.2.2
  healthy uefi
  # (the timer comes 20 minutes after the start: no scenario lasts that long)
  check "the daily check for updates of Debian runs" gssh "sudo -n systemctl start apt-daily.service"
  journal_clean
  vm_off
  vm_start --fw uefi --vars "$S/empty-vars.fd" --disk "$DISK"
  need 180 "the disk starts with empty UEFI variables" vm_ssh true
  vm_off
}
