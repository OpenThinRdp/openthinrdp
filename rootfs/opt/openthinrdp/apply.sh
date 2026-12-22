#!/bin/bash
# Apply the settings to the system: network (DHCP/static/Wi-Fi, 802.1X), DNS, time servers, security updates,
# USB ownership (pcscd), SSH and keyboard. Runs as root.
#   boot = at startup (ifupdown already brought up the known adapters: only new ones are started here)
#   now  = after a change (the adapters whose configuration changed are restarted)
#   hotplug = a network adapter appeared (udev). During boot it first waits for boot.sh, which configures the
#             adapters found at startup (two runs restarting the same adapter left it without an address on the
#             first boot of a new device), then works like "now": an adapter that appeared while boot.sh was
#             running (a USB adapter shows up a few seconds late) or later (plugged in) gets its configuration.
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/netif.sh"
. "$OTR/lib/secrets.sh"
if [ "$1" = hotplug ]; then
  for _ in $(seq 180); do
    [ "$(systemctl show -p ActiveState --value openthinrdp-boot.service)" != activating ] &&
      [ "$(systemctl show -p InactiveExitTimestampMonotonic --value openthinrdp-boot.service)" != 0 ] && break
    sleep 1
  done
  set -- now
fi
# one apply at a time (boot, settings dialog, central configuration and udev all start it)
exec 9>/run/openthinrdp-apply.lock
flock -w "${OTR_LOCK_WAIT:-300}" 9 || { ev "apply: the lock of another apply was not released in time, gave up"; exit 1; }
otr_pin_migrate   # a PIN hash that came in a settings file (the site stick, a package) goes to its file of root

ALLIF=$(wired_nics); IF=$(main_nic); MODE=$(cfg NETMODE)
DOM=$(cfg DOMAIN | tr 'A-Z' 'a-z'); [[ $DOM == *.* ]] || DOM=""
# Wi-Fi only when enabled, with an adapter and a saved key (written by save-config.sh)
WCF=/etc/wpa_supplicant/openthinrdp-wifi.conf; WL=""   # a link to the copy in memory when kept in the TPM (lib/secrets.sh)
if [ "$(cfg WIFI)" = on ] && [ -s "$WCF" ] && command -v wpa_supplicant >/dev/null; then WL=$(wifi_nics | head -1)
# key not readable (the copy kept in the TPM): the Wi-Fi block stays as it is, so a save does not cut the connection
# still running; the settings dialog says to connect again from the Wi-Fi page
elif [ "$(cfg WIFI)" = on ] && [ -n "$(wifi_nics | head -1)" ] && grep -qx "allow-hotplug $(wifi_nics | head -1)" /etc/network/interfaces 2>/dev/null; then
  WL=$(wifi_nics | head -1)
fi
[ "$IF" = "$(wifi_nics | head -1)" ] && [ "$MODE" = static ] && IF=$(wired_nics | head -1)   # static only on a cable
# 802.1X on the cable (dot1x.sh): before its address every wired adapter waits for its supplicant to authenticate
D1X=""; [ "$(cfg DOT1X)" != off ] && command -v wpa_supplicant >/dev/null && D1X=1

WHEN=$1   # boot | now | hotplug (as now): what the sections below do besides writing their file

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
# block of one adapter in the file, to restart ONLY the adapters whose configuration changes
block(){ awk -v i="$2" '$0=="allow-hotplug "i{f=1;next} f&&/^$/{exit} f' "$1" 2>/dev/null; }

# --- interfaces. allow-hotplug = the boot does not wait for the network (the login form does not need it).
# DHCP: every wired adapter (whichever has the cable gets the address). Static: only the main one.
ap_interfaces(){
  OLD=/etc/network/interfaces
  NEW=$(mktemp)
  {
    echo "# written by /opt/openthinrdp/apply.sh from the settings: do not edit"
    echo "source /etc/network/interfaces.d/*"; echo
    echo "auto lo"; echo "iface lo inet loopback"
    for i in $ALLIF; do
      if [ "$MODE" = static ]; then
        [ "$i" = "$IF" ] || continue
        printf '\nallow-hotplug %s\niface %s inet static\n    address %s\n    netmask %s\n    gateway %s\n' "$i" "$i" "$(cfg IPADDR)" "$(cfg NETMASK)" "$(cfg GATEWAY)"
      else
        printf '\nallow-hotplug %s\niface %s inet dhcp\n' "$i" "$i"
      fi
      [ -n "$D1X" ] && printf '    pre-up %s/dot1x.sh wait %s\n    post-down %s/dot1x.sh stop %s\n' "$OTR" "$i" "$OTR" "$i"
    done
    # Wi-Fi: always DHCP; the cable stays preferred (dhcpcd gives wireless a higher metric).
    # Power saving off: with power_save on the remote session stutters.
    [ -n "$WL" ] && printf '\nallow-hotplug %s\niface %s inet dhcp\n    wpa-conf %s\n    post-up /usr/sbin/iw dev %s set power_save off || true\n' "$WL" "$WL" "$WCF" "$WL"
  } > "$NEW"
  CHANGED=""; ADDED=""
  for i in $ALLIF $WL $(awk '/^allow-hotplug /{print $2}' $OLD 2>/dev/null); do
    case " $CHANGED " in *" $i "*) continue ;; esac
    a=$(block $OLD "$i"); b=$(block "$NEW" "$i")
    [ "$a" = "$b" ] && continue
    # adapter new in the file but already working with DHCP (e.g. a USB adapter brought up by udev): leave it
    if [ -z "$a" ] && [ "$MODE" != static ] && ip -4 -o addr show dev "$i" 2>/dev/null | grep -q inet; then continue; fi
    CHANGED="$CHANGED $i"; [ -z "$a" ] && [ -n "$b" ] && ADDED="$ADDED $i"
  done
  if ! cmp -s "$NEW" $OLD; then
    # a file of its own next to it, then mv: a copy straight over the file leaves it truncated if the power goes off
    # mid-copy (the device switches itself off after a session, and a half-written interfaces file means no network at the
    # next start). mv within one directory is a rename, and the copy is on disk before it.
    if install -m 644 "$NEW" "$OLD.new" 2>/dev/null && { sync "$OLD.new" 2>/dev/null; mv -f "$OLD.new" "$OLD" 2>/dev/null; }; then
      sync -f "$OLD" 2>/dev/null
    else rm -f "$OLD.new"; ev "network: /etc/network/interfaces could not be written (read-only filesystem?): the settings are not in use"; fi
  fi
  rm -f "$NEW"
}

# --- DNS: the configured servers, or the ones from DHCP when DNS1 is empty. Written only when it changes, as a file of
# its own put in place with one rename: never a moment without resolv.conf, where a name looked up failed (in place
# only where it cannot be renamed over: a mount point, as in a container). Immutable while it is ours: dhcpcd leaves it
ap_dns(){
  D1=$(cfg DNS1); D2=$(cfg DNS2); RC=/etc/resolv.conf
  if [ -n "$D1" ]; then
    grep -qx 'nohook resolv.conf' /etc/dhcpcd.conf 2>/dev/null || echo 'nohook resolv.conf' >> /etc/dhcpcd.conf
    RN=$(mktemp "$RC.XXXXXX"); wrote=1
    { echo "# written by /opt/openthinrdp/apply.sh"; [ -n "$DOM" ] && echo "search $DOM"
      for d in "$D1" "$D2"; do [ -n "$d" ] && echo "nameserver $d"; done; } > "$RN"; chmod 644 "$RN"
    if [ -L "$RC" ] || ! cmp -s "$RN" "$RC"; then
      chattr -i "$RC" 2>/dev/null
      # not renamed over (a mount point): written in place, the old file kept to put back when that fails too
      cp "$RC" "$RN.old" 2>/dev/null
      if ! otr_replace_file "$RN" "$RC"; then
        cat "$RN.old" > "$RC" 2>/dev/null; wrote=0
        ev "DNS: $RC could not be written (read-only or full filesystem): the servers of the settings are not in use"
      fi
    fi
    rm -f "$RN" "$RN.old"; [ "$wrote" = 1 ] && chattr +i "$RC" 2>/dev/null
  elif grep -qx 'nohook resolv.conf' /etc/dhcpcd.conf 2>/dev/null; then
    # back to the DHCP servers: dhcpcd writes resolv.conf again from the next lease
    sed -i '/^nohook resolv.conf$/d' /etc/dhcpcd.conf
    chattr -i "$RC" 2>/dev/null
    # (only a running dhcpcd can be asked: at the first start none is yet, and it logs an error)
    [ "$WHEN" = now ] && pgrep -x dhcpcd >/dev/null && dhcpcd -n >/dev/null 2>&1
  fi
}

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

# --- network: restart ONLY the adapters whose configuration changed (a new adapter does not drop the one
# in use). 9>&- = the lock does NOT pass to background commands (a stuck ifdown held it forever); an ifup
# still waiting on an adapter without cable has to go, otherwise ifdown waits for it.
ap_network_restart(){
  if [ "$WHEN" = now ]; then
    for i in $CHANGED; do
      # ifup always, not only when the file has the adapter: an adapter that lost its block above would otherwise be
      # flushed and never brought up again (no Wi-Fi, no address, until the next reboot). ifup on an interface that the
      # file does not know says nothing and exits.
      # (ifdown only for an adapter that is up or has a dhcpcd, dhcpcd -x only while its dhcpcd runs: at the first start
      # neither is so yet, and "dhcpcd -k" of ifdown or -x would log an error in the journal)
      # the name goes in as an argument ($1 of the command), never into its text
      setsid bash -c 'pkill -9 -f "^/usr/sbin/ifup .*[ =]$1\$"; r(){ pgrep -f "^(/usr/s?bin/)?dhcpcd:? (.* )?$1( |\$)" >/dev/null; }; ! { ifquery --state "$1" >/dev/null 2>&1 || r "$1"; } || timeout -s KILL 20 ifdown --force "$1"; ! r "$1" || dhcpcd -x "$1"; ip addr flush dev "$1"; ifup "$1"' _ "$i" 9>&- >/dev/null 2>&1 < /dev/null &
    done
  elif [ "$WHEN" = boot ]; then
    for i in $ADDED; do setsid ifup "$i" 9>&- >/dev/null 2>&1 < /dev/null & done
  fi
}

# --- VPN (VPN=wireguard|openvpn|off): in the background, the server's name may need the network just restarted;
# report.sh (vpn.sh check) tries again every 5 minutes
ap_background(){
  setsid "$OTR/vpn.sh" apply 9>&- >/dev/null 2>&1 < /dev/null &
  # 802.1X (DOT1X=peap|tls|off): the supplicants of the adapters not restarted above follow the new settings
  setsid "$OTR/dot1x.sh" apply $CHANGED 9>&- >/dev/null 2>&1 < /dev/null &
}

# the sections, in the order they have always run
ap_interfaces
ap_dns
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
ap_network_restart
ap_background
exit 0
