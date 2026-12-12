#!/bin/bash
# The end of an installation from the ISO, in the installed system (0.4.3): the preseed late_command (image/lb/
# preseed.cfg.in) runs it with in-target, after the installer copied the image and installed the boot loader, before
# the installer's own last steps (it removes the live packages and reboots). Before 0.4.3 these were lines of shell in
# the preseed, untested; the installer then made the initramfs two or three times over (once for every live package
# it removed), about a minute of the installation.
#   install-finish.sh CDROM [FIRMWARE]
#     CDROM     the device the installer read the image from (the stick): its settings partition, if any, is read
#     FIRMWARE  live/firmware.squashfs of the ISO, mounted by the late_command (the installer's own system has the ISO)
# Steps, each on its own: a failed one is said in the events and the others go on.
#   1. the initramfs is not made while packages go (update_initramfs=no), once at the end
#   2. the firmware of this hardware (firmware.sh install)
#   3. the site the manager wrote on the stick (site-stick.sh import), then the settings of the live stick (persist.sh
#      import): what was set live wins
#   4. the boot menu (grub_setup, lib/common.sh): silent from the first start; installed alongside Windows, the menu
#      with Windows in it (the mark .dualboot)
#   5. the live packages removed here, all at once (the installer's 14remove-live-packages then finds none)
#   6. the microcode of the other CPU maker removed (both are in the image, for any PC)
#   7. the line of the installer for a CD drive out of /etc/fstab: the kiosk account could mount a disc with it ("user"),
#      past the USB rules (USB_LOCAL); thin clients have no drive
#   8. the initramfs, once
. /opt/openthinrdp/lib/common.sh
CD=${1:-}; FW=${2:-}
# FI_*: other places, for the tests
FI_IRCONF=${FI_IRCONF:-/etc/initramfs-tools/update-initramfs.conf}
FI_FSTAB=${FI_FSTAB:-/etc/fstab}
FI_CPUINFO=${FI_CPUINFO:-/proc/cpuinfo}
FI_CMDLINE=${FI_CMDLINE:-/proc/cmdline}
t0=$SECONDS
installed(){ dpkg-query -W -f '${db:Status-Abbrev}' "$1" 2>/dev/null | grep -q '^ii'; }
# purge PKG...: only these packages, never what apt would take with them (checked first)
purge(){ local p=() x other
  for x in "$@"; do installed "$x" && p+=("$x"); done
  [ ${#p[@]} -gt 0 ] || return 0
  other=$(LC_ALL=C apt-get -s purge "${p[@]}" 2>/dev/null | awk '/^Purg /{print $2}' | grep -vxF -f <(printf '%s\n' "${p[@]}"))
  [ -z "$other" ] || { ev "installation: ${p[*]} not removed, apt would take $(echo $other) with them"; return 1; }
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=120 purge -y -q "${p[@]}" >/dev/null 2>&1 \
    || { ev "installation: the removal of ${p[*]} failed"; return 1; }; }

# 1.
irv=""
if [ -f "$FI_IRCONF" ]; then
  irv=$(sed -n 's/^update_initramfs=//p' "$FI_IRCONF" | tail -1)
  sed -i 's/^update_initramfs=.*/update_initramfs=no/' "$FI_IRCONF"
fi
# 2.
if [ -n "$FW" ]; then "$OTR/firmware.sh" install "$FW" || ev "installation: the firmware step failed"; fi
# 3.
if [ -n "$CD" ]; then "$OTR/site-stick.sh" import "$CD" || ev "installation: the site on the stick could not be read"; fi
if [ -n "$CD" ]; then "$OTR/persist.sh" import "$CD" || ev "installation: the settings of the stick could not be read"; fi
# 4.
grep -qw otr.dualboot "$FI_CMDLINE" 2>/dev/null && { mkdir -p "$OTR_LIB"; touch "$OTR_LIB/.dualboot"; }
grub_setup || ev "installation: update-grub failed (the boot menu is set at the first start)"
# 5.
purge live-boot live-boot-initramfs-tools live-config live-config-systemd live-config-sysvinit live-tools
# 6.
if grep -qs '^vendor_id.*GenuineIntel' "$FI_CPUINFO"; then purge amd64-microcode
elif grep -qs '^vendor_id.*AuthenticAMD' "$FI_CPUINFO"; then purge intel-microcode; fi
# 7.
[ -f "$FI_FSTAB" ] && sed -i -E '/^\/dev\/sr[0-9]+[[:space:]]+\/media\/cdrom[0-9]*[[:space:]]/d' "$FI_FSTAB"
# 8.
if [ -f "$FI_IRCONF" ]; then sed -i "s/^update_initramfs=.*/update_initramfs=${irv:-yes}/" "$FI_IRCONF"; fi
if [ -z "${FI_NO_INITRAMFS:-}" ]; then update-initramfs -u -k all >/dev/null 2>&1 || ev "installation: update-initramfs failed"; fi
ev "installation: finished in $((SECONDS - t0)) s (firmware, settings, boot menu, live packages, initramfs)"
exit 0
