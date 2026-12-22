# may COMMAND [ARGS]: true when sudo lets the kiosk account run it as root, asked of sudo itself (sudo -l) with the
# sudoers file of the image. A file of another owner sudo ignores: it gets the owner and mode it has on a device.
may(){ chown root:root /etc/sudoers.d/openthinrdp; chmod 440 /etc/sudoers.d/openthinrdp; sudo -n -l -U kiosk "$@" >/dev/null 2>&1; }
