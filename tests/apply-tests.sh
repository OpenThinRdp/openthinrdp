# Tests of apply.sh (the real one: run-tests.sh replaces it with a no-op for the other tests) and of the locks with a
# time limit of the scripts that run one at a time. Sourced by run-tests.sh, last: apply.sh writes the system files of the
# container (network, SSH, udev rules) and this file puts back what it can.
# The commands that act on the system are fakes in a directory at the front of PATH: each logs its arguments, the
# systemctl keeps a state (what is enabled and running), so a second run finds the system as the first left it.
AO=/src/rootfs/opt/openthinrdp
AS=$(mktemp -d); AB=$AS/bin; AST=$AS/state; AL=$AS/calls; mkdir -p "$AB" "$AST"; : > "$AL"
for c in ifup ifdown dhcpcd udevadm chattr setupcon passwd update-ca-certificates; do
  printf '#!/bin/sh\necho "%s $*" >> %s\n' "$c" "$AL" > "$AB/$c"
done
# a login that is not an empty password: nothing for apply.sh to lock
printf '#!/bin/sh\necho "passwd $*" >> %s\necho "kiosk L 2024-01-01 0 99999 7 -1"\n' "$AL" > "$AB/passwd"
printf '#!/bin/sh\necho "ssh-keygen $*" >> %s\nmkdir -p /etc/ssh; touch /etc/ssh/ssh_host_ed25519_key\n' "$AL" > "$AB/ssh-keygen"
cat > "$AB/systemctl" <<EOF
#!/bin/sh
echo "systemctl \$*" >> $AL
verb=\$1; shift
for last; do :; done
case \$verb in
  is-enabled) [ -e "$AST/en.\$last" ] && echo enabled || { echo disabled; exit 1; } ;;
  is-active) [ -e "$AST/ac.\$last" ] ;;
  enable) touch "$AST/en.\$last" ;;
  disable) rm -f "$AST/en.\$last" ;;
  start) touch "$AST/ac.\$last" ;;
  stop) rm -f "$AST/ac.\$last" ;;
esac
exit \$?
EOF
chmod +x "$AB"/*
# the background parts apply.sh starts (vpn.sh, dot1x.sh) have to finish before the calls are counted
apply_wait(){ for _ in $(seq 100); do pgrep -f "$OTR/(vpn|dot1x).sh" >/dev/null || return 0; sleep 0.2; done; }
apply_run(){ PATH=$AB:$PATH bash "$AO/apply.sh" "$@" >/dev/null 2>&1; apply_wait; }
# the calls that only ask (what is enabled, running, the state of the account)
AQ="^(systemctl (is-enabled|is-active|show|list-units) |passwd -S )"
# what apply.sh writes, as it was
A_HAD_NET=0; [ -d /etc/network ] && A_HAD_NET=1; mkdir -p /etc/network/interfaces.d
A_HAD_SSH=0; [ -d /etc/ssh ] && A_HAD_SSH=1; mkdir -p /etc/ssh/sshd_config.d
for f in /etc/network/interfaces /etc/default/keyboard; do cp -a "$f" "$AS/keep.${f//\//_}" 2>/dev/null; done
cp -a "$OTR_CONF" "$AS/conf.keep" 2>/dev/null; cp -a "$OTR_ETC/authorized_keys" "$AS/keys.keep" 2>/dev/null
printf 'SSH=on\nREPORT_INTERVAL=5\nUSB_MODE=all\n' > "$OTR_CONF"
echo "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDummyKeyForTheTestOnlyxxxxxxxxxxxxxxxxxxxxx test" > "$OTR_ETC/authorized_keys"
: > "$AL"; apply_run boot; cp "$AL" "$AS/run1"
ok "apply.sh boot (first run): the system is brought to the settings: SSH enabled and started, the udev rules written and loaded, the report interval in a drop-in" 'grep -qx "systemctl enable ssh" "$AS/run1" &&
  grep -qx "systemctl start --no-block ssh" "$AS/run1" && grep -q "^udevadm control --reload" "$AS/run1" &&
  grep -qx "OnUnitActiveSec=5min" /etc/systemd/system/openthinrdp-report.timer.d/interval.conf && [ -s /etc/udev/rules.d/71-openthinrdp-usb-whole.rules ]'
sleep 1.1; touch "$AS/marker"; sleep 1.1
: > "$AL"; apply_run boot; cp "$AL" "$AS/run2"
ok "apply.sh boot (second run, same settings): no enable, disable, start, stop, restart or daemon-reload, nothing else run" '! grep -vE "$AQ" "$AS/run2" | grep -q .'
ok "apply.sh boot (second run, same settings): not one file of /etc rewritten" '[ -z "$(find /etc -xdev -type f -newer "$AS/marker" 2>/dev/null)" ]'
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\n' > "$OTR_CONF"
: > "$AL"; apply_run boot; cp "$AL" "$AS/run3"
ok "apply.sh boot: one setting changed (REPORT_INTERVAL) gives exactly one daemon-reload, the new interval, and nothing else is run" '[ "$(grep -c "^systemctl daemon-reload" "$AS/run3")" = 1 ] &&
  grep -qx "OnUnitActiveSec=10min" /etc/systemd/system/openthinrdp-report.timer.d/interval.conf && ! grep -vE "$AQ|^systemctl daemon-reload" "$AS/run3" | grep -q .'
# USB_REDIRECT goes into a udev rule that root runs: only vendor:product ids get in, a value with a quote or another key is left out
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nUSB_REDIRECT=abcd:0001 1234:00"x 5678:0002",RUN+="/tmp/x"\n' > "$OTR_CONF"
: > "$OTR_EVENTS"; apply_run boot
ok "apply.sh: only vendor:product ids of USB_REDIRECT reach the udev rule, anything else is left out and said" 'grep -q "idVendor}==\"abcd\", ATTRS{idProduct}==\"0001\"" /etc/udev/rules.d/71-openthinrdp-usb-whole.rules &&
  ! grep -q "RUN\|1234\|5678" /etc/udev/rules.d/71-openthinrdp-usb-whole.rules && grep -q "USB: .* is not a vendor:product id" "$OTR_EVENTS"'
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\n' > "$OTR_CONF"; apply_run boot
# /etc/network/interfaces is written whole or not at all: when the copy next to it cannot be made, the file stays as it
# was, the events say so, and no half copy is left; with it working, the new file is in place
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nNETMODE=static\nIPADDR=192.0.2.5\nNETMASK=255.255.255.0\nGATEWAY=192.0.2.1\n' > "$OTR_CONF"
cp /etc/network/interfaces "$AS/if.before"; : > "$OTR_EVENTS"
printf '#!/bin/sh\nexit 1\n' > "$AB/install"; chmod +x "$AB/install"
apply_run boot; cmp -s /etc/network/interfaces "$AS/if.before"; if_same=$?; if_new=$(ls /etc/network/interfaces.new 2>/dev/null); grep -q "interfaces could not be written" "$OTR_EVENTS"; if_said=$?
rm -f "$AB/install"; apply_run boot
ok "apply.sh: /etc/network/interfaces written whole or not at all (a failed copy changes nothing and is said, a good one puts the new file in place)" '[ $if_same = 0 ] && [ -z "$if_new" ] &&
  [ $if_said = 0 ] && grep -qx "    address 192.0.2.5" /etc/network/interfaces && [ ! -e /etc/network/interfaces.new ]'
# Wi-Fi on with its key not readable (no wpa_supplicant file): the Wi-Fi block of the interfaces file stays, a save must
# not cut the connection still running; with the Wi-Fi off it goes. wlan0 comes from an ls that adds it to /sys/class/net
printf '#!/bin/sh\nif [ "$1" = /sys/class/net ]; then /bin/ls /sys/class/net; echo wlan0; else exec /bin/ls "$@"; fi\n' > "$AB/ls"; chmod +x "$AB/ls"
rm -f /etc/wpa_supplicant/openthinrdp-wifi.conf
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nWIFI=on\n' > "$OTR_CONF"
printf '\nallow-hotplug wlan0\niface wlan0 inet dhcp\n    wpa-conf /etc/wpa_supplicant/openthinrdp-wifi.conf\n' >> /etc/network/interfaces
apply_run boot; grep -qx "allow-hotplug wlan0" /etc/network/interfaces; wl_kept=$?
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\n' > "$OTR_CONF"; apply_run boot; if grep -q "wlan0" /etc/network/interfaces; then wl_off=0; else wl_off=1; fi
rm -f "$AB/ls"
ok "apply.sh: Wi-Fi on with its key not readable keeps the Wi-Fi block (a save does not cut the connection still running); Wi-Fi off removes it" '[ $wl_kept = 0 ] && [ $wl_off = 1 ]'
# the anonymous data switched off: the stable id is deleted by apply.sh at once; on (or errors only, or a beta feature
# keeping them on) it stays
AID=11111111-2222-4333-8444-555555555555
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nANON_STATS=errors\n' > "$OTR_CONF"; echo $AID > $OTR_LIB/anon-id
apply_run boot; [ "$(cat $OTR_LIB/anon-id 2>/dev/null)" = $AID ]; an_kept=$?
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nANON_STATS=off\nSIGNIN=pin\n' > "$OTR_CONF"
apply_run boot; [ "$(cat $OTR_LIB/anon-id 2>/dev/null)" = $AID ]; an_beta=$?
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nANON_STATS=off\n' > "$OTR_CONF"; mkdir -p /run/openthinrdp/stats; echo $AID > /run/openthinrdp/stats/anon-id
apply_run boot; [ ! -e $OTR_LIB/anon-id ] && [ ! -e /run/openthinrdp/stats/anon-id ]; an_gone=$?
ok "apply.sh: the anonymous id goes the moment the data are switched off, and stays while they are on" '[ $an_kept = 0 ] && [ $an_beta = 0 ] && [ $an_gone = 0 ]'
# the settings back to the ones before, the files of the system as they were
rm -rf /etc/systemd/system/openthinrdp-report.timer.d /etc/udev/rules.d/71-openthinrdp-usb-whole.rules /etc/systemd/timesyncd.conf.d/openthinrdp.conf /etc/ssh/sshd_config.d/openthinrdp.conf /etc/ssh/ssh_host_ed25519_key
for f in /etc/network/interfaces /etc/default/keyboard; do rm -f "$f"; [ ! -f "$AS/keep.${f//\//_}" ] || cp -a "$AS/keep.${f//\//_}" "$f"; done
[ $A_HAD_NET = 1 ] || rm -rf /etc/network; [ $A_HAD_SSH = 1 ] || rm -rf /etc/ssh
if [ -f "$AS/conf.keep" ]; then cp -a "$AS/conf.keep" "$OTR_CONF"; else : > "$OTR_CONF"; fi
if [ -f "$AS/keys.keep" ]; then cp -a "$AS/keys.keep" "$OTR_ETC/authorized_keys"; else rm -f "$OTR_ETC/authorized_keys"; fi

# --- the locks have a time limit: a run that cannot get its lock in time says so in the events and ends, it does not
# wait for ever behind one that is stuck. OTR_LOCK_WAIT (seconds) is 300 when not set.
mkdir -p /run/openthinrdp/vpn
lock_gives_up(){   # LOCKFILE FD COMMAND...: the lock held by another process; the command has to end by itself, failed
  local lf=$1 fd=$2 t0 rc; shift 2
  ( eval "exec $fd>\"\$lf\""; flock "$fd"; sleep 6 ) &
  local hp=$!; sleep 0.5
  : > "$OTR_EVENTS"; t0=$SECONDS
  OTR_LOCK_WAIT=1 PATH=$AB:$PATH "$@" >/dev/null 2>&1; rc=$?
  kill "$hp" 2>/dev/null; wait "$hp" 2>/dev/null
  [ $rc != 0 ] && [ $((SECONDS - t0)) -lt 5 ]
}
ok "apply.sh: a lock held by another run is waited for within the limit, then it gives up and says so" 'lock_gives_up /run/openthinrdp-apply.lock 7 bash "$AO/apply.sh" boot && grep -q "apply: .*gave up" $OTR_EVENTS'
ok "vpn.sh apply: the lock of the tunnel held, it gives up and says so" 'lock_gives_up /run/openthinrdp/vpn/lock 7 bash "$AO/vpn.sh" apply && grep -q "VPN: .*gave up" $OTR_EVENTS'
ok "browser-install.sh: an install already running, it gives up and says so" 'lock_gives_up /run/openthinrdp-browser.lock 7 bash "$AO/browser-install.sh" && grep -q "browser: .*gave up" $OTR_EVENTS'
ok "vpn.sh apply: a lock nobody holds is taken at once, the run goes on" '( OTR_LOCK_WAIT=1 PATH=$AB:$PATH bash "$AO/vpn.sh" apply; [ $? = 0 ] ) >/dev/null 2>&1'
# back to the DHCP servers, applied at once: dhcpcd is asked only when it runs (at the first start it does not yet, and
# "dhcpcd -n" would log an error in the journal)
dhcp_back(){ echo 'nohook resolv.conf' >> /etc/dhcpcd.conf; : > "$AL"; apply_run now; }
cp -a /etc/dhcpcd.conf "$AS/dhcpcd.keep" 2>/dev/null
dhcp_back
ok "apply.sh now, back to DHCP DNS with no dhcpcd running: not asked" '! grep -q "^dhcpcd -n" "$AL"'
ln -s "$(command -v sleep)" "$AS/dhcpcd"; "$AS/dhcpcd" 60 & AP=$!
dhcp_back
ok "apply.sh now, back to DHCP DNS with dhcpcd running: asked to read its configuration again" 'grep -qx "dhcpcd -n" "$AL"'
kill $AP; wait $AP 2>/dev/null
if [ -e "$AS/dhcpcd.keep" ]; then cp -a "$AS/dhcpcd.keep" /etc/dhcpcd.conf; else rm -f /etc/dhcpcd.conf; fi
# a changed adapter is restarted: taken down only when something of it is there (at the first start nothing is, and
# ifdown would make dhcpcd log an error)
AIF=$(ls /sys/class/net | awk '/^(en|eth)/' | head -1)
printf '#!/bin/sh\n[ -e %s/up ]\n' "$AS" > "$AB/ifquery"; chmod +x "$AB/ifquery"
restarted(){ for _ in $(seq 100); do grep -qx "ifup $AIF" "$AL" && return 0; sleep 0.2; done; return 1; }
static_ip(){ printf 'NETMODE=static\nIPADDR=10.9.9.%s\nNETMASK=255.255.255.0\nGATEWAY=10.9.9.1\n' "$1" > "$OTR_CONF"; : > "$AL"; apply_run now; }
static_ip 2; restarted; ar=$?
ok "apply.sh now, a changed adapter that is not up and has no dhcpcd: brought up, not taken down" '[ $ar = 0 ] && ! grep -q "^ifdown " "$AL"'
touch "$AS/up"; static_ip 3; restarted; ar=$?
ok "apply.sh now, a changed adapter that is up: taken down and brought up again" '[ $ar = 0 ] && grep -qx "ifdown --force $AIF" "$AL"'
: > "$OTR_EVENTS"; rm -rf "$AS"
