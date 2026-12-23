# limit=1800
# The live system from a USB stick: it starts by itself and asks what a new device asks, makes a partition for the
# settings on the stick, and after a restart it is the device it was. Nothing is installed.
scenario() {
  local stick=$S/stick.img
  cp "$ISO" "$stick"
  truncate -s 8G "$stick"
  vm_start --fw bios --live-stick "$stick"
  need 300 "the live system starts and asks language and keyboard" screen_has 'Language and keyboard'
  vm_key ret
  need 90 "then the kind of setup" screen_has 'Initial configuration'
  vm_key ret
  need 90 "then the settings, which are the setup of a new device" screen_has 'Remote|Broker|Server'
  vm_off

  disk_mount "$stick"
  check "a settings partition made on the stick" grep -qx '/ union' "$S/mnt/persistence.conf"
  check "the choices of the first start on it" sudo -n grep -q '^SETUP=workgroup' "$S/mnt/rw/etc/openthinrdp/openthinrdp.conf"
  # the way in for the checks, and a server, so that the next start ends on the sign-in screen
  sudo -n mkdir -p "$S/mnt/rw/etc/openthinrdp"
  sudo -n install -m 644 "$KEY.pub" "$S/mnt/rw/etc/openthinrdp/authorized_keys"
  printf '%s\n' SSH=on BROKER=10.0.2.2 | sudo -n tee -a "$S/mnt/rw/etc/openthinrdp/site.conf" >/dev/null
  disk_umount

  vm_start --fw bios --live-stick "$stick"
  signin_screen
  need 180 "ssh answers" vm_ssh true
  check "the settings partition is in use" gssh "grep -q ' /run/live/persistence/' /proc/mounts"
  check "the choice of the first start is still there" gssh "grep -q '^SETUP=workgroup' /etc/openthinrdp/openthinrdp.conf"
  check "no failed unit" gssh '[ -z "$(systemctl --failed --no-legend --plain)" ]'
  vm_off
}
