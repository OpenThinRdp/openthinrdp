# The firewall of the device (firewall.nft, openthinrdp-firewall.service). Sourced by run-tests.sh (ok, $OTR).
# The rules are loaded for real into the network of the test container, its own: the container needs
# --cap-add NET_ADMIN (without it nft cannot read the kernel's tables, and the first test fails saying so).
FWR=$OTR/firewall.nft
nft -f "$FWR" 2>/tmp/fw.err
r=$?
ok "firewall: the rules load (the container needs --cap-add NET_ADMIN: $(head -c 200 /tmp/fw.err))" '[ $r = 0 ]'
nft -f "$FWR" 2>>/tmp/fw.err
r=$?
ok "firewall: loaded again (an update) the table is made again, not added twice" '[ $r = 0 ] &&
  [ "$(nft list tables | grep -c "inet openthinrdp")" = 1 ] &&
  [ "$(nft list chain inet openthinrdp input | grep -c "tcp dport 22 ct state new ")" = 2 ]'
# real packets from a neighbour, the other end of a veth pair (tests/firewall-probe.py):
# got SOURCE PROTOCOL PORT [HOW_MANY] says how many got in
ip link add otrfw0 type veth peer name otrfw1
ip link set otrfw0 up
ip link set otrfw1 up
ip addr add 10.77.0.1/24 dev otrfw0
ip addr add fd77::1/64 dev otrfw0 nodad
NB=$(cat /sys/class/net/otrfw1/address)
for a in 10.77.0.2 10.77.0.3 10.77.0.4 fd77::2 fd77::3; do
  ip neigh replace "$a" lladdr "$NB" dev otrfw0 nud permanent
done
got() { timeout 30 python3 -B /src/tests/firewall-probe.py "$@" 2>>/tmp/fw.err; }
# shut SOURCE PROTOCOL PORT...: none of these gets in
shut() {
  local a=$1 p=$2 n
  shift 2
  for n in "$@"; do [ "$(got $a $p $n)" = 0 ] || { echo "$p $n open for $a"; return 1; }; done
}
TCP="23 80 443 3389 5900 6080 8080 41641"
ok "firewall: from the network SSH gets in; no other TCP port, listening or not (IPv4 and IPv6)" \
  '[ "$(got 10.77.0.2 tcp 22)" = 1 ] && [ "$(got fd77::2 tcp 22)" = 1 ] && shut 10.77.0.2 tcp $TCP &&
  shut fd77::2 tcp $TCP'
ok "firewall: of UDP only the answers of DHCP get in" '[ "$(got 10.77.0.2 udp 68)" = 1 ] &&
  [ "$(got fd77::2 udp 68)" = 1 ] && shut 10.77.0.2 udp 53 67 123 161 5353 9999 41641 && shut fd77::2 udp 546'
# one limit for all would let one device of the LAN keep the manager out
# limited ONE ANOTHER: of 40 new connections of one address about 20 get in, and at once all 5 of another
limited() {
  local n m
  n=$(got $1 tcp 22 40) m=$(got $2 tcp 22 5)
  [ "$n" -ge 15 ] && [ "$n" -le 25 ] && [ "$m" = 5 ] || { echo "$n of 40 of $1, $m of 5 of $2"; return 1; }
}
ok "firewall: the limit of new SSH connections is for each address, IPv4 and IPv6" \
  'limited 10.77.0.3 10.77.0.4 && limited fd77::2 fd77::3'
ok "firewall: the port of Tailscale is closed until it is used, opened and closed again" '
  [ "$(got 10.77.0.2 udp 41641)" = 0 ] && nft add element inet openthinrdp tailscale_port "{ 41641 }" &&
  [ "$(got 10.77.0.2 udp 41641)" = 1 ] && nft flush set inet openthinrdp tailscale_port &&
  [ "$(got 10.77.0.2 udp 41641)" = 0 ]'
# forwarding needs a second network to be seen: the policy is read
ok "firewall: nothing forwarded" \
  'nft list chain inet openthinrdp forward | grep -q "hook forward priority filter; policy drop;"'
ip link del otrfw0
ok "firewall: the rules of others left alone (no flush of the whole ruleset)" \
  'none -E "^[[:space:]]*flush ruleset" $FWR && nft add table inet other && nft -f $FWR && nft list tables |
  grep -q "inet other" && nft delete table inet other'
ok "firewall: the service loads this file before the network, reloads it, and its stop removes the table" \
  'U=/etc/systemd/system/openthinrdp-firewall.service &&
  grep -qx "ExecStart=/usr/sbin/nft -f /opt/openthinrdp/firewall.nft" $U &&
    grep -qx "ExecReload=/usr/sbin/nft -f /opt/openthinrdp/firewall.nft" $U &&
  grep -qx "ExecStop=/usr/sbin/nft delete table inet openthinrdp" $U && grep -q "^Before=network-pre.target" $U &&
    grep -qx "WantedBy=sysinit.target" $U'
ok "firewall: on in the image and after an update (units.sh), nftables in the package list" '( . $OTR/lib/units.sh;
  echo "${OTR_UNITS_ON[@]}" ) | grep -qw openthinrdp-firewall.service && pkg_list amd64 /src/image/packages.list |
  grep -qx nftables &&
  pkg_list arm64 /src/image/packages.list | grep -qx nftables'
mkdir -p /tmp/fwbin
fws() {
  printf '#!/bin/sh\nexit %s\n' "$1" >/tmp/fwbin/systemctl
  chmod +x /tmp/fwbin/systemctl
  PATH=/tmp/fwbin:$PATH "$OTR/selftest.sh" | grep -F '**Firewall**'
}
ok "firewall: the self test says when it is off, and when it is on" 'fws 3 | grep -qF -- "- \`WARN\` **Firewall**" &&
  fws 0 | grep -qF -- "- \`OK  \` **Firewall**"'
rm -rf /tmp/fwbin
nft delete table inet openthinrdp 2>/dev/null
rm -f /tmp/fw.err
