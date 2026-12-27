# Installing from the ISO, and the installed disks kept for the other scenarios. Sourced after vm.sh.
# Uses ISO, ISO_SHA, CACHE.

# unattended_install FW DISK VARS [vm_start options]: the "Unattended install" entry of the boot menu, to the end. The
# ISO is a USB stick, as on a real PC; MEDIA=cdrom: a CD drive, as in a virtual machine
# (the installer restarts, which ends QEMU here)
unattended_install() {
  local fw=$1 disk=$2 vars=$3 slow=1; shift 3
  [ "$fw" = secureboot ] && slow=6
  vm_start --fw "$fw" --vars "$vars" --disk "$disk" "--$([ "${MEDIA:-stick}" = stick ] && echo stick ||
    echo cdrom)" "$ISO" --no-reboot "$@"
  need $((90 * slow)) "the boot menu of the ISO" screen_has 'Unattended'
  vm_key u
  need $((900 * slow)) "the installer finished and restarted" vm_stopped
  wait "$VM_PID" 2>/dev/null
  VM_PID=""
}

# base_disk FW: sets BASE (a disk installed from the ISO, never started) and BASE_VARS; installed once per ISO
base_disk() {
  local fw=$1 key="base-${ISO_SHA:0:16}-$1-${MEDIA:-stick}-${DISK_SIZE:-16G}"
  BASE=$CACHE/$key.qcow2
  BASE_VARS=$CACHE/$key.vars
  exec 7>"$CACHE/$key.lock"
  flock 7
  if [ ! -f "$BASE" ]; then
    say "installing the base disk ($fw)"
    rm -f "$BASE.part" "$BASE_VARS"
    qemu-img create -q -f qcow2 "$BASE.part" "${DISK_SIZE:-16G}"
    unattended_install "$fw" "$BASE.part" "$BASE_VARS"
    disk_mount "$BASE.part"
    [ -f "$S/mnt/opt/openthinrdp/VERSION" ] || fail "the installed disk has no OpenThinRDP system"
    disk_umount
    mv "$BASE.part" "$BASE"
  fi
  flock -u 7
}

# device FW [SETTING=VALUE]...: a started thin client of its own, installed from the ISO, reachable by ssh
device() {
  local fw=$1; shift
  base_disk "$fw"
  DISK=$S/disk.qcow2
  VARS=$S/vars.fd
  overlay "$BASE" "$DISK"
  [ -f "$BASE_VARS" ] && cp "$BASE_VARS" "$VARS"
  disk_access "$DISK" "$@"
  vm_start --fw "$fw" --vars "$VARS" --disk "$DISK" "${VM_EXTRA[@]}"
  need "$([ "$fw" = secureboot ] && echo 900 || echo 180)" "ssh answers" vm_ssh true
}
