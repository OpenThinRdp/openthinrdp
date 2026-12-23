# limit=7200
# The Raspberry Pi image in QEMU (tests/rpi-qemu.sh, emulated), written as the manager writes a card: the image, next to
# the ISO as openthinrdp-<version>-rpi-arm64.img.gz (image/build-rpi.sh), and the settings of a site in the partition
# kept for them. It starts with those settings, and the update package installs on it.
scenario() {
  local img=$ISOS/openthinrdp-$V-rpi-arm64.img.gz at
  [ -f "$img" ] || notrun "no Raspberry Pi image next to the ISO ($img): image/build-rpi.sh"
  gzip -dc "$img" >"$S/rpi.img"
  mkdir -p "$S/site"
  echo 1 >"$S/site/OPENTHINRDP-SITE"
  printf '%s\n' SSH=on BROKER=10.0.2.2:3389 "TITLE=Site of the card" >"$S/site/site.conf"
  cp "$KEY.pub" "$S/site/authorized_keys"
  tar --format=ustar --owner=root --group=root -C "$S/site" -cf "$S/site.tar" OPENTHINRDP-SITE site.conf authorized_keys
  at=$(sfdisk -d "$S/rpi.img" | sed -n 's/.*start= *\([0-9]*\).*type=da.*/\1/p')
  [ -n "$at" ] || fail "the image has no partition for the settings of the site"
  dd if="$S/site.tar" of="$S/rpi.img" bs=512 seek="$at" conv=notrunc status=none
  "$ROOT/tests/rpi-qemu.sh" start "$S/rpi.img" "$S/rpi" 4 || fail "the image did not start"
  "$ROOT/tests/rpi-qemu.sh" wait "$S/rpi" "$KEY" 1800 || {
    tail -20 "$S/rpi/serial.log"
    fail "no ssh on the Raspberry Pi image: it did not start, or did not take the settings of the site"
  }
  rssh() { "$ROOT/tests/rpi-qemu.sh" ssh "$S/rpi" "$KEY" "$@"; }
  rpi_checks "at the first start"
  check "the settings of the site taken" rssh "grep -qx 'TITLE=Site of the card' /etc/openthinrdp/site.conf"
  check "the root file system grown to the card" test "$(rssh "df -BG --output=size / | tail -1 | tr -dc 0-9")" -ge 5
  rssh 'mkdir /tmp/p && sudo -n tar -xzf - -C /tmp/p' <"$(ls "$PKG"/*.tar.gz)" || fail "the package could not be copied"
  rssh 'cd /tmp/p && sudo -n bash ./install.sh' >"$S/install.log" 2>&1 || {
    tail -30 "$S/install.log"
    fail "install.sh failed on arm64"
  }
  rpi_checks "after the package"
  "$ROOT/tests/rpi-qemu.sh" shot "$S/rpi" "$S/rpi.png"
  "$ROOT/tests/rpi-qemu.sh" stop "$S/rpi"
}

rpi_checks() {
  check "version $V $1" test "$(rssh cat /opt/openthinrdp/VERSION)" = "$V"
  check "no failed unit $1" test -z "$(rssh systemctl --failed --no-legend --plain)"
  check "xfreerdp3 starts $1" rssh "xfreerdp3 /version | grep -q 'FreeRDP version'"
}
