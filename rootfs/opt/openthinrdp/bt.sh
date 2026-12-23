#!/bin/bash
# Bluetooth: headsets, keyboards, mice paired from the device (the Bluetooth page of the settings, asked
# through otrd). Runs as root:
#   bt.sh scan         the devices around after 8 s of scanning, one per line: MAC<TAB>name<TAB>1 when paired
#   bt.sh pair MAC     paired, trusted (it comes back by itself at every start) and connected
#   bt.sh remove MAC   forgotten
# A device that asks for a code typed on it (some keyboards) cannot be paired from here: no agent shows it.
# Pairing is "just works": nothing is shown on either side, so the page shows the address of each device and says that the
# pairing is not verified (a device of the same name could answer).
# Exit: 0 done, 1 failed, 2 bad use or address, 3 no adapter, 4 not installed, 5 wrong PIN, 6 busy, 7 service not started.
# A failure with a reason prints one line in the language of the device; the page shows it.
. /opt/openthinrdp/lib/common.sh
otr_lang
# OTR_BT_SYS and OTR_LOCK_WAIT: only for the tests (otrd does not pass the environment of the kiosk)
ls "${OTR_BT_SYS:-/sys/class/bluetooth}"/hci* >/dev/null 2>&1 || { echo "$L_BT_NOADAPTER"; exit 3; }
# one run at a time: two pages (or a scan and a pairing) would make two bluetoothctl sessions collide
exec 9>/run/openthinrdp-bt.lock; flock -w "${OTR_LOCK_WAIT:-60}" 9 || { echo "$L_BT_BUSY"; exit 6; }
# not in the image: installed the first time this page is used; the audio of the session restarted so that it
# sees the Bluetooth part of PipeWire (headsets)
if ! command -v bluetoothctl >/dev/null; then
  "$OTR/need.sh" bluetooth || { ev "Bluetooth: the package could not be installed"; echo "$L_BT_NOINSTALL"; exit 4; }
  u=$(id -u "$OTR_KIOSK_USER" 2>/dev/null) && runuser -u "$OTR_KIOSK_USER" -- env XDG_RUNTIME_DIR="/run/user/$u" \
    systemctl --user restart wireplumber >/dev/null 2>&1
fi
# the image keeps the Bluetooth service off (hook.chroot): started when this page is used, and enabled once a device
# is paired, so that at every start the adapter brings it up and the paired devices come back by themselves
systemctl is-active -q bluetooth || { systemctl start bluetooth 2>/dev/null; sleep 1
  systemctl is-active -q bluetooth || { ev "Bluetooth: the service did not start"; echo "$L_BT_NOSTART"; exit 7; }; }
macok(){ [[ $1 =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]]; }
m=$(echo "${2:-}" | tr 'a-f' 'A-F')
# pairing and removing come from the settings, behind their PIN: for the kiosk account the PIN typed, on stdin (5)
case "$1" in pair|remove)
  if otr_from_kiosk; then IFS= read -r PIN || PIN=""; case $(printf '%s\n' "$PIN" | "$OTR/settings-pin.sh" check) in ok) ;; locked) echo "$L_BAD_PIN_LOCKED"; exit 5 ;; *) echo "$L_BAD_PIN_NEEDED"; exit 5 ;; esac; fi ;;
esac
case "$1" in
  scan)
    rfkill unblock bluetooth 2>/dev/null; bluetoothctl power on >/dev/null 2>&1
    bluetoothctl --timeout 8 scan on >/dev/null 2>&1
    p=$(bluetoothctl devices Paired 2>/dev/null | awk '{print $2}')
    bluetoothctl devices 2>/dev/null | while read -r _ d n; do
      # a device without a name shows its address with dashes: nothing anybody recognises
      macok "$d" && [ -n "$n" ] && [ "$n" != "${d//:/-}" ] || continue
      # the name is text from the device: no tab, no control character (it would add a column or fake the paired flag), 60
      # characters at most
      n=$(printf '%s' "$n" | tr -d '[:cntrl:]' | cut -c1-60); [ -n "${n//[[:space:]]/}" ] || continue
      printf '%s\t%s\t%s\n' "$d" "$n" "$(grep -qx "$d" <<< "$p" && echo 1 || echo 0)"
    done ;;
  pair)
    macok "$m" || exit 2
    n=$(bluetoothctl info "$m" 2>/dev/null | sed -n 's/^[[:space:]]*Name: //p' | head -1 | tr -d '[:cntrl:]' | cut -c1-60)
    if bluetoothctl --agent NoInputNoOutput --timeout 25 pair "$m" 2>&1 | grep -qiE 'Pairing successful|AlreadyExists'; then
      bluetoothctl trust "$m" >/dev/null 2>&1; bluetoothctl --timeout 10 connect "$m" >/dev/null 2>&1
      systemctl enable bluetooth >/dev/null 2>&1
      ev "Bluetooth: $n ($m) paired"; exit 0
    fi
    ev "Bluetooth: pairing $n ($m) failed"; exit 1 ;;
  remove)
    macok "$m" || exit 2
    out=$(bluetoothctl remove "$m" 2>&1); rc=$?
    # the exit code of older bluetoothctl is 0 even when the device was not removed: its words count too
    if [ $rc != 0 ] || grep -qi 'fail\|not available' <<< "$out"; then ev "Bluetooth: removing $m failed: $(tail -1 <<< "$out" | tr -d '[:cntrl:]' | cut -c1-120)"; echo "$L_BT_REMOVE_FAIL"; exit 1; fi
    ev "Bluetooth: $m removed"
    # the last paired device gone: the service off again at the next starts
    [ -z "$(bluetoothctl devices Paired 2>/dev/null)" ] && systemctl disable bluetooth >/dev/null 2>&1; exit 0 ;;
  *) echo "usage: bt.sh scan | pair MAC | remove MAC" >&2; exit 2 ;;
esac
