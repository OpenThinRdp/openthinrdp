# limit=7200
# The update package installed on the Raspberry Pi image in QEMU (tests/rpi-qemu.sh, emulated). The image is the one
# of an earlier version, next to the ISO: openthinrdp-<version>-rpi-arm64.img.xz (image/build-rpi.sh).
scenario() {
  local img old
  img=$(ls "$ISOS"/openthinrdp-*-rpi-arm64.img.xz 2>/dev/null | sort -V | tail -1)
  [ -n "$img" ] ||
    notrun "no Raspberry Pi image next to the ISO ($ISOS/openthinrdp-<version>-rpi-arm64.img.xz): image/build-rpi.sh"
  old=${img##*/openthinrdp-}
  old=${old%-rpi-arm64.img.xz}
  [ "$old" != "$V" ] && [ "$(printf '%s\n' "$old" 0.4.3 | sort -V | head -1)" = 0.4.3 ] ||
    notrun "the Raspberry Pi image is $old: from 0.4.3 to below $V is needed"
  xz -dc "$img" >"$S/rpi.img"
  disk_access "$S/rpi.img"
  "$ROOT/tests/rpi-qemu.sh" start "$S/rpi.img" "$S/rpi" 4 || fail "the image did not start"
  "$ROOT/tests/rpi-qemu.sh" wait "$S/rpi" "$KEY" 1800 || {
    tail -20 "$S/rpi/serial.log"
    fail "no ssh on the Raspberry Pi image"
  }
  rssh() { "$ROOT/tests/rpi-qemu.sh" ssh "$S/rpi" "$KEY" "$@"; }
  rssh 'mkdir /tmp/p && sudo -n tar -xzf - -C /tmp/p' <"$(ls "$PKG"/*.tar.gz)" || fail "the package could not be copied"
  rssh 'cd /tmp/p && sudo -n bash ./install.sh' >"$S/install.log" 2>&1 || {
    tail -30 "$S/install.log"
    fail "install.sh failed on arm64"
  }
  check "version $V" test "$(rssh cat /opt/openthinrdp/VERSION)" = "$V"
  check "no failed unit" test -z "$(rssh systemctl --failed --no-legend --plain)"
  check "xfreerdp3 starts" rssh "xfreerdp3 /version | grep -q 'FreeRDP version'"
  "$ROOT/tests/rpi-qemu.sh" stop "$S/rpi"
}
