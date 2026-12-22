# The firewall of the device (firewall.nft, openthinrdp-firewall.service). Sourced by run-tests.sh (ok, $OTR).
# The rules are loaded for real into the network of the test container, its own: the container needs
# --cap-add NET_ADMIN (without it nft cannot read the kernel's tables, and the first test fails saying so).
FWR=$OTR/firewall.nft
nft -f $FWR 2>/tmp/fw.err; r=$?
ok "firewall: the rules load (the container needs --cap-add NET_ADMIN: $(head -c 200 /tmp/fw.err))" '[ $r = 0 ]'
nft -f $FWR 2>>/tmp/fw.err; r=$?
ok "firewall: loaded again (an update) the table is made again, not added twice" '[ $r = 0 ] && [ "$(nft list tables | grep -c "inet openthinrdp")" = 1 ] && [ "$(nft list chain inet openthinrdp input | grep -c "tcp dport 22 ct state new limit rate 30/minute burst 20 packets accept")" = 1 ]'
FL=$(nft list table inet openthinrdp 2>/dev/null)
ok "firewall: in, nothing but SSH, ping, the network's own messages and the answers; nothing forwarded" 'echo "$FL" | grep -q "hook input priority filter; policy drop;" &&
  echo "$FL" | grep -q "hook forward priority filter; policy drop;" && echo "$FL" | grep -q "ct state established,related accept" && [ "$(echo "$FL" | grep -cE "dport [0-9]+ accept")" = 3 ] && echo "$FL" | grep -q "tcp dport 22 ct state new limit rate" && ! echo "$FL" | grep -q "tcp dport 22 accept" &&
  echo "$FL" | grep -q "udp dport 68 accept" && ! echo "$FL" | grep -qE "dport (5900|6080) "'
ok "firewall: the rules of others left alone (no flush of the whole ruleset)" '! grep -qE "^[[:space:]]*flush ruleset" $FWR && nft add table inet other && nft -f $FWR && nft list tables | grep -q "inet other" && nft delete table inet other'
ok "firewall: the service loads this file before the network, reloads it, and its stop removes the table" 'U=/etc/systemd/system/openthinrdp-firewall.service &&
  grep -qx "ExecStart=/usr/sbin/nft -f /opt/openthinrdp/firewall.nft" $U && grep -qx "ExecReload=/usr/sbin/nft -f /opt/openthinrdp/firewall.nft" $U &&
  grep -qx "ExecStop=/usr/sbin/nft delete table inet openthinrdp" $U && grep -q "^Before=network-pre.target" $U && grep -qx "WantedBy=sysinit.target" $U'
ok "firewall: on in the image and after an update (units.sh), loaded at once by the update, nftables in the package list" '( . $OTR/lib/units.sh; echo $OTR_UNITS_ON ) | grep -qw openthinrdp-firewall.service &&
  grep -q "^systemctl reload-or-restart openthinrdp-firewall.service" /src/management/publish/install.sh && pkg_list amd64 /src/image/lb/packages.list | grep -qx nftables &&
  pkg_list arm64 /src/image/lb/packages.list | grep -qx nftables'
mkdir -p /tmp/fwbin
fws(){ printf '#!/bin/sh\nexit %s\n' $1 > /tmp/fwbin/systemctl; chmod +x /tmp/fwbin/systemctl; PATH=/tmp/fwbin:$PATH $OTR/selftest.sh | grep -F '**Firewall**'; }
ok "firewall: the self test says when it is off, and when it is on" 'fws 3 | grep -qF -- "- \`WARN\` **Firewall**" && fws 0 | grep -qF -- "- \`OK  \` **Firewall**"'
rm -rf /tmp/fwbin
nft delete table inet openthinrdp 2>/dev/null; rm -f /tmp/fw.err
