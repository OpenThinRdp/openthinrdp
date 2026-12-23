#!/bin/bash
# Apply the settings to the system: time servers, security updates, USB ownership (pcscd), SSH, keyboard and, at the
# end, the network (otr/net). Runs as root.
#   boot = at startup
#   now  = after a change: the services whose settings changed are restarted
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/secrets.sh"
# one apply at a time (boot, settings dialog and central configuration all start it)
exec 9>/run/openthinrdp-apply.lock
flock -w "${OTR_LOCK_WAIT:-300}" 9 || { ev "apply: the lock of another apply was not released in time, gave up"; exit 1; }
"$OTR/run" settings.pin migrate 9>&-   # a PIN hash that came in a settings file (the site stick, a package) goes to its file of root

WHEN=$1   # boot | now: what the sections below do besides writing their file

# want on|off UNIT...: each unit enabled and running, or disabled and stopped, touching only what is not so yet.
# (enable and disable reload systemd even with nothing to change, and systemd starts nothing while it reloads: the
# screen of the kiosk would wait for it at every start)
want(){ local w=$1 u; shift
  for u; do
    if [ "$w" = on ]; then
      [ "$(systemctl is-enabled "$u" 2>/dev/null)" = enabled ] || systemctl enable "$u" >/dev/null 2>&1
      systemctl is-active -q "$u" || systemctl start --no-block "$u" >/dev/null 2>&1
    else
      [ "$(systemctl is-enabled "$u" 2>/dev/null)" = enabled ] && systemctl disable "$u" >/dev/null 2>&1
      systemctl is-active -q "$u" && systemctl stop --no-block "$u" >/dev/null 2>&1
    fi
  done; return 0; }
# --- time servers (empty = the Debian pool)
ap_ntp(){
  mkdir -p /etc/systemd/timesyncd.conf.d
  T=/etc/systemd/timesyncd.conf.d/openthinrdp.conf
  if [ -n "$(cfg NTP)" ]; then printf '[Time]\nNTP=%s\nFallbackNTP=\n' "$(cfg NTP)" > $T.new; else : > $T.new; fi
  if ! cmp -s $T.new $T; then mv -f $T.new $T; [ "$WHEN" = now ] && systemctl restart systemd-timesyncd 2>/dev/null; else rm -f $T.new; fi
}

# --- how often the status is sent (REPORT_INTERVAL, 5 minutes by default): a drop-in of the report timer
ap_report_interval(){
  I=$(cfg_num REPORT_INTERVAL 5); { [ "$I" -ge 2 ] && [ "$I" -le 30 ]; } || I=5
  DI=/etc/systemd/system/openthinrdp-report.timer.d; mkdir -p $DI
  printf '[Timer]\nOnUnitActiveSec=\nOnUnitActiveSec=%smin\n' "$I" > $DI/interval.conf.new
  if ! cmp -s $DI/interval.conf.new $DI/interval.conf; then
    mv -f $DI/interval.conf.new $DI/interval.conf; systemctl daemon-reload 2>/dev/null
    [ "$WHEN" = now ] && systemctl restart openthinrdp-report.timer 2>/dev/null
  else rm -f $DI/interval.conf.new; fi
}

# --- time zone (empty = the one of the image): the clock, the logs, the power schedule and, through FreeRDP, the time
# zone of the session. The power-on alarm of the firmware is in local time: set again for the new zone
ap_timezone(){
  Z=$(cfg TIMEZONE)
  if [ -n "$Z" ] && [ -f "/usr/share/zoneinfo/$Z" ] && [ "$(readlink /etc/localtime)" != "/usr/share/zoneinfo/$Z" ]; then
    ln -sf "/usr/share/zoneinfo/$Z" /etc/localtime; echo "$Z" > /etc/timezone
    ev "time zone: $Z"
    [ "$WHEN" = now ] && "$OTR/schedule.sh" alarm >/dev/null 2>&1
  fi
}

# --- anonymous data off: the anonymous id goes now, not at the next run of stats.sh (turning them on again starts from a new one)
ap_anon(){
  [ "$(anon_effective)" = off ] && anon_forget
}

# --- Debian security updates (FreeRDP excluded, see security-updates.sh): SECURITY_UPDATES=on|off
ap_updates(){
  if command -v unattended-upgrade >/dev/null; then
    if [ "$(cfg SECURITY_UPDATES)" = off ]; then AU=0; else AU=1; fi
    NEWAU=$(printf 'APT::Periodic::Update-Package-Lists "%s";\nAPT::Periodic::Unattended-Upgrade "%s";' $AU $AU)
    # written to a file of its own and renamed (as the interfaces): the device switches itself off after a session, a half-written file stays
    AUF=/etc/apt/apt.conf.d/20auto-upgrades
    if [ "$NEWAU" != "$(cat "$AUF" 2>/dev/null)" ] && ! { echo "$NEWAU" > "$AUF.new" && mv -f "$AUF.new" "$AUF"; }; then
      rm -f "$AUF.new"; ev "updates: $AUF could not be written"; fi
    # the timers always follow the key (not only when the file changes): the package already writes "1"
    if [ $AU = 1 ]; then want on apt-daily.timer apt-daily-upgrade.timer; else want off apt-daily.timer apt-daily-upgrade.timer; fi
  fi
}

# --- USB ownership. What goes whole to Windows (USB_MODE=all, USB_REDIRECT) pcscd must not open; SMART CARD
# READERS (interface class 0b) instead always belong to pcscd and go through /smartcard: inside a remote
# session Windows shows programs only the readers redirected that way, a reader passed as a whole USB device
# is invisible to them.
ap_usb(){
  R=/etc/udev/rules.d/71-openthinrdp-usb-whole.rules
  NEWR=$(mktemp)
  echo "# written by /opt/openthinrdp/apply.sh from USB_MODE/USB_REDIRECT: do not edit" > "$NEWR"
  [ "$(cfg USB_MODE)" != disks ] && echo 'SUBSYSTEM=="usb", ENV{PCSCLITE_IGNORE}="1"' >> "$NEWR"
  for u in $(cfg USB_REDIRECT); do
    # only VID:PID as save-config.sh keeps it: the rule is read by root, a quote in a value would add keys to it
    [[ $u =~ ^[0-9a-f]{4}:[0-9a-f]{4}$ ]] || { ev "USB: $u is not a vendor:product id, left out of the rules"; continue; }
    echo "SUBSYSTEM==\"usb\", ATTRS{idVendor}==\"${u%:*}\", ATTRS{idProduct}==\"${u#*:}\", ENV{PCSCLITE_IGNORE}=\"1\"" >> "$NEWR"
  done
  echo 'SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_interface", ATTR{bInterfaceClass}=="0b", ENV{PCSCLITE_IGNORE}=""' >> "$NEWR"
  # pcscd looks at the USB device (the parent), not at the interface: clear it there too when it has a 0b interface
  echo 'SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ENV{ID_USB_INTERFACES}=="*:0b*", ENV{PCSCLITE_IGNORE}=""' >> "$NEWR"
  if ! cmp -s "$NEWR" "$R"; then
    install -m644 "$NEWR" "$R.new" && mv -f "$R.new" "$R" || { rm -f "$R.new"; ev "USB: $R could not be written"; }
    udevadm control --reload 2>/dev/null
    udevadm trigger --subsystem-match=usb --action=change 2>/dev/null
    systemctl try-restart pcscd.service 2>/dev/null
    # storage already mounted from devices now passed whole: unmount it, Windows will use it. Only what usb-mount.sh
    # mounted (/media), and only disks on USB (an internal SATA disk is sd* too): a system disk is never touched (/,
    # /boot/efi; /boot/firmware of a Raspberry Pi booting from USB)
    . "$OTR/lib/usb.sh"
    awk '$1 ~ "^/dev/sd" && $2 ~ "^/media/" {print $1" "$2}' /proc/mounts | while read -r d mp; do
      ub=$(usb_of_block "${d#/dev/}") || continue
      usb_mount_here "$ub" || { systemd-mount --umount "$mp" 2>/dev/null; continue; }
      usb_redirected "$(usb_dev_id "$d")" && systemd-mount --umount "$mp" 2>/dev/null
    done
  fi
  rm -f "$NEWR"
}

# --- SSH: only key login, keys in /etc/openthinrdp/authorized_keys (management folder or image), no root
ap_ssh(){
  S=/etc/ssh/sshd_config.d/openthinrdp.conf
  if [ "$(cfg SSH)" = on ] && [ -s "$OTR_ETC/authorized_keys" ]; then
    # the image is built without host keys (every device must have its own): created on first use, and kept in the
    # TPM when there is one (lib/secrets.sh; sshd then reads them from memory)
    # (two separate checks: one ls on both fails as soon as either is missing, and new keys would replace the ones
    # moved into the TPM)
    if ! ls /etc/ssh/ssh_host_*_key >/dev/null 2>&1 && ! ls "$OTR_SEALED"/ssh_host_*_key.cred >/dev/null 2>&1; then
      ssh-keygen -A >/dev/null 2>&1
      if secret_enabled; then
        for k in ed25519 ecdsa rsa; do [ -s /etc/ssh/ssh_host_${k}_key ] && { t=$(mktemp); cp /etc/ssh/ssh_host_${k}_key "$t"; secret_store ssh_host_${k}_key "$t"; }; done
      fi
    fi
  fi
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\nAuthorizedKeysFile %s\nAllowUsers otradmin\n' "$OTR_ETC/authorized_keys" > $S.new
  # SSH_PQ_ONLY=on: no classic key exchange at all. Off, OpenSSH 10 still takes ML-KEM with every client that has it
  [ "$(cfg SSH_PQ_ONLY)" = on ] && echo 'KexAlgorithms mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com' >> $S.new
  SC=0; cmp -s $S.new $S || { mv -f $S.new $S; SC=1; }; rm -f $S.new
  secret_sshd_hostkeys && SC=1
  if [ "$(cfg SSH)" = on ] && [ -s "$OTR_ETC/authorized_keys" ]; then
    want on ssh; [ $SC = 1 ] && systemctl try-reload-or-restart ssh >/dev/null 2>&1
  else want off ssh; fi
}

# --- the kiosk account: locked, never an empty password (anybody could log in on a console)
ap_kiosk_account(){
  [ "$(passwd -S "$OTR_KIOSK_USER" 2>/dev/null | awk '{print $2}')" = NP ] && passwd -l "$OTR_KIOSK_USER" >/dev/null 2>&1
}

# --- certificate authorities of the site (/etc/openthinrdp/ca/*.crt, image or update): in the system trust store
ap_ca(){
  ca_trust
}

# --- keyboard (console + X; X takes it at the next start of the session)
ap_keyboard(){
  K=$(otr_keyboard)
  if [ -n "$K" ] && ! grep -qx "XKBLAYOUT=\"$K\"" /etc/default/keyboard 2>/dev/null; then
    printf 'XKBMODEL="pc105"\nXKBLAYOUT="%s"\nXKBVARIANT=""\nXKBOPTIONS=""\n' "$K" > /etc/default/keyboard.new && mv -f /etc/default/keyboard.new /etc/default/keyboard ||
      { rm -f /etc/default/keyboard.new; ev "keyboard: /etc/default/keyboard could not be written"; }
    setupcon -k --force >/dev/null 2>&1 || true
  fi
}

# --- network (otr/net), then the VPN (VPN=wireguard|openvpn|off) in the background: the server's name may need a
# network that is still coming; report.sh (vpn.sh check) tries again every 5 minutes. 9>&-: the lock does not pass to it
ap_network(){
  "$OTR/run" net.apply 9>&-
  # a unit of its own: a child of this script ends with the service that ran it (report.sh)
  systemd-run --collect --no-block --quiet --unit="openthinrdp-vpn-apply-$$" "$OTR/vpn.sh" apply 9>&-
}

# the sections, in the order they have always run
ap_ntp
ap_report_interval
ap_timezone
ap_anon
ap_updates
ap_usb
ap_ssh
ap_kiosk_account
ap_ca
ap_keyboard
ap_network
exit 0
