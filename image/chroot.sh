#!/bin/bash
# Users, services and system settings of OpenThinRDP: runs inside the new system of an image (customize.sh).
set -e
. /etc/openthinrdp/build.env
OTR=/opt/openthinrdp

freerdp() {
  # FreeRDP: the OpenThinRDP build with UDP (image/freerdp), Debian's from trixie-backports or trixie, or the
  # site's own packages
  case "$FREERDP_FROM" in
    openthinrdp)
      dpkg -s freerdp3-x11 >/dev/null 2>&1 || {
        echo "FREERDP_FROM=openthinrdp but freerdp3-x11 is not installed"
        exit 1
      }
      xfreerdp3 --buildconfig 2>/dev/null | grep -q 'WITH_RDPEUDP=ON' || {
        echo "the FreeRDP installed has no UDP transport"
        exit 1
      }
      ;;
    backports) apt-get install -y --no-install-recommends -t trixie-backports freerdp3-x11 ;;
    site) dpkg -s freerdp3-x11 >/dev/null 2>&1 || {
      echo "FREERDP_FROM=site but no freerdp3-x11 in debs/"
      exit 1
    } ;;
    debian | "") apt-get install -y --no-install-recommends freerdp3-x11 ;;
    *)
      echo "FREERDP_FROM=$FREERDP_FROM not known (build.conf): openthinrdp, backports, debian or site"
      exit 1
      ;;
  esac
}

newer_firmware() {
  # firmware of recent hardware that trixie does not have yet, from the newer linux-firmware of trixie-backports: the
  # Intel Wi-Fi 7 cards (BE200/BE201, iwlwifi-sc-*) and the Intel NPU of Core Ultra laptops (intel/vpu/vpu_50xx_*), both
  # asked by devices seen in the hardware tests
  if [ "$(dpkg --print-architecture)" = amd64 ]; then
    apt-get install -y --no-install-recommends -t trixie-backports firmware-iwlwifi firmware-intel-misc
  fi
  # and the Wi-Fi cards of Texas Instruments (wl12xx, wl18xx), which Debian's own set of an image leaves out
  apt-get install -y --no-install-recommends -t trixie-backports firmware-ti-connectivity
}

broadcom() {
  # Broadcom's own Wi-Fi driver (wl, broadcom-sta of Debian, non-free) for the Broadcom cards no free driver runs
  # (otr/broadcom), built for the kernel of the image. For PCs only: a Raspberry Pi runs with the free driver
  if [ "$(dpkg --print-architecture)" = amd64 ]; then
    K=$(ls /usr/lib/modules | sort -V | tail -1)
    python3 -I $OTR/run broadcom.build "$K" # (before it is made executable, below)
    # its table takes the network cards of class "other" (bc02sc80) of any vendor; otr/broadcom/card.py gives it only
    # the ones of Broadcom
    modinfo -k "$K" -F alias wl | grep -q '^pci:.*bc02sc80' || {
      echo "the Broadcom wl module has no PCI aliases"
      exit 1
    }
  fi
}

accounts() {
  # accounts: "kiosk" runs the X session without a password; "otradmin" administers (SSH with a key, sudo)
  id kiosk >/dev/null 2>&1 || useradd -m -s /bin/bash kiosk
  usermod -aG plugdev,video,audio,dialout,input kiosk
  # the TPM (group tss of tpm-udev): signing in with a PIN or a badge, FreeRDP uses the key kept there (otr/signin)
  getent group tss >/dev/null && usermod -aG tss kiosk
  # locked, NOT empty: the session of the kiosk (openthinrdp-session.service) needs no password, while an empty one
  # would let anybody log in as kiosk on a console
  passwd -l kiosk >/dev/null
  id otradmin >/dev/null 2>&1 || useradd -m -s /bin/bash otradmin
  usermod -aG sudo otradmin
  # the hash goes in through stdin, not in the arguments of a command (they show in the process list)
  if [ -n "$ADMIN_PASSWORD_HASH" ]; then
    printf 'otradmin:%s\n' "$ADMIN_PASSWORD_HASH" | chpasswd -e
  else
    usermod -p '!' otradmin
  fi
  passwd -l root >/dev/null
  cp -a /etc/skel/. /home/kiosk/
  chown -R kiosk:kiosk /home/kiosk
  chmod 0440 /etc/sudoers.d/openthinrdp
}

program_files() {
  # files of the kiosk user and of the services
  chmod 755 $OTR/*.sh $OTR/run
  systemd-tmpfiles --create /etc/tmpfiles.d/openthinrdp.conf
  # the map of the firmware files to their packages (otr/firmware): made here, where every firmware package of the image
  # is installed, so a device that removed the firmware of hardware it does not have still knows where to find it
  $OTR/run firmware catalog
  if [ -f /etc/openthinrdp/smb.cred ]; then chmod 600 /etc/openthinrdp/smb.cred; fi
}

language() {
  # language, time zone, keyboard. The locale of build.conf is generated (the programs that have its words use it
  # through LANGUAGE); the system's own is C.UTF-8, the one the scripts that read the numbers of other programs expect
  # (a decimal comma under it_IT, for one), except in an image in Chinese
  sed -i "s/^# *\(${LOCALE//./\\.}\)/\1/" /etc/locale.gen && locale-gen >/dev/null
  if [ "${LOCALE%%_*}" = zh ]; then update-locale LANG="$LOCALE"; else update-locale LANG=C.UTF-8; fi
  ln -sf "/usr/share/zoneinfo/$TIMEZONE" /etc/localtime
  echo "$TIMEZONE" >/etc/timezone
  printf 'XKBMODEL="pc105"\nXKBLAYOUT="%s"\nXKBVARIANT=""\nXKBOPTIONS=""\n' "$KEYBOARD" >/etc/default/keyboard
}

services() {
  # services, timers and masked units: the list an update sets again too (lib/units.sh)
  . $OTR/lib/units.sh
  units_set
  systemctl disable ssh 2>/dev/null || true # otr/apply.py turns it on with SSH=on and a key
}

splash() {
  # browser policies (security updates: their settings are files of the rootfs), boot splash
  $OTR/run browser policy
  $OTR/run splash theme
  plymouth-set-default-theme openthinrdp
  update-initramfs -u
  # the copy of a live stick into memory (image/live-toram.sh) is in the initramfs, else every start reads the stick
  [ ! -d /usr/lib/live/boot ] || for i in /boot/initrd.img-*; do lsinitramfs "$i" |
    grep -q "usr/lib/live/boot/9991-openthinrdp-toram.sh$" || {
      echo "the toram script is not in $i" >&2
      exit 1
    }; done
}

clean_up() {
  # the build settings (with the admin password hash) are not needed on the device
  rm -f /etc/openthinrdp/build.env

  # nothing of the package downloads and indexes in the image (the device fetches fresh indexes when it needs them)
  apt-get clean
  rm -f /var/cache/apt/*.bin
  rm -rf /var/lib/apt/lists/*

  # nothing that must differ from one device to another: each makes its own at the first start (the SSH host keys when
  # SSH is turned on, otr/apply.py)
  rm -f /etc/ssh/ssh_host_* /var/lib/dbus/machine-id /var/lib/systemd/random-seed
  : >/etc/machine-id
  # nor the logs of the build
  find /var/log -type f ! -path '/var/log/openthinrdp/*' -exec truncate -s 0 {} +
}

freerdp
newer_firmware
broadcom
accounts
program_files
language
services
splash
clean_up
