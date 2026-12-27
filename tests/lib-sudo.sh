# may COMMAND [ARGS]: true when sudo lets the kiosk account run it as root, asked of sudo itself (sudo -l) with the
# sudoers file of the image (/etc/sudoers.d/openthinrdp, root's as on a device).
may() { sudo -n -l -U kiosk "$@" >/dev/null 2>&1; }
