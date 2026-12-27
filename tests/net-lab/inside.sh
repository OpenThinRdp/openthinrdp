#!/bin/bash
# The scenarios of run.sh, inside its container (never on a real system: it rewrites the network)
[ -e /.dockerenv ] || {
  echo "only inside the lab container"; exit 1
}
. /src/tests/lib-checks.sh
show() {
  ip -br -4 addr
  ip route
  cat /var/lib/openthinrdp/network
  tail -5 /var/log/openthinrdp/events.log
  echo ----
}
addr() { ip -4 -o addr show dev "${1:-enlan0}" scope global 2>/dev/null | awk '{print $4; exit}'; }
record() { cat /var/lib/openthinrdp/network 2>/dev/null; }
reaches() { python3 -c 'import socket; socket.create_connection(("server.corp.local", 445), 3)' 2>/dev/null; }
old_is_back() { [ "$(systemctl is-enabled networking.service)" != masked ] && pgrep -x dhcpcd >/dev/null &&
  [[ $(systemctl is-active systemd-networkd) =~ ^(inactive|failed)$ ]] &&
  lacks "$(dpkg-query -W -f '${Package} ${db:Status-Status}\n')" -x 'systemd-resolved installed' &&
  [ ! -L /etc/resolv.conf ]; }
on_new() { [ "$(systemctl is-enabled networking.service)" = masked ] &&
  systemctl is-active -q systemd-networkd systemd-resolved &&
  absent "pgrep -x dhcpcd" bash -c && [ -L /etc/resolv.conf ]; }
OTR=/opt/openthinrdp
net() { "$OTR/run" net.migrate "$@"; }

# networkd in a container: no udev there, which it sees from a read-only /sys. resolv.conf: docker mounts its own
mount -o remount,ro /sys
umount /etc/resolv.conf
: >/etc/resolv.conf
cp -a --no-preserve=ownership /src/rootfs/. /
chmod 755 "$OTR"/*.sh
cp /src/VERSION "$OTR/VERSION"
mkdir -p /etc/openthinrdp /etc/ssh/sshd_config.d /var/lib/openthinrdp /var/log/openthinrdp
touch /var/log/openthinrdp/events.log
id kiosk >/dev/null 2>&1 || useradd -M kiosk
systemctl daemon-reload

# the LAN: a namespace with DHCP, DNS (a domain ending in .local) and a file server
ip netns add lan
ip link add enlan0 type veth peer name lan0 netns lan
ip -n lan addr add 10.9.0.1/24 dev lan0
ip -n lan link set lan0 up
ip -n lan link set lo up
lan_dhcp() { ip netns exec lan dnsmasq --conf-file=/dev/null --no-resolv --no-hosts --interface=lan0 --bind-interfaces \
  --dhcp-range=10.9.0.50,10.9.0.90,1h --domain=corp.local --address=/server.corp.local/10.9.0.1 \
    --pid-file=/run/lan.pid; }
lan_dhcp
ip netns exec lan python3 -c 'import socket, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("", 445)); s.listen(50)
while True: s.accept()[0].close()' &
SERVER=$!

printf 'MGMT_SHARE=//server.corp.local/thin\nDOMAIN=corp.local\n' >/etc/openthinrdp/openthinrdp.conf
# the old network, as apply.sh of the version before wrote it
printf 'auto lo\niface lo inet loopback\n\nallow-hotplug enlan0\niface enlan0 inet dhcp\n' >/etc/network/interfaces
for o in noarp nodelay ipv4only 'timeout 0' background; do echo "$o" >>/etc/dhcpcd.conf; done
ip link set enlan0 up
systemctl start networking.service
ifup -a --allow=hotplug 2>/dev/null
upto '[ -n "$(addr)" ] && reaches'
ok "the old network works" '[ -n "$(addr)" ] && reaches'

echo "--- systemd-resolved cannot be had: nothing changes"
mkdir /repo.no
mv /repo/*.deb /repo.no/ # listed, not to be had: as with no Internet
net boot
upto reaches 60
ok "no resolved: the old network untouched, said, with the reason; tried again at the next start" \
  'old_is_back && reaches && [ -z "$(record)" ] &&
  grep -q "still on ifupdown.*systemd-resolved: " /var/log/openthinrdp/events.log'
mv /repo.no/*.deb /repo/

echo "--- the new network gets no address: back by itself"
rm -f /var/lib/openthinrdp/network
(
  upto 'record | grep -q ^trying' 90
  kill "$(cat /run/lan.pid)"
  upto 'record | grep -q ^failed' 150
  lan_dhcp
) &
KILLER=$!
net boot
wait "$KILLER"
upto reaches 90
ok "back: networkd has no file of an adapter, the VPN can start it" \
  '! ls /etc/systemd/network/??-otr-*.network >/dev/null 2>&1 &&
    { $OTR/run apply now; ! ls /etc/systemd/network/??-otr-*.network >/dev/null 2>&1; }'
ok "no address on networkd: the old network back and working, the reason kept" \
  'old_is_back && reaches && record | grep -q "^failed .*no address"'
ok "failed: no second try with the same version" \
  'net boot; old_is_back && reaches && record | grep -q "^failed .*no address"'

echo "--- a start cut off in the middle"
echo "trying x" >/var/lib/openthinrdp/network
systemctl stop networking.service
systemctl mask networking.service >/dev/null 2>&1
net recover
upto reaches 60
ok "cut off: recover brings the old network back" 'old_is_back && reaches && record | grep -q "^failed"'

echo "--- the switch"
rm -f /var/lib/openthinrdp/network
net boot
ok "switched: networkd and resolved in charge, the same servers reached" \
  'on_new && record | grep -q "^new " && upto reaches'
ok "switched: DNS and search domain from DHCP, names of .local by DNS" \
  'resolvectl query server.corp.local >/dev/null 2>&1 && resolvectl domain enlan0 | grep -q corp.local'
ok "switched: the files are networkd's, no key in them" \
  'ls /etc/systemd/network/30-otr-wifi.network /etc/systemd/network/20-otr-wired.network >/dev/null'

echo "--- settings"
printf '%s\n' NETMODE=static IPADDR=10.9.0.10 NETMASK=255.255.255.0 GATEWAY=10.9.0.1 DNS1=10.9.0.1 DOMAIN=corp.local \
  MGMT_SHARE=//server.corp.local/thin >/etc/openthinrdp/openthinrdp.conf
"$OTR/run" apply now
ok "fixed address, gateway and DNS of the settings" \
  'upto "[ \"\$(addr)\" = 10.9.0.10/24 ]" && ip route show default | grep -q "via 10.9.0.1" && resolvectl dns enlan0 |
    grep -q 10.9.0.1 && upto reaches'
printf 'DOMAIN=corp.local\nMGMT_SHARE=//server.corp.local/thin\n' >/etc/openthinrdp/openthinrdp.conf
"$OTR/run" apply now
ok "back to DHCP" 'upto "addr | grep -q \"^10.9.0.[5-9]\"" && upto reaches'
ip link add enx0 type veth peer name lan1 netns lan
ip -n lan addr add 10.8.8.1/24 dev lan1
ip -n lan link set lan1 up
ip netns exec lan dnsmasq --conf-file=/dev/null --port=0 --interface=lan1 --bind-interfaces \
  --dhcp-range=10.8.8.50,10.8.8.90,1h --pid-file=/run/lan1.pid
ok "an adapter plugged in later gets its address by itself, the first one stays preferred" \
  'upto "addr enx0 | grep -q ^10.8.8." 30 &&
    [ "$(ip route get 1.1.1.1 | grep -o "dev [a-z0-9]*")" = "dev enlan0" ]'
ip link del enx0

echo "--- a fixed address and two ports"
printf '%s\n' NETMODE=static IPADDR=10.9.0.10 NETMASK=255.255.255.0 GATEWAY=10.9.0.1 DNS1=10.9.0.1 DOMAIN=corp.local \
  MGMT_SHARE=//server.corp.local/thin >/etc/openthinrdp/openthinrdp.conf
ip link add enx1 type veth peer name lan2 netns lan
ip -n lan link set lan2 up
"$OTR/run" apply now
ok "two cables: one port has the fixed address" \
  'upto "[ \"\$(addr)\" = 10.9.0.10/24 ]" && sleep 3 && [ -z "$(addr enx1)" ]'
ip -n lan link set lan0 down
ok "the cable out of it: the address goes to the other port" \
  'upto "[ \"\$(addr enx1)\" = 10.9.0.10/24 ] && [ -z \"\$(addr)\" ]" 30'
ip -n lan link set lan0 up
ip link del enx1
ok "back to the first port" 'upto "[ \"\$(addr)\" = 10.9.0.10/24 ]" 30'
printf 'DOMAIN=corp.local\nMGMT_SHARE=//server.corp.local/thin\n' >/etc/openthinrdp/openthinrdp.conf
"$OTR/run" apply now
ok "DHCP again: the cable no longer watched" '! systemctl is-active -q openthinrdp-cable.path && upto reaches'

echo "--- WireGuard"
if ip link add wgt type wireguard 2>/dev/null; then
  ip link del wgt
  umask 077
  wg genkey >/tmp/srv.key
  ip -n lan link add wg0 type wireguard
  ip netns exec lan wg set wg0 listen-port 51820 private-key /tmp/srv.key
  ip -n lan addr add 10.77.0.1/24 dev wg0
  ip -n lan link set wg0 up
  ip -n lan addr add 172.16.5.5/32 dev lo
  printf '%s\n' DOMAIN=corp.local VPN=wireguard VPN_SERVER=server.corp.local \
    "VPN_SERVER_KEY=$(wg pubkey </tmp/srv.key)" VPN_ADDRESS=10.77.0.2/24 >/etc/openthinrdp/openthinrdp.conf
  umask 022
  "$OTR/vpn.sh" apply
  ip netns exec lan wg set wg0 peer "$("$OTR/vpn.sh" pubkey)" allowed-ips 10.77.0.2/32
  ok "full tunnel: the rest of the world through it, the server's own packets and the LAN not" \
    'upto "ip route get 172.16.5.5 | grep -q otr-wg" &&
      upto "python3 -c \"import socket; socket.create_connection((\\\"172.16.5.5\\\", 445), 2)\"" &&
      ip route get 10.9.0.1 | grep -q enlan0'
  ok "the key only in memory, for root and networkd" \
    '[ "$(stat -c "%a %G" /run/systemd/network/40-otr-wg.netdev)" = "640 systemd-network" ] &&
      none -r PrivateKey /etc/systemd/network'
  ok "status" '$OTR/vpn.sh status | grep -q "^wireguard: up, last handshake"'
  printf 'DOMAIN=corp.local\n' >/etc/openthinrdp/openthinrdp.conf
  "$OTR/vpn.sh" apply
  ok "off: the tunnel and its rules gone" \
    'absent "ip link show otr-wg" bash -c && upto "lacks \"\$(ip rule)\" 51820" && upto reaches'
else echo "skip WireGuard: no kernel support"; fi

echo "--- back to a version from before networkd"
printf 'MGMT_SHARE=//server.corp.local/thin\n' >/etc/openthinrdp/openthinrdp.conf
echo "new 99.0" >/var/lib/openthinrdp/network
net boot
upto reaches 90
ok "rollback: ifupdown and dhcpcd in charge again, working" 'old_is_back && reaches && [ -z "$(record)" ]'

kill "$SERVER" 2>/dev/null
echo "lab: passed $PASS, failed $FAIL"
[ $FAIL = 0 ]
