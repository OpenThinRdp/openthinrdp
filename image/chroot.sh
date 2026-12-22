#!/bin/bash
# Users, services and system settings of OpenThinRDP: runs inside the new system of an image (customize.sh).
set -e
. /etc/openthinrdp/build.env
OTR=/opt/openthinrdp

# FreeRDP: the OpenThinRDP build with UDP (image/freerdp), Debian's from trixie-backports or trixie, or the
# site's own packages
case "$FREERDP_FROM" in
  openthinrdp)
    dpkg -s freerdp3-x11 >/dev/null 2>&1 || { echo "FREERDP_FROM=openthinrdp but freerdp3-x11 is not installed"; exit 1; }
    xfreerdp3 --buildconfig 2>/dev/null | grep -q 'WITH_RDPEUDP=ON' || { echo "the FreeRDP installed has no UDP transport"; exit 1; } ;;
  backports) apt-get install -y --no-install-recommends -t trixie-backports freerdp3-x11 ;;
  site)      dpkg -s freerdp3-x11 >/dev/null 2>&1 || { echo "FREERDP_FROM=site but no freerdp3-x11 in debs/"; exit 1; } ;;
  *)         apt-get install -y --no-install-recommends freerdp3-x11 ;;
esac

# firmware of recent hardware that trixie does not have yet, from the newer linux-firmware of trixie-backports: the
# Intel Wi-Fi 7 cards (BE200/BE201, iwlwifi-sc-*) and the Intel NPU of Core Ultra laptops (intel/vpu/vpu_50xx_*), both
# asked by devices seen in the hardware tests
apt-get install -y --no-install-recommends -t trixie-backports firmware-iwlwifi firmware-intel-misc
# and the Wi-Fi cards of Texas Instruments (wl12xx, wl18xx), which Debian's own set of an image leaves out
apt-get install -y --no-install-recommends -t trixie-backports firmware-ti-connectivity

# Broadcom's own Wi-Fi driver (wl, broadcom-sta of Debian, non-free) for the Broadcom cards no free driver runs
# (wifi-broadcom.sh says which), built for the kernel of the image: only the module stays (wl-build.sh). A device
# whose card runs with it builds it again for each new kernel Debian's security updates bring (wl-build.sh new).
K=$(ls /usr/lib/modules | sort -V | tail -1)
bash $OTR/wl-build.sh "$K"   # (before the scripts are made executable, below)
# its table takes the network cards of class "other" (bc02sc80) of any vendor; wifi-broadcom.sh loads it only for a Broadcom one
modinfo -k "$K" -F alias wl | grep -q '^pci:.*bc02sc80' || { echo "the Broadcom wl module has no PCI aliases"; exit 1; }

# accounts: "kiosk" runs the X session without a password; "otradmin" administers (SSH with a key, sudo)
id kiosk >/dev/null 2>&1 || useradd -m -s /bin/bash kiosk
usermod -aG plugdev,video,audio,dialout,input kiosk
# the TPM (group tss of tpm-udev): signing in with a PIN or a badge, FreeRDP uses the key kept there (signin-key.sh)
getent group tss >/dev/null && usermod -aG tss kiosk
# locked, NOT empty: the session of the kiosk (openthinrdp-session.service) needs no password, while an empty one would let anybody
# log in as kiosk on a console
passwd -l kiosk >/dev/null
id otradmin >/dev/null 2>&1 || useradd -m -s /bin/bash otradmin
usermod -aG sudo otradmin
# the hash goes in through stdin, not in the arguments of a command (they show in the process list)
if [ -n "$ADMIN_PASSWORD_HASH" ]; then printf 'otradmin:%s\n' "$ADMIN_PASSWORD_HASH" | chpasswd -e; else usermod -p '!' otradmin; fi
passwd -l root >/dev/null
cp -a /etc/skel/. /home/kiosk/; chown -R kiosk:kiosk /home/kiosk
chmod 0440 /etc/sudoers.d/openthinrdp

# files of the kiosk user and of the services
chmod 755 $OTR/*.sh
mkdir -p /var/log/openthinrdp /var/lib/openthinrdp
touch /var/log/openthinrdp/events.log; chown kiosk: /var/log/openthinrdp/events.log
# the map of the firmware files to their packages (firmware.sh): made here, where every firmware package of the image
# is installed, so a device that removed the firmware of hardware it does not have still knows where to find it
$OTR/firmware.sh map
[ -f /etc/openthinrdp/smb.cred ] && chmod 600 /etc/openthinrdp/smb.cred

# fast DHCP: no ARP probe (~5 s), no initial delay, no IPv6; in the background, so ifup returns at once
# without a cable (with "timeout 0" it waited for ever and blocked ifdown)
for o in noarp nodelay ipv4only 'timeout 0' background; do grep -qx "$o" /etc/dhcpcd.conf || echo "$o" >> /etc/dhcpcd.conf; done

# language, time zone, keyboard. The locale of build.conf is generated (the programs that have its words use it through
# LANGUAGE); the system's own is C.UTF-8, the one the scripts that read the numbers of other programs expect (a decimal
# comma under it_IT, for one), except in an image in Chinese
sed -i "s/^# *\(${LOCALE//./\\.}\)/\1/" /etc/locale.gen && locale-gen >/dev/null
if [ "${LOCALE%%_*}" = zh ]; then update-locale LANG="$LOCALE"; else update-locale LANG=C.UTF-8; fi
ln -sf "/usr/share/zoneinfo/$TIMEZONE" /etc/localtime; echo "$TIMEZONE" > /etc/timezone
printf 'XKBMODEL="pc105"\nXKBLAYOUT="%s"\nXKBVARIANT=""\nXKBOPTIONS=""\n' "$KEYBOARD" > /etc/default/keyboard

# services, timers and masked units: the list an update sets again too (lib/units.sh)
. $OTR/lib/units.sh; units_set
systemctl disable ssh 2>/dev/null || true          # apply.sh turns it on with SSH=on and a key

# browser policies (security updates: their settings are files of the rootfs, security-updates.sh), boot splash
$OTR/browser-policy.sh
plymouth-set-default-theme openthinrdp
update-initramfs -u
# the copy of a live stick into memory (image/live-toram.sh) is in the initramfs, else every start reads the stick
[ ! -d /usr/lib/live/boot ] || for i in /boot/initrd.img-*; do lsinitramfs "$i" | grep -q "usr/lib/live/boot/9991-openthinrdp-toram.sh$" || { echo "the toram script is not in $i" >&2; exit 1; }; done

# the build settings (with the admin password hash) are not needed on the device
rm -f /etc/openthinrdp/build.env

# nothing of the package downloads and indexes in the image (the device fetches fresh indexes when it needs them)
apt-get clean
rm -f /var/cache/apt/*.bin
rm -rf /var/lib/apt/lists/*

# nothing that must differ from one device to another: each makes its own at the first start (the SSH host keys when
# SSH is turned on, apply.sh)
rm -f /etc/ssh/ssh_host_* /var/lib/dbus/machine-id /var/lib/systemd/random-seed
: > /etc/machine-id
# nor the logs of the build
find /var/log -type f ! -path '/var/log/openthinrdp/*' -exec truncate -s 0 {} +
