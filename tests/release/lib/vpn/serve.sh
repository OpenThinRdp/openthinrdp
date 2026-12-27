#!/bin/bash
set -e
mkdir -p /k && cd /k
ec=(-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes)
openssl req -x509 "${ec[@]}" -days 30 -subj /CN=ca -keyout ca.key -out ca.crt -addext keyUsage=critical,keyCertSign
for who in server client; do
  openssl req "${ec[@]}" -subj "/CN=$who" -keyout "$who.key" -out "$who.csr"
  openssl x509 -req -in "$who.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -days 30 -out "$who.crt" \
    -extfile <(printf '%s\n' "extendedKeyUsage=${who}Auth" keyUsage=critical,digitalSignature,keyAgreement)
done
{
  printf '%s\n' client "dev tun" "proto tcp-client" nobind "remote-cert-tls server"
  for f in ca:ca.crt cert:client.crt key:client.key; do
    echo "<${f%:*}>"
    cat "${f#*:}"
    echo "</${f%:*}>"
  done
} >client.ovpn
wg genkey | tee wg.key | wg pubkey >wg.pub
ip link add wg0 type wireguard
wg set wg0 listen-port 51820 private-key wg.key
ip address add 198.18.9.1/24 dev wg0
ip link set wg0 up
exec openvpn --dev tun --proto tcp-server --port 1194 --topology subnet --server 10.8.0.0 255.255.255.0 \
  --ca ca.crt --cert server.crt --key server.key --dh none --keepalive 10 60
