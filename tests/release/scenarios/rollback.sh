# limit=3600
# Going back from the management folder (UPDATE_TO, the last release), and staying there.
scenario() {
  local back=$LAST_RELEASE set
  rdp_server
  mapfile -t set < <(
    kept_settings
    managed_settings
  )
  publish "$S/share/updates"
  publish_release "$S/share/updates" "$back"
  smb_share "$S/share"
  base_disk bios
  DISK=$S/disk.qcow2
  overlay "$BASE" "$DISK"
  disk_access "$DISK" "${set[@]}"
  managed_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $V" version_is "$V"
  gssh "echo UPDATE_TO=$back | sudo -n tee -a /etc/openthinrdp/site.conf >/dev/null"
  check_now
  V=$back wait_update
  check_now
  need 300 "the next check says up to date on $back" status_says "up to date: $back"
  check "still $back: the version does not come back by itself" version_is "$back"
  vm_off 150 # (0.4.7 may be held 90 seconds by the FreeRDP it asks for its version)
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "after a new start still $back" version_is "$back"
  # at this first start the network goes back to ifupdown while the old version already runs: a status report of it
  # may try the share meanwhile (its timer tries again)
  JOURNAL_ALSO='CIFS: VFS: (Error connecting to socket|cifs_mount failed w/return code = -101)' \
    updated_checks "$RELEASES/download/v$back"
  vm_off 150
  vm_start --fw bios --disk "$DISK"
  need 180 "the network back by itself at the next start too" vm_ssh true
  network_is old
  need 180 "the start finished" booted
  no_failed_units
  journal_clean
  vm_off 150 # (0.4.7 may be held 90 seconds by the FreeRDP it asks for its version)
}
