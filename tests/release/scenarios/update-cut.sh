# limit=5400
# The power goes in the middle of the installation, at three points (of the progress the screen shows): the next
# start shows the sign-in screen and the update is finished.
scenario() {
  local set point
  rdp_server
  mapfile -t set < <(kept_settings)
  publish "$LATEST"
  github_server
  old_disk "$LAST_RELEASE" "${set[@]}" UPDATE_FROM=github
  github_disk "$DISK"
  mv "$DISK" "$S/prepared.qcow2"
  for point in 5 40 75; do
    say "power cut at $point%"
    rm -f "$DISK"
    overlay "$S/prepared.qcow2" "$DISK"
    vm_start --fw bios --disk "$DISK"
    need 180 "ssh answers" vm_ssh true
    # waits on the device itself, so that the cut comes right at the point
    timeout 900 bash -c "$(declare -f vm_ssh ssh_opts); QSOCK=$QSOCK KEY=$KEY SSH_PORT=$SSH_PORT
      vm_ssh 'sudo -n rm -f /var/lib/openthinrdp/update/github-checked
        sudo -n systemctl start --no-block openthinrdp-report
        until read -r p v < /run/openthinrdp-update-progress 2>/dev/null && [ \"\$p\" -ge $point ]; do
          sleep 0.1
        done
        echo at \$p'" ||
      fail "the installation did not reach $point%"
    vm_cut
    vm_start --fw bios --disk "$DISK"
    signin_screen
    need 180 "ssh answers" vm_ssh true
    wait_update 1800
    updated_checks
    vm_off
  done
}
