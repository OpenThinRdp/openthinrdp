# limit=3600
# Updates the version under test must refuse, and keep working: a wrong signature, a package cut short, a disk without
# room, a LATEST.txt that names another version than the package.
NEXT=9.9.9
# refused WHAT STATUS: the status says why, and the version is still this one
refused(){
  check_now
  need 420 "$1: refused (status: $2)" status_says "$2"
  check "$1: still $V" version_is "$V"
}
scenario(){
  local set f
  rdp_server
  mapfile -t set < <(kept_settings)
  publish "$S/good"
  sed -i "s/^version=.*/version=$NEXT/" "$S/good/LATEST.txt"; sign_index "$S/good/LATEST.txt"
  mkdir -p "$LATEST"; cp "$S/good"/* "$LATEST/"; f=$(basename "$S"/good/*.tar.gz)
  # the signature does not match the index
  echo 'security=yes' >> "$LATEST/LATEST.txt"
  http_server
  base_disk bios; DISK=$S/disk.qcow2; overlay "$BASE" "$DISK"
  disk_access "$DISK" "${set[@]}" UPDATE_FROM=github
  github_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  refused "wrong signature" 'invalid signature'
  cp "$S/good"/* "$LATEST/"; truncate -s -4096 "$LATEST/$f"
  refused "package cut short" 'hash differs'
  cp "$S/good"/* "$LATEST/"
  gssh 'sudo -n fallocate -l $(( $(df --output=avail -B1 / | tail -1) - 30000000 )) /var/tmp/full' || fail "the disk could not be filled"
  refused "disk full" 'SKIPPED'
  gssh "sudo -n rm -f /var/tmp/full"
  # the package is the one of $V under the name of $NEXT
  refused "another version than the package" "ERROR $NEXT|IGNORED"
  healthy bios
  vm_type 'Prova-0300!'; vm_key ret
  need 120 "the device still opens a session" rdp_session
  vm_off
}
