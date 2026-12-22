# from-old
# limit=3600
# The update from an old version, a device of a management folder (a Windows share).
scenario(){
  local old=$1 set major
  rdp_server
  mapfile -t set < <(kept_settings; managed_settings)
  major=$(grep -v '^#' "$ROOT/MAJOR" | tr -d ' \r\n')
  publish "$S/share/updates"
  smb_share "$S/share"
  # before 0.4.3 the manager brings a device through 0.4.4 first
  if [ "$(printf '%s\n' "$old" 0.4.3 | sort -V | head -1)" != 0.4.3 ]; then publish_release "$S/share/updates" 0.4.4; set+=(UPDATE_TO=0.4.4); fi
  # UPDATE_MAJOR: the major update released by the manager
  old_disk "$old" "${set[@]}" "UPDATE_MAJOR=$major"
  managed_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $old" version_is "$old"
  if [[ " ${set[*]} " == *UPDATE_TO=0.4.4* ]]; then
    V=0.4.4 wait_update
    gssh "sudo -n sed -i '/^UPDATE_TO=/d' /etc/openthinrdp/site.conf"
  fi
  wait_update
  vm_off; vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "version $V" version_is "$V"
  network_is new
  updated_checks
  vm_off
}
