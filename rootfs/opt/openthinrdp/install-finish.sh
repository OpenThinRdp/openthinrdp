#!/bin/bash
# The end of an installation from the ISO, in the installed system: the installer (otr/install) runs it there, after
# it copied the system and installed the boot loader.
#   install-finish.sh CDROM [FIRMWARE]
#     CDROM     the device the installer started from (the stick): its settings partition, if any, is read
#     FIRMWARE  live/firmware.squashfs of the ISO, mounted by the installer
# Steps, each on its own: a failed one is said in the events and the others go on.
#   1. the initramfs is not made while packages go (update_initramfs=no), once at the end
#   2. the firmware of this hardware (firmware.sh install)
#   3. the site the manager wrote on the stick (site-stick.sh import), then the settings of the live stick (persist.sh
#      import): what was set live wins
#   4. the boot menu (grub_setup, lib/common.sh): silent from the first start; installed alongside Windows (the mark
#      .dualboot, made by the installer), the menu with Windows in it
#   5. the live system and the installer's tool removed, all at once
#   6. the microcode of the other CPU maker removed (both are in the image, for any PC)
#   7. the initramfs, once
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/apt.sh"
CD=${1:-}
FW=${2:-}
# FI_*: other places, for the tests
FI_IRCONF=${FI_IRCONF:-/etc/initramfs-tools/update-initramfs.conf}
FI_CPUINFO=${FI_CPUINFO:-/proc/cpuinfo}
t0=$SECONDS
# purge PKG...: only these packages, never what apt would take with them (lib/apt.sh)
purge() {
  local r
  r=$(apt_purge_only '' "$@") || {
    ev "installation: $* not removed, $r"
    return 1
  }
}

# 1.
irv=""
if [ -f "$FI_IRCONF" ]; then
  irv=$(sed -n 's/^update_initramfs=//p' "$FI_IRCONF" | tail -1)
  sed -i 's/^update_initramfs=.*/update_initramfs=no/' "$FI_IRCONF"
fi
# 2.
if [ -n "$FW" ]; then "$OTR/firmware.sh" install "$FW" || ev "installation: the firmware step failed"; fi
# 3.
if [ -n "$CD" ]; then "$OTR/site-stick.sh" import "$CD" ||
  ev "installation: the site on the stick could not be read"; fi
if [ -n "$CD" ]; then "$OTR/persist.sh" import "$CD" ||
  ev "installation: the settings of the stick could not be read"; fi
# 4.
grub_setup || ev "installation: update-grub failed (the boot menu is set at the first start)"
# 5.
purge live-boot live-boot-initramfs-tools live-config live-config-systemd live-config-sysvinit live-tools squashfs-tools
# 6.
if grep -qs '^vendor_id.*GenuineIntel' "$FI_CPUINFO"; then
  purge amd64-microcode
elif grep -qs '^vendor_id.*AuthenticAMD' "$FI_CPUINFO"; then purge intel-microcode; fi
# 7.
if [ -f "$FI_IRCONF" ]; then sed -i "s/^update_initramfs=.*/update_initramfs=${irv:-yes}/" "$FI_IRCONF"; fi
if [ -z "${FI_NO_INITRAMFS:-}" ]; then update-initramfs -u -k all >/dev/null 2>&1 ||
  ev "installation: update-initramfs failed"; fi
ev "installation: finished in $((SECONDS - t0)) s (firmware, settings, boot menu, live packages, initramfs)"
exit 0
