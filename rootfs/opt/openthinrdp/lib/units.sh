# The units of the system as OpenThinRDP wants them, one list for the device made from the image (image/chroot.sh,
# also the Raspberry Pi image) and for the one brought up to date by an update (install.sh of the package, step 5): a
# service added or a unit masked in a new version reaches every device. With two lists, a
# mask set by a newer image would never reach the devices installed from an older one. Sourced; no other library needed.

# the services and timers of OpenThinRDP, and the clock; the screen of the kiosk is a service, not the
# automatic login on tty1
OTR_UNITS_ON="openthinrdp-broadcom.service openthinrdp-firewall.service openthinrdp-site-stick.service
  openthinrdp-secrets.service openthinrdp-network.service openthinrdp-boot.service
  openthinrdp-report.timer openthinrdp-report.path openthinrdp-schedule.timer openthinrdp-keep-log.service
  openthinrdp-firmware.timer openthinrdp-otrd.socket openthinrdp-session.service
  openthinrdp-update-resume.service systemd-timesyncd.service"
# never: a kiosk does not sleep (its sessions would drop); e2scrub_all, a weekly check of LVM snapshots the device has
# none of; console-setup, the console font, while the screen is the kiosk's from the boot splash on. (The image has no
# NetworkManager, ModemManager, cups or avahi to switch off; bluez comes with need.sh only when the Bluetooth page is
# used, and then it must run.)
# (wait-online would hold the boot for a network the sign-in screen does not need)
OTR_UNITS_MASKED="sleep.target suspend.target hibernate.target hybrid-sleep.target e2scrub_all.timer
  console-setup.service systemd-networkd-wait-online.service"
# generators never run: systemd-ssh-generator (systemd 256 and later) opens SSH on vsock and on a local socket for
# virtual machines and containers; the device has its own sshd (apply.sh, SSH=on). Where vsock has no address of its
# own it wrote "Failed to query local AF_VSOCK CID" at every reload, and the self test counted those lines as errors
# of the kernel. Masked the way systemd.generator(7) says: a link to /dev/null of the same name in /etc.
OTR_GENERATORS_MASKED="systemd-ssh-generator"

# units_set: enables, disables and masks as above; Debian's security updates never masked (their timers follow
# SECURITY_UPDATES, apply.sh). Fails when a unit of OpenThinRDP is missing (the build stops; an update logs it).
units_set() {
  systemctl enable $OTR_UNITS_ON || return 1
  systemctl disable getty@tty1.service 2>/dev/null || true
  systemctl mask $OTR_UNITS_MASKED || return 1
  local d=${OTR_GENERATOR_DIR:-/etc/systemd/system-generators} g
  mkdir -p "$d" || return 1
  for g in $OTR_GENERATORS_MASKED; do ln -sfn /dev/null "$d/$g" || return 1; done
  systemctl unmask apt-daily.timer apt-daily-upgrade.timer
}
