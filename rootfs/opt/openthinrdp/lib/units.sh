# The units of the system as OpenThinRDP wants them, one list for the image (image/chroot.sh, the Raspberry Pi too) and
# for the update (install.sh of the package): a service added or a unit masked in a new version reaches every device.
# Sourced; no other library needed.

# the services and timers of OpenThinRDP, the screen of the kiosk among them, and the clock. Not
# openthinrdp-schedule.timer: only on a device with hours or jobs; nor openthinrdp-proxy.service: only when PROXY names
# a user (otr/apply.py)
OTR_UNITS_ON=(openthinrdp-broadcom.service openthinrdp-firewall.service openthinrdp-site-stick.service
  openthinrdp-secrets.service openthinrdp-network.service openthinrdp-boot.service openthinrdp-report.timer
  openthinrdp-report.path openthinrdp-keep-log.service openthinrdp-firmware.timer openthinrdp-otrd.socket
  openthinrdp-session.service openthinrdp-update-resume.service systemd-timesyncd.service)
# never: a kiosk does not sleep (its sessions would drop); e2scrub_all, a weekly check of LVM snapshots the device has
# none of; console-setup, the console font, while the screen is the kiosk's from the boot splash on; wait-online, which
# would hold the boot for a network the sign-in screen does not need; ctrl-alt-del, which restarts the device from the
# text console seen while X is not there (with X the keys are its own)
OTR_UNITS_MASKED=(sleep.target suspend.target hibernate.target hybrid-sleep.target e2scrub_all.timer
  console-setup.service systemd-networkd-wait-online.service ctrl-alt-del.target)
# generators never run: systemd-ssh-generator (systemd 256 and later) opens SSH on vsock and on a local socket for
# virtual machines and containers; the device has its own sshd (SSH=on). Where vsock has no address of its
# own it writes "Failed to query local AF_VSOCK CID" at every reload, errors for the self test. Masked the way
# systemd.generator(7) says: a link to /dev/null of the same name in /etc.
OTR_GENERATORS_MASKED="systemd-ssh-generator"
OTR_GENERATOR_DIR=/etc/systemd/system-generators

# units_set: enables, disables and masks as above; Debian's security updates never masked (their timers follow
# SECURITY_UPDATES, otr/apply.py). Fails when a unit of OpenThinRDP is missing (the build stops; an update logs it).
units_set() {
  systemctl enable "${OTR_UNITS_ON[@]}" || return 1
  systemctl disable getty@tty1.service 2>/dev/null || true
  # Debian's shutdown helper of the upgrades: brought by apt-daily-upgrade.service, not by the boot. Never stopped here:
  # an upgrade may be running. Without the package there is nothing to disable
  systemctl disable unattended-upgrades.service 2>/dev/null || true
  systemctl mask "${OTR_UNITS_MASKED[@]}" || return 1
  local d=$OTR_GENERATOR_DIR g
  mkdir -p "$d" || return 1
  for g in $OTR_GENERATORS_MASKED; do ln -sfn /dev/null "$d/$g" || return 1; done
  systemctl unmask apt-daily.timer apt-daily-upgrade.timer
}
