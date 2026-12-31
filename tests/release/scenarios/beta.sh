# limit=3600
# The beta channel without a management folder. A device on 0.5.0 with UPDATE_CHANNEL=beta takes the version under test
# from the release tagged "beta"; the same version published as the latest release then changes nothing on it; with
# UPDATE_TO=0.5.0 it goes back and stays there.
scenario() {
  local set start f
  rdp_server
  mapfile -t set < <(kept_settings)
  # the latest release is still the one before 0.5.0 (a beta is not the latest); 0.5.0 is there by its tag. The device
  # trusts the throw-away key: their indexes are signed with it too
  for f in 0.4.7 0.5.0; do release_step "$f"; done
  throwaway_key
  mkdir -p "$LATEST"
  cp "$RELEASES/download/v0.4.7/LATEST.txt" "$LATEST/"
  sign_index "$LATEST/LATEST.txt"
  cp "$RELEASES/download/v0.5.0/LATEST.txt.sig" "$S/real-0.5.0.sig"
  sign_index "$RELEASES/download/v0.5.0/LATEST.txt"
  publish "$RELEASES/download/beta"
  github_server
  old_disk 0.5.0 "${set[@]}" UPDATE_FROM=github UPDATE_CHANNEL=beta
  github_disk "$DISK"
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as 0.5.0" version_is 0.5.0
  wait_update
  no_failed_units
  # the update put the project's keys back: the throw-away one again
  stand_in_key
  check_now
  need 300 "up to date on the beta channel" status_says "up to date: $V \(github, beta"
  start=$(gssh stat -c %Y /opt/openthinrdp/VERSION)

  # the same package published as the latest release too
  rm -rf "${LATEST:?}"
  publish "$LATEST"
  check_now
  need 300 "up to date from the latest release" status_says "up to date: $V \(github, [0-9]"
  check "still $V" version_is "$V"
  check "nothing installed again" gssh "test \$(stat -c %Y /opt/openthinrdp/VERSION) = $start"

  echo UPDATE_TO=0.5.0 | gssh "sudo -n tee -a /etc/openthinrdp/site.conf >/dev/null"
  check_now
  V=0.5.0 wait_update
  # 0.5.0 has the project's keys again: its own signature of 0.5.0
  cp "$S/real-0.5.0.sig" "$RELEASES/download/v0.5.0/LATEST.txt.sig"
  check_now
  need 300 "up to date on 0.5.0" status_says "up to date: 0.5.0"
  vm_off 150
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "after a new start still 0.5.0" version_is 0.5.0
  updated_checks "$RELEASES/download/v0.5.0"
  no_failed_units
  vm_off 150
}
