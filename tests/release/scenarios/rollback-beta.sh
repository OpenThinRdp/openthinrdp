# limit=3600
# From the beta back to 0.5.0, a device of a management folder, the folder as the manager 1.3.4 writes it: a group on
# the beta channel has the version under test in its UPDATE_TO, the line goes when the latest release catches up, and
# UPDATE_TO=0.5.0 takes the device back.
scenario() {
  local set start central=$S/share/config/common.conf
  rdp_server
  mapfile -t set < <(
    kept_settings
    managed_settings
  )
  publish "$S/share/updates"
  mkdir -p "$S/share/updates/versions" "$S/share/config"
  cp "$S/share/updates/LATEST.txt" "$S/share/updates/versions/$V.txt"
  cp "$S/share/updates/LATEST.txt.sig" "$S/share/updates/versions/$V.txt.sig"
  publish_release "$S/share/updates" 0.5.0
  echo "UPDATE_TO=$V" >"$central"
  smb_share "$S/share"
  base_disk bios
  DISK=$S/disk.qcow2
  overlay "$BASE" "$DISK"
  disk_access "$DISK" "${set[@]}"
  managed_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $V" version_is "$V"
  check_now
  need 300 "up to date as the beta group" status_says "up to date: $V"
  start=$(gssh stat -c %Y /opt/openthinrdp/VERSION)
  : >"$central"
  check_now
  need 300 "up to date once the line is gone" status_says "up to date: $V \(share, [0-9]"
  check "nothing installed again" gssh "test \$(stat -c %Y /opt/openthinrdp/VERSION) = $start"

  echo UPDATE_TO=0.5.0 >"$central"
  check_now
  V=0.5.0 wait_update
  check_now
  need 300 "the next check says up to date on 0.5.0" status_says "up to date: 0.5.0"
  vm_off 150
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "after a new start still 0.5.0" version_is 0.5.0
  updated_checks "$RELEASES/download/v0.5.0"
  no_failed_units
  vm_off 150
}
