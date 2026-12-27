#!/bin/bash
# fw_split_check LIST SYSTEM FIRMWARE: of the two squashfs of the ISO, SYSTEM (the one the installer copies) holds
# none of the firmware files of LIST (paths as usr/lib/firmware/..., sorted in the C locale) and FIRMWARE holds them
# all. A squashfs that cannot be read, or lists nothing, is a failure and not "no firmware left in it". Sourced by
# image/iso/inside.sh and by the tests.
fw_split_check() {
  local t s r=0
  t=$(mktemp -d) || return 1
  for s in "$2" "$3"; do
    if ! unsquashfs -l "$s" >"$t/raw" 2>"$t/err" || ! sed -n 's|^squashfs-root/||p' "$t/raw" |
      LC_ALL=C sort >"$t/list" || [ ! -s "$t/list" ]; then
      echo "ERROR: $s cannot be listed: $(head -3 "$t/err")"
      rm -rf "$t"
      return 1
    fi
    if [ "$s" = "$2" ]; then
      LC_ALL=C comm -12 "$t/list" "$1" >"$t/in"
      [ ! -s "$t/in" ] || {
        echo "ERROR: firmware files still in $s: $(head -3 "$t/in")"
        r=1
      }
    else
      LC_ALL=C comm -13 "$t/list" "$1" >"$t/out"
      [ ! -s "$t/out" ] || {
        echo "ERROR: $s lacks files: $(head -3 "$t/out")"
        r=1
      }
    fi
  done
  rm -rf "$t"
  return "$r"
}
