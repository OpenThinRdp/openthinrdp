#!/bin/bash
# Every scenario of the 802.1X lab with its checks (as root, after lab.sh image; it runs lab.sh up and down itself).
# The thin client runs its real scripts (the settings, otr/apply.py, dot1x.sh under systemd, networkd,
# wpa_supplicant); the other end is hostapd as a wired authenticator (its own EAP server, or FreeRADIUS), and for
# Wi-Fi hostapd as a WPA2/WPA3-Enterprise access point on mac80211_hwsim radios (skipped without the module: WIFI=0).
set -u
LAB=$(dirname "$(readlink -f "$0")")
OUT=$LAB/out
authenticator() { docker exec d1x-auth /lab/auth.sh "$@" >/dev/null; }
in_device() { docker exec d1x-dev "$@"; }
set_settings() { docker exec d1x-dev /lab/dev.sh set "$@" >/dev/null 2>&1; }
state() { in_device /opt/openthinrdp/dot1x.sh status; }
address() { in_device ip -4 -o addr show dev "${1:-eth0}" | awk '{print $4}' | grep -v '^169\.254\.'; }
mark() {
  in_device /lab/dev.sh mark "$1"
  echo "--- $1"
}
. "$LAB/../lib-checks.sh"
show() { echo "     state: $(state)"; }
dropped() { docker exec d1x-auth nft list chain inet lab in | sed -n 's/.*counter packets \([0-9]*\).*/\1/p' |
  head -1; }
PKI=$LAB/pki
# the window in which one failed attempt is counted (the supplicant waits between tries): the first failure is waited
# for, then the window is watched, which is the point of the check
WINDOW=30
# whatever happens (a failed up included) the containers and the veth pair are taken down, unless KEEP=1
trap '[ "${KEEP:-0}" = 1 ] || "$LAB/lab.sh" down >/dev/null 2>&1' EXIT
"$LAB/lab.sh" up || exit 1
authenticator hostapd server

mark "1 PEAP: the address asked again as soon as the port opens"
set_settings DOT1X=peap EAP_IDENTITY=thinuser EAP_ANONYMOUS=anonymous@lab.example EAP_CA=lab-ca.crt \
  EAP_SERVER_NAME=radius.lab.example EAP_PASSWORD=Secret-Pw1
upto 'state | grep -q authenticated' 40
ok "PEAP: authenticated" '[ "$(state)" = "eth0: authenticated (PEAP, server radius.lab.example)" ]'
ok "PEAP: the address within 5 s of it (what was asked before, the switch dropped: $(dropped))" \
  'upto "[ -n \"\$(address)\" ]" 5'
ok "PEAP: the event" \
  'in_device grep -q "802.1X: authenticated on eth0 (PEAP, server radius.lab.example)" /var/log/openthinrdp/events.log'

mark "2 PEAP: a wrong password, tried once"
n0=$(grep -c "CTRL-EVENT-EAP-FAILURE" "$OUT/port.log")
set_settings EAP_PASSWORD=Wrong-Pw9
upto 'state | grep -q failed' 20
sleep "$WINDOW"
ok "wrong password: failed, next try in an hour" \
  'state | grep -q "^eth0: failed: password refused by the server: next try at"'
ok "wrong password: one attempt in 30 s (the account is not locked)" \
  '[ $(( $(grep -c "CTRL-EVENT-EAP-FAILURE" $OUT/port.log) - n0 )) = 1 ]'

mark "3 a new password from the manager"
printf 'Secret-Pw1\n' | docker exec -i d1x-dev /opt/openthinrdp/dot1x.sh password >/dev/null
upto 'state | grep -q authenticated' 20
ok "new password: authenticated at once, the address asked again" \
  'state | grep -q "^eth0: authenticated" && upto "[ -n \"\$(address)\" ]" 20'

mark "4 no authenticator: a port without 802.1X"
authenticator nohostapd
authenticator flap 5
upto 'state | grep -q "no authenticator"' 40
ok "no authenticator: said in the state and the events" \
  '[ "$(state)" = "eth0: no authenticator: DHCP without 802.1X" ] &&
    in_device grep -q "802.1X: no authenticator on eth0" /var/log/openthinrdp/events.log'
ok "no authenticator: the address came all the same" '[ -n "$(address)" ]'

mark "5 the authenticator back, cable out and in"
authenticator closeport
authenticator hostapd server
authenticator flap 2
upto 'state | grep -q authenticated' 25
ok "cable out and in: link down seen, authenticated again, address again" \
  'in_device grep -q "802.1X: link down on eth0" /var/log/openthinrdp/events.log && state |
    grep -q "^eth0: authenticated" && upto "[ -n \"\$(address)\" ]" 20'

mark "6 the client certificate from the manager"
give_client() { docker exec -i d1x-dev /opt/openthinrdp/dot1x.sh client; }
ok "certificate: another key, an encrypted key without password, a wrong .pfx password: refused" \
  'cat $PKI/client.crt $PKI/client2.key | give_client | grep -q "^ERROR=the private key does not belong" &&
    cat $PKI/client.crt $PKI/client-enc.key | give_client | grep -q "^ERROR=the private key cannot be read" &&
    { echo PASSWORD=nope; echo "PKCS12=$(base64 -w0 $PKI/client.p12)"; } | give_client |
    grep -q "^ERROR=the PKCS#12 file cannot be opened"'
ok "certificate: .pfx (also legacy algorithms) and PEM with an encrypted key accepted" \
  '{ echo PASSWORD=Pfx-Pw1; echo "PKCS12=$(base64 -w0 $PKI/client-legacy.p12)"; } | give_client |
    grep -q "^OK=client" && { echo PASSWORD=Key-Pw1; cat $PKI/client.crt $PKI/client-enc.key; } | give_client |
    grep -q "^OK=client" && { echo PASSWORD=Pfx-Pw1; echo "PKCS12=$(base64 -w0 $PKI/client.p12)"; } | give_client |
    grep -q "^OK=client CN=host/thin1.lab.example"'

mark "7 EAP-TLS"
set_settings DOT1X=tls EAP_IDENTITY= EAP_ANONYMOUS=
upto 'state | grep -q "authenticated (EAP-TLS"' 20
ok "EAP-TLS: authenticated with the certificate, identity from its name" \
  'state | grep -q "^eth0: authenticated (EAP-TLS, server radius.lab.example)" &&
    in_device grep -q "identity=\"host/thin1.lab.example\"" /run/openthinrdp/dot1x/eth0.conf'

mark "8 EAP-TLS: a server of another CA with the same name"
authenticator hostapd rogue-server
authenticator flap 1
upto 'state | grep -q failed' 20
ok "rogue server: refused, its certificate not accepted" \
  'state | grep -q "^eth0: failed: certificate of the server not accepted: unable to get local issuer certificate"'

mark "9 EAP-TLS: a server of the right CA with another name"
authenticator hostapd other-server
authenticator flap 1
upto 'state | grep -q "Domain suffix"' 20
ok "other name: refused (domain_suffix_match)" \
  'state | grep -q "^eth0: failed: certificate of the server not accepted: Domain suffix mismatch"'

mark "10 PEAP with that server: the password does not leave, no wait"
set_settings DOT1X=peap EAP_IDENTITY=thinuser EAP_ANONYMOUS=anonymous@lab.example
# the state of step 9 says the same words: a failure said after this mark; the switch is silent for a minute after one
upto 'in_device sed -n "/===== 10 PEAP/,\$p" /var/log/openthinrdp/events.log | grep -q "802.1X: failed on eth0"' 90
ok "PEAP, other name: refused before the password, no hour of wait" \
  'state | grep -q "Domain suffix mismatch" &&
    absent "test -e /run/openthinrdp/dot1x/eth0.hold" in_device sh -c'

mark "11-13 through FreeRADIUS"
docker exec d1x-auth /lab/radius.sh >/dev/null && authenticator hostapd server radius && authenticator flap 1
upto 'state | grep -q authenticated' 25
ok "FreeRADIUS PEAP: authenticated" \
  'state | grep -q "^eth0: authenticated (PEAP, server radius.lab.example)" &&
    grep -q "Sent Access-Accept" $OUT/freeradius.log'
set_settings DOT1X=tls EAP_IDENTITY= EAP_ANONYMOUS=
upto 'state | grep -q "authenticated (EAP-TLS"' 25
ok "FreeRADIUS EAP-TLS: authenticated" 'state | grep -q "^eth0: authenticated (EAP-TLS"'
r0=$(grep -c "Sent Access-Reject" "$OUT/freeradius.log")
set_settings DOT1X=peap EAP_IDENTITY=thinuser EAP_ANONYMOUS=anonymous@lab.example EAP_PASSWORD=Wrong-Pw9
upto 'state | grep -q failed' 20
sleep "$WINDOW"
ok "FreeRADIUS wrong password: refused once in 30 s, then the wait" \
  'state | grep -q "^eth0: failed: user or password refused by the server: next try at" &&
    [ $(( $(grep -c "Sent Access-Reject" $OUT/freeradius.log) - r0 )) = 1 ]'

mark "14 EAP-TLS before the certificate arrives"
authenticator hostapd server
in_device rm -f /etc/openthinrdp/dot1x/client.crt /etc/openthinrdp/dot1x/client.key
set_settings DOT1X=tls EAP_IDENTITY= EAP_ANONYMOUS= EAP_PASSWORD=Secret-Pw1
upto 'state | grep -q incomplete' 20
ok "no certificate yet: incomplete, said" 'state | grep -q "^eth0: incomplete: no client certificate"'
{
  echo PASSWORD=Pfx-Pw1
  echo "PKCS12=$(base64 -w0 "$PKI/client.p12")"
} | docker exec -i d1x-dev /opt/openthinrdp/dot1x.sh client >/dev/null
upto 'state | grep -q authenticated' 20
ok "the certificate arrives: authenticated without touching anything else" \
  'state | grep -q "^eth0: authenticated (EAP-TLS"'

mark "15 off"
set_settings DOT1X=off
upto '[ "$(state)" = off ]' 20
ok "off: no supplicant" '[ "$(state)" = off ] && absent "pgrep -f \"[w]pa_supplicant -D wired\"" in_device sh -c'
ok "secrets: never in the settings, the status or the events" \
  'in_device /opt/openthinrdp/run report.run >/dev/null 2>&1;
    absent "grep -rqE \"Secret-Pw1|Wrong-Pw9|PRIVATE KEY\" /etc/openthinrdp/openthinrdp.conf \
      /run/openthinrdp-status.txt /var/log/openthinrdp/events.log" in_device sh -c'

if [ "${WIFI:-1}" = 1 ] && modprobe -n mac80211_hwsim 2>/dev/null; then
  "$LAB/lab.sh" wifi-up >/dev/null
  wifi_state() { in_device wpa_cli -p /run/wpa_supplicant -i wlan0 status 2>/dev/null; }
  mark "W1 Wi-Fi WPA2-Enterprise (WPA-EAP and SHA256 offered, PMF optional), PEAP"
  authenticator wlan server "WPA-EAP WPA-EAP-SHA256" 1
  set_settings WIFI=on WIFI_SSID=Lab-Enterprise WIFI_COUNTRY=IT WIFI_SECURITY=peap EAP_IDENTITY=thinuser \
    EAP_ANONYMOUS=anonymous@lab.example
  upto 'wifi_state | grep -q "^wpa_state=COMPLETED"' 40
  ok "Wi-Fi WPA2-Enterprise PEAP: connected, address" \
    'wifi_state | grep -q "^EAP state=SUCCESS" && wifi_state | grep -q "^selectedMethod=25" &&
      upto "[ -n \"\$(address wlan0)\" ]" 20'
  mark "W2 WPA3-Enterprise only (SHA256, PMF required), PEAP"
  authenticator wlan server "WPA-EAP-SHA256" 2
  upto 'wifi_state | grep -q "^pmf=2" && wifi_state | grep -q "^wpa_state=COMPLETED"' 40
  ok "Wi-Fi WPA3-Enterprise PEAP: connected with SHA256 and PMF" \
    'wifi_state | grep -q "^key_mgmt=WPA2-EAP-SHA256" && wifi_state | grep -q "^pmf=2"'
  mark "W3 WPA3-Enterprise, EAP-TLS"
  set_settings WIFI_SECURITY=tls EAP_IDENTITY= EAP_ANONYMOUS=
  upto 'wifi_state | grep -q "^selectedMethod=13" && wifi_state | grep -q "^wpa_state=COMPLETED"' 40
  ok "Wi-Fi WPA3-Enterprise EAP-TLS: connected" \
    'wifi_state | grep -q "^selectedMethod=13 (EAP-TLS)" && wifi_state | grep -q "^EAP state=SUCCESS"'
  mark "W4 an older WPA2-Enterprise access point (WPA-EAP only, no PMF), PEAP"
  set_settings WIFI_SECURITY=peap EAP_IDENTITY=thinuser EAP_ANONYMOUS=anonymous@lab.example
  authenticator wlan server "WPA-EAP" 0
  upto 'wifi_state | grep -q "^key_mgmt=WPA2/IEEE 802.1X/EAP" && wifi_state | grep -q "^wpa_state=COMPLETED"' 40
  ok "Wi-Fi WPA2-Enterprise without PMF: connected" \
    'wifi_state | grep -q "^key_mgmt=WPA2/IEEE 802.1X/EAP" && wifi_state | grep -q "^selectedMethod=25"'
  mark "W5 an access point with a server of another name"
  # (only what the supplicant says from here on: the wired steps before said the same words)
  since=$(in_device date +@%s)
  w5_said() { in_device journalctl -q --no-pager -t wpa_supplicant --since "$since"; }
  authenticator wlan other-server "WPA-EAP WPA-EAP-SHA256" 1
  upto 'w5_said | grep -q "Domain suffix mismatch"' 40
  ok "Wi-Fi, server of another name: not connected, the certificate refused" \
    'lacks "$(wifi_state)" "^wpa_state=COMPLETED" && w5_said | grep -q "Domain suffix mismatch"'
  in_device /opt/openthinrdp/run report.run >/dev/null 2>&1
  ok "Wi-Fi: the report says the network is enterprise" \
    'in_device grep -q "^WIFI_STATUS=.*(802.1X PEAP)" /run/openthinrdp-status.txt'
fi

echo "lab: passed $PASS, failed $FAIL"
[ $FAIL = 0 ]
