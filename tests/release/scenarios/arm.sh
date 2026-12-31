# limit=14400
# The Raspberry Pi images in QEMU (tests/rpi-qemu.sh, emulated: its screen is a framebuffer, not the vc4 of a board).
# Next to the ISO: openthinrdp-<version>-rpi-arm64.img.gz (image/build-rpi.sh) and the published one of RPI_OLD. Each
# card is written as the manager writes it (the settings of a site in the partition kept for them). The new image: what
# it holds, a session on the desktop. Then a device of RPI_OLD, on Debian's kernel, updates itself to this version,
# starts again with the kernel of Raspberry Pi, loses Debian's and has a session.
RPI_OLD=0.5.0

scenario() {
  local img=$ISOS/openthinrdp-$V-rpi-arm64.img.gz old=$ISOS/openthinrdp-$RPI_OLD-rpi-arm64.img.gz set
  [ -f "$img" ] || notrun "no Raspberry Pi image next to the ISO ($img): image/build-rpi.sh"
  [ -f "$old" ] || notrun "no Raspberry Pi image of $RPI_OLD next to the ISO ($old): that of its release"
  rdp_server
  mapfile -t set < <(
    kept_settings
    echo SHUTDOWN_SECS=0 # the end of a session asks: the Pi stays on
  )

  say "the new image"
  rpi_card "$img" "${set[@]}"
  rpi_start "$S/card.img"
  need 600 "the start finished" booted
  check "version $V" version_is "$V"
  check "the settings of the site taken" gssh "grep -qx 'TITLE=Kept by the update' /etc/openthinrdp/site.conf"
  check "the root file system grown to the card" root_grown
  rpi_is_ready "at the first start"
  rpi_session "the new image"
  rpi_off
  rm -f "$S/rpi/disk.img" "$S/card.img"

  say "the update from $RPI_OLD"
  publish "$LATEST"
  github_server
  RPI_GUEST=",guestfwd=tcp:10.0.2.100:443-cmd:nc 127.0.0.1 $GITHUB_PORT"
  rpi_card "$old" "${set[@]}" UPDATE_FROM=github
  rpi_start "$S/card.img"
  need 600 "the start finished" booted
  check "the device starts as $RPI_OLD" version_is "$RPI_OLD"
  check "on the kernel of Debian" gssh "uname -r | grep -q '+deb13-arm64$'"
  github_over_ssh
  wait_update 7200
  no_failed_units
  check "the kernel of Raspberry Pi is on the firmware partition" gssh \
    "ls /boot/firmware/kernel8.img /boot/firmware/initramfs8 /boot/firmware/kernel_2712.img"
  check "config.txt is that of the release" rpi_file_is /boot/firmware/config.txt config.txt
  rpi_off

  say "the next start, from the card as it is now"
  rpi_start "$S/rpi/disk.img"
  need 600 "the start finished" booted
  check "version $V" version_is "$V"
  network_is new
  rpi_is_ready "after the update"
  check "the keyboard is kept" gssh "grep -q 'XKBLAYOUT=\"it\"' /etc/default/keyboard"
  check "the setting set before the update is kept" gssh "sudo -n grep -rqx 'TITLE=Kept by the update' /etc/openthinrdp"
  # it goes after the daily security updates of Debian: run now, as its timer would within a day. Waited until they and
  # what follows them (run old_kernels) are over: dpkg says "removed" while the removal still runs. Not by a start that
  # waits: the ssh connection does not last that long on a busy emulated board
  gssh "sudo -n systemctl start --no-block apt-daily-upgrade.service" || fail "the daily updates could not be started"
  need 3600 "the daily updates are over" daily_done
  local debian="dpkg -l 'linux-image-*' | grep -qE '^.[^nc] +linux-image-[^ ]*(deb13|arm64)'"
  check "Debian's kernel removed" absent "$debian" gssh
  check "nor left on the firmware partition" absent "ls /boot/firmware | grep -qE '^(vmlinuz|initrd.img)-'" gssh
  rpi_session "after the update"
  "$ROOT/tests/rpi-qemu.sh" shot "$S/rpi" "$S/rpi.png"
  rpi_off
  rm -f "$S/rpi/disk.img"
}

# rpi_card IMAGE SETTING...: $S/card.img, the image with those settings in the partition of the site
rpi_card() {
  local at
  gzip -dc "$1" >"$S/card.img"
  shift
  mkdir -p "$S/site"
  echo 1 >"$S/site/OPENTHINRDP-SITE"
  printf '%s\n' SSH=on ANON_STATS=off "$@" >"$S/site/site.conf"
  cp "$KEY.pub" "$S/site/authorized_keys"
  tar --format=ustar --owner=root --group=root -C "$S/site" -cf "$S/site.tar" OPENTHINRDP-SITE site.conf authorized_keys
  at=$(sfdisk -d "$S/card.img" | sed -n 's/.*start= *\([0-9]*\).*type=da.*/\1/p')
  [ -n "$at" ] || fail "the image has no partition for the settings of the site"
  dd if="$S/site.tar" of="$S/card.img" bs=512 seek="$at" conv=notrunc status=none
}
# rpi_start CARD: the Pi on, with the screen and ssh of the scenario (lib/vm.sh)
rpi_start() {
  RPI_QMP=$QSOCK RPI_NETDEV=${RPI_GUEST-} "$ROOT/tests/rpi-qemu.sh" start "$1" "$S/rpi" 4 || fail "QEMU did not start"
  VM_PID=$(cat "$S/rpi/qemu.pid")
  SSH_PORT=$(cat "$S/rpi/port")
  waitfor 1800 vm_ssh true || {
    tail -20 "$S/rpi/serial.log"
    fail "no ssh on the Raspberry Pi: it did not start, or did not take the settings of the site"
  }
  say "ok: ssh answers"
}
# rpi_off: a clean shutdown; a board's power off QEMU may not follow, so it is stopped once the guest has halted
rpi_off() {
  gssh "sudo -n systemctl poweroff" || true
  waitfor 300 vm_stopped || {
    grep -aq 'Power down\|reboot: System halted\|Reached target .*[Pp]ower' "$S/rpi/serial.log" ||
      say "no word of the power off on the serial console"
    "$ROOT/tests/rpi-qemu.sh" stop "$S/rpi" >/dev/null
  }
  VM_PID=""
  ssh_drop
  rm -f "${QSOCK:?}"
}
# the throw-away web server as github.com for a running device, as github_disk does for a disk
github_over_ssh() {
  stand_in_key
  vm_ssh "printf '10.0.2.100 github.com\n127.0.0.1 eu.i.posthog.com\n' | sudo -n tee -a /etc/hosts >/dev/null"
  vm_ssh "sudo -n tee /usr/local/share/ca-certificates/release-suite.crt >/dev/null &&
    sudo -n update-ca-certificates >/dev/null" <"$S/ca.crt" || fail "the certificate could not be added"
}
# (no start time yet: still waiting for its turn; "inactive" alone would be taken for "done")
daily_done() {
  local said
  said=$(gssh "systemctl show -p ActiveState -p ExecMainStartTimestampMonotonic apt-daily-upgrade.service") || return 1
  grep -qx 'ActiveState=inactive' <<<"$said" && ! grep -qx 'ExecMainStartTimestampMonotonic=0' <<<"$said"
}
rpi_file_is() { [ "$(gssh "cat $1" | sha256sum)" = "$(sha256sum <"$ROOT/rootfs/opt/openthinrdp/rpi/$2")" ]; }
root_grown() { [ "$(gssh "df -BG --output=size / | tail -1 | tr -dc 0-9")" -ge 5 ]; }
# what a Pi of this release must have, WHEN
rpi_is_ready() {
  no_failed_units
  check "the kernel of Raspberry Pi runs $1" gssh "uname -r | grep -q '+rpt-rpi-v8$'"
  check "kernels of the Pi 4 and 5 and their firmware installed" gssh \
    "for p in linux-image-rpi-v8 linux-image-rpi-2712 raspi-firmware; do
      dpkg -s \$p | grep -q 'ok installed' || exit 1; done"
  check "boot files of the Pi 4 and 5" gssh "cd /boot/firmware && ls kernel8.img initramfs8 kernel_2712.img \
    initramfs_2712 bcm2711-rpi-4-b.dtb bcm2712-rpi-5-b.dtb start4.elf overlays/vc4-kms-v3d.dtbo"
  check "X takes the display of the Pi" rpi_xorg
  check "xfreerdp3 starts $1" gssh "xfreerdp3 /version | grep -q 'FreeRDP version'"
  local deb name want debs
  debs=$(tar -tzf "$PKG"/*.tar.gz | grep -E '^\./debs/arm64/freerdp3?-x11_')
  [ -n "$debs" ] || fail "the package carries no client package of FreeRDP for arm64"
  for deb in $debs; do
    deb=${deb##*/}
    name=${deb%%_*}
    want=${deb#*_}
    want=${want%_*}
    check "$name $want installed" gssh "dpkg-query -W -f '\${Version}' $name | grep -qxF '$want'"
  done
}
rpi_xorg() {
  [ "$(gssh "cat /etc/X11/xorg.conf.d/30-openthinrdp-vc4.conf" | sha256sum)" = \
    "$(sha256sum <"$ROOT/rootfs/etc/X11/xorg.conf.d/30-openthinrdp-vc4.conf")" ]
}
# rpi_session WHAT: signed in from its screen, with the keyboard of kept_settings
rpi_session() {
  signin_screen 900
  vm_type 'Prova/0300!'
  vm_key ret
  need 600 "$1: a session on the server" rdp_session
  need 600 "$1: the session on the screen" screen_has 'OTR.?SESSION.?OK'
  docker exec "$RDP_CT" pkill -u tester openbox
  need 120 "$1: the session ended" no_session
}
