#!/bin/bash
# Boot service (openthinrdp-boot.service): bring the system to a known state from the settings.
# Runs in parallel with the session of the kiosk (openthinrdp-session.service): nothing here may be needed before the
# login form.
. /opt/openthinrdp/lib/common.sh
# the errors of the settings ("- one a line") on one line, for the event log
one_line() { sed 's/^- //' | paste -sd ';' -; }
# the files the kiosk writes for root: in a directory of its own (lib/common.sh), never /tmp
otr_krun
# a hash of the PIN in a settings file goes to its file of root before the kiosk reads anything
"$OTR/run" settings.pin migrate
mkdir -p "$OTR_LIB" "$OTR_LOG"
touch "$OTR_EVENTS" "$OTR_LOG/session-hang.log"
chown "$OTR_KIOSK_USER:" "$OTR_EVENTS" "$OTR_LOG/session-hang.log" 2>/dev/null
# The TPM for signing in with a PIN or a badge (signin-key.sh): FreeRDP of the kiosk uses the key of the person kept
# there. A device installed before gets the group here; the session of the kiosk has it from its next start.
if getent group tss >/dev/null && ! id -nG "$OTR_KIOSK_USER" 2>/dev/null | tr ' ' '\n' | grep -qx tss; then
  may="the $OTR_KIOSK_USER account may use the TPM (group tss), from the next start of its session"
  usermod -aG tss "$OTR_KIOSK_USER" &&
    ev "sign-in with a PIN or a badge: $may"
fi

# A new device (installer, live system) is called "thinclient": it gets a name of its own from the MAC address of
# its network card, so devices installed from the same image do not report over each other in the management
# folder. Only while the name is still the default one: a name set later (dialog, central settings) stays.
# First thing: the settings dialog of a new device waits for it (otr/kiosk/firststart.py).
if [ "$(hostname)" = thinclient ]; then
  . "$OTR/lib/netif.sh"
  MAC=$(tr -d ':' <"/sys/class/net/$(main_nic)/address" 2>/dev/null)
  if [[ $MAC =~ ^[0-9a-f]{12}$ ]]; then
    N=thinclient-${MAC:6}
    T=$(mktemp)
    echo "HOSTNAME=$N" >"$T"
    if R=$("$OTR/save-config.sh" "$T" 2>&1); then
      ev "name of this device: $N (from its MAC address)"
    else
      # save-config.sh refuses everything when another setting of the device is not valid (a hand-written
      # openthinrdp.conf, an image built with settings of its own): the device would keep the shared name and nobody
      # would know why. The name alone does not depend on them; the reason goes to the log.
      hostnamectl set-hostname "$N" 2>/dev/null || hostname "$N"
      if grep -q '^127\.0\.1\.1' /etc/hosts; then
        sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$N/" /etc/hosts
      else printf '127.0.1.1\t%s\n' "$N" >>/etc/hosts; fi
      why="settings not valid, fix them in the settings dialog: $(echo "$R" | one_line)"
      ev "name of this device: $N (from its MAC address); $why"
    fi
    rm -f "$T"
  fi
fi

# A device that found its management folder in the domain (a file left by the old lookup) keeps it: the folder
# becomes the setting, once, and the file that held it goes. Where the setting is already there, only the file goes.
if [ -f "$OTR_LIB/share-from-domain" ]; then
  FD=$(head -1 "$OTR_LIB/share-from-domain" | tr -d '\r')
  if [ -n "$(cfg MGMT_SHARE)" ]; then
    rm -f "$OTR_LIB/share-from-domain"
  elif [[ $FD =~ ^(\\\\|//)[A-Za-z0-9.-]+[\\/][A-Za-z0-9\ ._\$\\/-]+$ ]]; then
    T=$(mktemp)
    printf 'MGMT_SHARE=%s\n' "$FD" >"$T"
    if R=$("$OTR/save-config.sh" "$T" 2>&1); then
      ev "management folder $FD kept as a setting (it was found in the domain)"
      rm -f "$OTR_LIB/share-from-domain"
    else
      why="tried again at the next start: $(echo "$R" | one_line)"
      ev "management folder $FD found in the domain could not be kept as a setting, $why"
    fi
    rm -f "$T"
  else rm -f "$OTR_LIB/share-from-domain"; fi
fi

# a disk (nearly) full is said at every start, in the events the manager shows: the updates wait for room
# (lib/apt.sh)
. "$OTR/lib/apt.sh"
disk_room 0 || {
  free=$(($(disk_free_kb /) / 1024))
  kept="$OTR_DISK_RESERVE_MB MB are kept free; the updates wait until there is room"
  ev "the disk is nearly full: $free MB free, $kept"
}

# network, DNS, time servers, updates, USB, SSH, keyboard
"$OTR/apply.sh" boot

# NTLM only (RDP_AUTH=ntlm): without a Kerberos configuration FreeRDP cannot try Kerberos at all
if [ "$(cfg RDP_AUTH)" = ntlm ]; then
  grep -q '^KRB5_CONFIG=' /etc/environment || echo 'KRB5_CONFIG=/dev/null' >>/etc/environment
elif grep -qx 'KRB5_CONFIG=/dev/null' /etc/environment; then sed -i '/^KRB5_CONFIG=\/dev\/null$/d' /etc/environment; fi

# APT sources: a system installed offline from the ISO only knows the cdrom
APT_LISTS=(/etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources)
if ! grep -qhsE '^(deb|URIs:) *https?://' "${APT_LISTS[@]}" 2>/dev/null; then
  cat >/etc/apt/sources.list.d/debian.sources <<'SRC'
Types: deb
URIs: http://deb.debian.org/debian
Suites: trixie trixie-updates trixie-backports
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://security.debian.org/debian-security
Suites: trixie-security
Components: main contrib non-free non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
SRC
  sed -i 's/^deb cdrom/# deb cdrom/' /etc/apt/sources.list 2>/dev/null
fi
# package lists never downloaded (offline install): fetch them once, in the background
have_lists=0
for f in /var/lib/apt/lists/*; do
  [ -e "$f" ] || continue
  case ${f##*/} in *lock* | *partial* | *auxfiles*) ;; *) have_lists=1 ;; esac
done
[ $have_lists = 0 ] && { (
  sleep 60
  apt_update now && ev "package lists fetched in the background" ||
    ev "package lists could not be fetched in the background (no mirror?), tried again at the next update"
) & }

# --- once, on a PC installed from the ISO only (not on the live image). A Raspberry Pi has no GRUB: its image is
# built with the silent command line (/etc/default/raspi-extra-cmdline) and keeps Debian's initramfs (MODULES=most:
# the SD card, USB disk and display drivers are all there, whatever the board boots from)
if [ -f /etc/default/grub ] && [ -d /boot/grub ]; then
  # the boot menu: silent, or with Windows (lib/common.sh; done at the installation, here for the other devices)
  grub_setup
  # initramfs with the drivers of THIS machine only (on a thin client 137 MB -> 18 MB, a few seconds less of
  # boot from eMMC). It has to happen on the device, not in the image. The graphics and wired network drivers in
  # use go in explicitly so the splash and an early network keep working. Never a Wi-Fi driver: nothing uses it
  # before the disk, and loaded there it misses the half it asks for later (iwlwifi without iwlmvm), so after a
  # kernel update the device would have no Wi-Fi adapter at all.
  wifi_mod() { modinfo -F depends "$1" 2>/dev/null | tr ',' '\n' | grep -qx -E 'cfg80211|mac80211'; }
  if [ ! -f "$OTR_LIB/.initramfs-dep" ]; then
    sed -i 's/^MODULES=.*/MODULES=dep/' /etc/initramfs-tools/initramfs.conf
    for d in /sys/class/drm/card[0-9]/device/driver /sys/class/net/*/device/driver; do
      m=$(basename "$(readlink -f "$d")" 2>/dev/null)
      [ -n "$m" ] && modinfo "$m" >/dev/null 2>&1 || continue
      wifi_mod "$m" && continue
      grep -qx "$m" /etc/initramfs-tools/modules || echo "$m" >>/etc/initramfs-tools/modules
    done
    if flock -w 900 /run/openthinrdp-initramfs.lock update-initramfs -u >/dev/null 2>&1; then
      touch "$OTR_LIB/.initramfs-dep"
    else
      why="another update held the lock, or update-initramfs failed"
      ev "initramfs for this machine not built ($why): tried again at the next start"
    fi
  fi
fi

# the live system on a USB stick: a partition to keep the settings, made at the first start (persist.sh)
otr_installed || "$OTR/persist.sh"
exit 0
