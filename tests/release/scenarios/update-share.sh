# from-old
# limit=3600
# The update from an old version, a device of a management folder (a Windows share).
scenario() {
  local old=$1 set
  rdp_server
  mapfile -t set < <(
    kept_settings
    managed_settings
  )
  publish "$S/share/updates"
  smb_share "$S/share"
  # before 0.4.3 the manager brings a device through 0.4.4 first
  if [ "$(printf '%s\n' "$old" 0.4.3 | sort -V | head -1)" != 0.4.3 ]; then
    publish_release "$S/share/updates" 0.4.4
    set+=(UPDATE_TO=0.4.4)
  fi
  # the central settings of the manager, with the last major update released by it: without them a device before 0.5.0
  # asks on its screen, although it has a folder
  mkdir -p "$S/share/config"
  echo UPDATE_MAJOR=0.4.3 >"$S/share/config/common.conf"
  old_disk "$old" "${set[@]}"
  managed_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $old" version_is "$old"
  if [[ " ${set[*]} " == *UPDATE_TO=0.4.4* ]]; then
    V=0.4.4 wait_update
    # the step brought the project's release with its post-quantum signature, which 0.4.4 then asks of this folder too:
    # the throw-away key of the site has none (a manager signs with both), so the mark goes, after the check in flight
    gssh "sudo -n sed -i '/^UPDATE_TO=/d' /etc/openthinrdp/site.conf &&
      sudo -n systemctl stop openthinrdp-report && sudo -n rm -f /var/lib/openthinrdp/pq-required.share"
  fi
  wait_update
  no_failed_units
  vm_off
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "version $V" version_is "$V"
  network_is new
  updated_checks
  vm_off
}
