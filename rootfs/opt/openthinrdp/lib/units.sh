# The units of the system as OpenThinRDP wants them, one list for the device made from the image (image/lb/hook.chroot,
# also the Raspberry Pi image) and for the one brought up to date by an update (install.sh of the package, step 5): a
# service added or a unit masked in a new version reaches every device. Before 0.4.5 the two lists were apart, and a
# mask set by a newer image never reached the devices installed from an older one. Sourced; no other library needed.

# the services and timers of OpenThinRDP, and the clock; the screen of the kiosk is a service (0.4.3), not the
# automatic login on tty1
OTR_UNITS_ON="openthinrdp-firewall.service openthinrdp-site-stick.service openthinrdp-secrets.service openthinrdp-boot.service openthinrdp-wol.service
  openthinrdp-report.timer openthinrdp-report.path openthinrdp-schedule.timer openthinrdp-keep-log.service
  openthinrdp-firmware.timer openthinrdp-session.service systemd-timesyncd.service"
# never: a kiosk does not sleep (its sessions would drop); e2scrub_all, a weekly check of LVM snapshots the device has
# none of; console-setup, the console font, while the screen is the kiosk's from the boot splash on. (The image has no
# NetworkManager, ModemManager, cups or avahi to switch off; bluez comes with need.sh only when the Bluetooth page is
# used, and then it must run.)
OTR_UNITS_MASKED="sleep.target suspend.target hibernate.target hybrid-sleep.target e2scrub_all.timer console-setup.service"

# units_set: enables, disables and masks as above; Debian's security updates never masked (their timers follow
# SECURITY_UPDATES, apply.sh). Fails when a unit of OpenThinRDP is missing (the build stops; an update logs it).
units_set(){
  systemctl enable $OTR_UNITS_ON || return 1
  systemctl disable getty@tty1.service 2>/dev/null || true
  systemctl mask $OTR_UNITS_MASKED || return 1
  systemctl unmask apt-daily.timer apt-daily-upgrade.timer
}
