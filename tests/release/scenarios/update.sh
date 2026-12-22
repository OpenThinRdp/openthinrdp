# from-old
# limit=3000
# The update from an old version, a device without a management folder (the releases of GitHub).
scenario(){
  local old=$1 set
  rdp_server
  mapfile -t set < <(kept_settings)
  publish "$S/www"
  [ "$(printf '%s\n' "$old" 0.4.3 | sort -V | head -1)" = 0.4.3 ] || release_step 0.4.4
  http_server "$S/www"
  old_disk "$old" "${set[@]}" UPDATE_FROM=github
  github_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $old" version_is "$old"
  wait_update
  # a new start on the new version, as the next morning
  vm_off; vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "version $V" version_is "$V"
  updated_checks
  vm_off
}
