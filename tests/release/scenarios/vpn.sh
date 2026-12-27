# limit=2400
# A real VPN, both kinds, set up as the manager does it (settings, then the secrets over SSH): the tunnel up, an address
# behind it answering, kept after a restart, and gone when switched off.
vpn() { vm_ssh "sudo -n /opt/openthinrdp/vpn.sh $*" 2>&1; }
vpn_says() { vpn status | grep -qE "$1"; }
reached() { gssh ping -c1 -W2 "$1" >/dev/null; }
# no reply to a ping the device did send
unreached() { absent "ping -c1 -W2 $1" gssh; }
# setting SETTING=VALUE...: written on the running device, then applied
setting() {
  local s
  for s in "$@"; do
    gssh "sudo -n sed -i '/^${s%%=*}=/d' /etc/openthinrdp/site.conf; echo '$s' | sudo -n tee -a /etc/openthinrdp/site.conf"
  done >/dev/null
  vpn apply >>"$S/vpn.txt"
}
scenario() {
  local ct tcp udp pub psk
  docker build -q -t otr-rt-vpn "$LIB/vpn" >/dev/null || notrun "the VPN image could not be built"
  ct=$(docker run -d --cap-add NET_ADMIN --device /dev/net/tun -p 127.0.0.1::1194/tcp -p 127.0.0.1::51820/udp \
    otr-rt-vpn) || notrun "the VPN container did not start"
  CT+=("$ct")
  need 60 "the VPN servers" docker exec "$ct" ip -4 addr show tun0
  tcp=$(docker port "$ct" 1194/tcp | sed 's/.*://')
  udp=$(docker port "$ct" 51820/udp | sed 's/.*://')
  device bios BROKER=10.0.2.2
  signin_screen 330

  setting VPN=openvpn
  docker exec "$ct" cat /k/client.ovpn | sed "s/^client$/client\nremote 10.0.2.2 $tcp/" |
    vm_ssh "sudo -n /opt/openthinrdp/vpn.sh profile" >>"$S/vpn.txt" 2>&1 || fail "profile refused: $(tail -3 "$S/vpn.txt")"
  need 300 "OpenVPN up" vpn_says 'openvpn: up'
  check "the address behind the OpenVPN tunnel answers" reached 10.8.0.1
  no_failed_units

  setting VPN=wireguard "VPN_SERVER=10.0.2.2:$udp" "VPN_SERVER_KEY=$(docker exec "$ct" cat /k/wg.pub)" \
    VPN_ADDRESS=198.18.9.2/24
  check "the OpenVPN tunnel is gone" unreached 10.8.0.1
  need 300 "the key of the device is made" eval 'vpn pubkey | grep -q ='
  pub=$(vpn pubkey | tail -1 | tr -d '\r')
  docker exec "$ct" wg set wg0 peer "$pub" allowed-ips 198.18.9.2/32
  need 120 "the address behind the WireGuard tunnel answers" reached 198.18.9.1
  psk=$(docker exec "$ct" wg genpsk)
  echo "$psk" | docker exec -i "$ct" wg set wg0 peer "$pub" preshared-key /dev/stdin
  echo "$psk" | vm_ssh "sudo -n /opt/openthinrdp/vpn.sh psk" >>"$S/vpn.txt" 2>&1 || fail "pre-shared key refused"
  need 180 "WireGuard with the pre-shared key" reached 198.18.9.1
  check "it says post-quantum" vpn_says 'post-quantum'

  vm_off
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  need 180 "after a restart the tunnel is back" reached 198.18.9.1
  no_failed_units
  setting VPN=off
  check "switched off: no tunnel" unreached 198.18.9.1
  check "and it says so" vpn_says '^off'
  journal_clean
  vm_off
}
