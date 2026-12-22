# limit=3600
# Updates that must be refused, the old version keeps working: a wrong signature, a package cut short, a LATEST.txt
# that names another version than the package, a disk without room.
OLD=0.4.7
# refused WHAT EXPECTED: the status says why, and the version is the old one
refused(){
  check_now
  need 420 "$1: refused (status: $2)" status_says "$2"
  check "$1: still $OLD" version_is $OLD
}
scenario(){
  local set f
  rdp_server
  mapfile -t set < <(kept_settings)
  publish "$S/good"
  mkdir "$S/www"; cp "$S/good"/* "$S/www/"; f=$(basename "$S"/good/*.tar.gz)
  # the signature does not match the index
  echo 'security=yes' >> "$S/www/LATEST.txt"
  http_server "$S/www"
  old_disk $OLD "${set[@]}" UPDATE_FROM=github
  github_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  refused "wrong signature" 'invalid signature'
  cp "$S/good"/* "$S/www/"; truncate -s -4096 "$S/www/$f"
  refused "package cut short" 'hash differs'
  cp "$S/good"/* "$S/www/"; sed -i 's/^version=.*/version=9.9.9/' "$S/www/LATEST.txt"; sign_index "$S/www/LATEST.txt"
  refused "another version in LATEST.txt" '9\.9\.9'
  status_says "up to date: 9\.9\.9" && fail "another version in LATEST.txt: taken as installed: $(update_status)"
  cp "$S/good"/* "$S/www/"
  gssh 'sudo -n fallocate -l $(( $(df --output=avail -B1 / | tail -1) - 30000000 )) /var/tmp/full' || fail "the disk could not be filled"
  refused "disk full" 'SKIPPED'
  gssh "sudo -n rm -f /var/tmp/full"
  updated_checks_old
  vm_off
}
updated_checks_old(){
  healthy bios
  vm_type 'Prova-0300!'; vm_key ret
  need 120 "the old version still opens a session" rdp_session
}
