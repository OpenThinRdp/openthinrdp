#!/bin/sh
# OpenThinRDP: the system of a live stick copied into memory at start, when the PC has memory enough for it and for the
# session: a stick reads slowly, and every program read from it the first time waited for it. Only filesystem.squashfs
# (the system) is copied; the firmware (firmware.squashfs) stays on the stick, read by the drivers once at start.
# The stick stays mounted at /run/live/medium as without the copy: its persistence and its site partition are found
# there (otr/install/stick.py, site.py). Off with otr.toram=off on the kernel line; live-boot's own toram goes first.
# OTR_LIVE_BOOT, OTR_MEMINFO, OTR_RAM: other places, for the tests.
# Installed in the initramfs as /usr/lib/live/boot/9991-openthinrdp-toram.sh (image/customize.sh): live-boot reads its
# scripts in order, and this one wraps Verify_checksums, the step live-boot runs on the medium just before using it.

# live-boot's own Verify_checksums, kept under another name. When live-boot has no such function in that file (another
# version), say so on the console and leave live-boot's step alone: the system then starts from the stick, as without
# this script, not with a call to a function that does not exist.
eval "$(sed -n '/^Verify_checksums ()/,$p' "${OTR_LIVE_BOOT:-/usr/lib/live/boot}/0030-verify-checksums" 2>/dev/null |
  sed '1s/^Verify_checksums ()/Lb_verify_checksums ()/')"
if ! type Lb_verify_checksums >/dev/null 2>&1; then
  echo "OpenThinRDP: Verify_checksums not found in live-boot, the system is not copied into memory" >&2
  return 0 2>/dev/null || exit 0
fi

Verify_checksums() {
  Lb_verify_checksums "$@" || return $?
  Otr_toram "${1}"
  return 0
}

Otr_toram() {
  _otr_src="${1}/${LIVE_MEDIA_PATH:-live}"
  _otr_sys="${_otr_src}/filesystem.squashfs"
  [ -f "${_otr_sys}" ] || return 0
  for _otr_p in ${LIVE_BOOT_CMDLINE}; do
    case "${_otr_p}" in
      otr.toram=off | toram | toram=*) return 0 ;;
    esac
  done
  # KiB: the system, and 2.5 GiB left for the session (a 4 GB PC copies it, a 2 GB one does not)
  _otr_size=$(($(ls -lL "${_otr_sys}" | awk '{print $5}') / 1024))
  _otr_mem=$(awk '/^MemTotal:/{print $2}' "${OTR_MEMINFO:-/proc/meminfo}")
  [ "${_otr_mem}" -ge $((_otr_size + 2621440)) ] || return 0
  _otr_ram=${OTR_RAM:-/run/live/otr-ram}
  mkdir -p "${_otr_ram}"
  mount -t tmpfs -o size=$((_otr_size + 16384))k,mode=0755 tmpfs "${_otr_ram}" || {
    rmdir "${_otr_ram}"
    return 0
  }
  mkdir -p "${_otr_ram}/${LIVE_MEDIA_PATH:-live}"
  _otr_lnfail=
  for _otr_f in "${_otr_src}"/*; do
    [ "${_otr_f}" = "${_otr_sys}" ] || ln -s "${_otr_f}" "${_otr_ram}/${LIVE_MEDIA_PATH:-live}/" || _otr_lnfail=1
  done
  if [ -z "${_otr_lnfail:-}" ] && cp "${_otr_sys}" "${_otr_ram}/${LIVE_MEDIA_PATH:-live}/filesystem.squashfs"; then
    # the images are taken from here now (live-boot's Live() uses this variable next)
    livefs_root="${_otr_ram}"
  else
    echo "OpenThinRDP: the system could not be copied into memory, it starts from the stick" >&2
    umount "${_otr_ram}"
    rmdir "${_otr_ram}"
  fi
  return 0
}
