# Tests of RD Gateway, VPN, 802.1X and Wi-Fi Enterprise, Kerberos names. Sourced by run-tests.sh (ok, $OTR and what the
# parts before set up), in its order.
# --- RD Gateway: validation, and the options connect() of the kiosk gives FreeRDP (FreeRDP replaced by a stub)
ok "RD Gateway: a name, a name:port and an address are accepted" 'check x "RDP_GATEWAY=rdg.example.com" && check x "RDP_GATEWAY=rdg.example.com:8443" && check x "RDP_GATEWAY=192.0.2.10"'
ok "RD Gateway: a bad name or port is refused" '! check x "RDP_GATEWAY=rdg example" && ! check x "RDP_GATEWAY=rdg.example.com:0" && ! check x "RDP_GATEWAY=rdg.example.com:70000"'
# a computer or broker: the ports of the real networks (3389, 3390, ...), IPv6 (plain, and in brackets with a port) and a
# fully qualified name copied with its trailing dot. A value with a stray colon is refused, never read as an address.
ok "computer or broker: an IPv6 address, plain or in brackets with a port, and a name with a trailing dot" 'check x "BROKER=fd00::1" && check x "BROKER=[fd00::1]:3390" && check x "BROKER=pc.example.test." && check x "BROKER=192.168.1.50:3390"'
ok "computer or broker: an address that is no IPv6 address is refused (a:b:c, two groups and a port)" '! check x "BROKER=a:b:c" && ! check x "BROKER=a:b:3390"'
# the message says which value it refused: "Broker not valid" alone said nothing on the phone
ok "broker refused: the message names the value" 'printf "BROKER=not a host\n" > "$T"; $OTR/save-config.sh "$T" 2>&1 | grep -q "Broker not valid.*not a host"'
# the messages are printed with %s, not %b: a backslash in a refused value does not cut what follows it
ok "save-config: a backslash in a refused value does not cut the messages after it" 'printf "BROKER_FALLBACK=x\\\\c\nLANGUAGE=x1\n" > "$T"; $OTR/save-config.sh "$T" 2>&1 | grep -q "Language not available"'
# echo treated "-n" as an option and printed nothing: POWER_ON_DAYS=-n was accepted as all days
ok "days: a value that looks like an echo option is refused, not read as all days" '! check x "POWER_ON_DAYS=-n"'
# cfg() drops the spaces around a value, as save-config.sh does: a site.conf edited on Windows must still apply
ok "cfg drops the spaces a hand-edited site.conf leaves around a value" 'printf "WIFI=on \n" > /etc/openthinrdp/site.conf; q="$(cfg WIFI)"; : > /etc/openthinrdp/site.conf; [ "$q" = on ]'
ok "RD Gateway: use always, detect (rileva), anything else always" 'printf "RDP_GATEWAY_USE=Rileva\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "RDP_GATEWAY_USE=detect" &&
  printf "RDP_GATEWAY_USE=x\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "RDP_GATEWAY_USE=always"'
ok "bits per colour: by default nothing is touched (a change blacks the monitor out at every start), garbage neither" '[ ! -f /tmp/bpc.def ] && [ ! -f /tmp/bpc.bad ]'
rm -f /tmp/bpc.* /tmp/conf.save
rm -f /tmp/lay.* /tmp/conf.save
BRD=$(mktemp -d); mkdir -p $BRD/bin $BRD/home
for c in chromium firefox-esr; do printf '#!/bin/sh\n{ echo "$*"; echo "GDK_SCALE=${GDK_SCALE:-} GDK_DPI_SCALE=${GDK_DPI_SCALE:-}"; } > %s/$(basename $0).out\n' $BRD > $BRD/bin/$c; chmod +x $BRD/bin/$c; done
brs chromium 150; cp $BRD/chromium.out $BRD/ch150; brs chromium 100; cp $BRD/chromium.out $BRD/ch100; brs firefox 150; cp $BRD/firefox-esr.out $BRD/ff150.out; cp $BRD/home/.config/otr-web-ff/user.js $BRD/ff150.js; brs firefox 100; cp $BRD/home/.config/otr-web-ff/user.js $BRD/ff100.js
rm -rf $BRD
rm -f /tmp/disp.* /tmp/conf.save
rm -f /tmp/frdp.* /tmp/conf.save $OTR_KRUN/kiosk.vm

# --- VPN (vpn.sh): validation, the OpenVPN profile and password
WGK=xZdCoEDtS1ifk4PSADylZOMj2EMm3Ik7bFRPoRxrxAo=
ok "VPN: WireGuard settings accepted, wg and ovpn as aliases" 'check x "$(printf "VPN=WG\nVPN_SERVER=vpn.example.com\nVPN_SERVER_KEY=%s\nVPN_ADDRESS=10.8.0.15/24\nVPN_ROUTES=192.168.0.0/23, 10.1.0.0/16\nVPN_DNS=192.168.1.10" $WGK)" &&
  printf "VPN=WG\nVPN_ROUTES=192.168.0.0/23, 10.1.0.0/16\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=wireguard" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN_ROUTES=192.168.0.0/23 10.1.0.0/16" && printf "VPN=ovpn\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=openvpn"'
ok "VPN: anything else is off" 'printf "VPN=yes\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=off"'
ok "VPN: a bad server, key, address, route or DNS is refused" '! check x "VPN_SERVER=vpn example" && ! check x "VPN_SERVER=vpn.example.com:0" && ! check x "VPN_SERVER_KEY=abc=" &&
  ! check x "VPN_SERVER_KEY=${WGK%??}B=" && ! check x "VPN_ADDRESS=10.8.0.15" && ! check x "VPN_ADDRESS=10.8.0.15/33" && ! check x "VPN_ROUTES=192.168.0.0" && ! check x "VPN_DNS=dc1"'
ok "VPN: WireGuard without its settings is no error (the address comes per device)" 'check x "VPN=wireguard"'
rm -rf /tmp/vpnrun /tmp/vpnres*
P='client\r\ndev tun\r\nremote vpn.example.com 1194\r\nauth-user-pass\r\n<key>\r\nKEY\r\n</key>\r\n'
ok "VPN profile: one that runs a command is refused, nothing stored" 'printf "${P}up /tmp/x.sh\r\n" | $OTR/vpn.sh profile | grep -q "^ERROR=" &&
  printf "${P}  Script-Security 2\n" | $OTR/vpn.sh profile | grep -q "^ERROR=" && [ ! -e $OTR_ETC/vpn/openvpn.conf ]'
ok "VPN profile: every option that runs a program or writes a file is refused, also as --option, quoted, or iproute" 'for l in "iproute /tmp/x.sh" "--up /tmp/x.sh" "\"up\" /tmp/x.sh" "tls-export-cert /tmp" "management-client-auth" "plugin /tmp/x.so" "config /tmp/more.conf" "ifconfig-pool-persist /tmp/p"; do
  printf "${P}$l\n" | $OTR/vpn.sh profile | grep -q "^ERROR=" || exit 1; done; [ ! -e $OTR_ETC/vpn/openvpn.conf ]'
ok "VPN profile: a file that is no client profile is refused" 'echo hello | $OTR/vpn.sh profile | grep -q "^ERROR=not an OpenVPN"'
ok "VPN profile: stored root-only, without the Windows line ends and the UTF-8 mark" 'printf "\xef\xbb\xbf$P" | $OTR/vpn.sh profile | grep -qx OK=profile &&
  [ "$(stat -c %a $OTR_ETC/vpn/openvpn.conf)" = 600 ] && head -1 $OTR_ETC/vpn/openvpn.conf | grep -qx client && ! grep -q $'"'"'\r'"'"' $OTR_ETC/vpn/openvpn.conf'
ok "VPN password: two lines needed, stored root-only without the UTF-8 mark" '! printf "user\n" | $OTR/vpn.sh auth >/dev/null &&
  printf "\xef\xbb\xbfmario\r\npass word\r\n" | $OTR/vpn.sh auth | grep -qx OK=auth && [ "$(head -1 $OTR_ETC/vpn/openvpn.auth)" = mario ] &&
  [ "$(sed -n 2p $OTR_ETC/vpn/openvpn.auth)" = "pass word" ] && [ "$(stat -c %a $OTR_ETC/vpn/openvpn.auth)" = 600 ] &&
  printf "mario\nlast-line-no-newline" | $OTR/vpn.sh auth | grep -qx OK=auth && [ "$(sed -n 2p $OTR_ETC/vpn/openvpn.auth)" = last-line-no-newline ]'
# the WireGuard pre-shared key from the manager (vpn.sh psk), post-quantum
WGK=$(head -c 32 /dev/urandom | base64)
ok "VPN WireGuard key: a pre-shared key stored root-only, a wrong one refused, empty takes it away" '( printf "%s\r\n" "$WGK" | $OTR/vpn.sh psk | grep -qx OK=psk &&
  [ "$(cat $OTR_ETC/vpn/wg.psk)" = "$WGK" ] && [ "$(stat -c %a $OTR_ETC/vpn/wg.psk)" = 600 ] && printf "not a key\n" | $OTR/vpn.sh psk | grep -q "^ERROR=" &&
  [ "$(cat $OTR_ETC/vpn/wg.psk)" = "$WGK" ] && printf "\n" | $OTR/vpn.sh psk | grep -qx OK=psk && [ ! -e $OTR_ETC/vpn/wg.psk ] )'
# SSH only with a post-quantum key exchange (SSH_PQ_ONLY), off by default, not changed from the kiosk
ok "SSH post-quantum only: off by default, on/off as the schema, a central-only key for the kiosk, the KexAlgorithms line in apply.sh" '[ "$(cfg SSH_PQ_ONLY)" = off ] &&
  printf "SSH_PQ_ONLY=yes\n" > "$T" && [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^SSH_PQ_ONLY=//p")" = on ] &&
  sed -n "s/^&fixed //p" $OTR/settings.schema | tr " " "\n" | grep -qx SSH_PQ_ONLY && kexl(){ S=/tmp/sshd.kex; : > $S.new; ( set +u; eval "$(grep "^ *\[ \"\$(cfg SSH_PQ_ONLY)\" = on \] &&
  echo .KexAlgorithms" /src/rootfs/opt/openthinrdp/apply.sh)" ); cat $S.new; rm -f $S.new; } && [ -z "$(kexl)" ] && cp $OTR_CONF /tmp/conf.kx && printf "SSH_PQ_ONLY=on\n" > $OTR_CONF &&
  kexl | grep -qx "KexAlgorithms mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com"; r=$?; cp /tmp/conf.kx $OTR_CONF; [ $r = 0 ]'
mkdir -p /usr/local/bin; printf '#!/bin/bash\necho "$*" > /tmp/ovpn.args\necho "AUTH: Received control message: AUTH_FAILED"\n' > /usr/local/bin/openvpn; chmod 755 /usr/local/bin/openvpn
echo VPN_ROUTES=192.168.0.0/23 >> $OTR_CONF; : > $OTR_EVENTS
ok "VPN OpenVPN: profile, password, routes and the scripts of vpn.sh on the command line" '$OTR/vpn.sh openvpn-run >/dev/null; grep -q -- "--config $OTR_ETC/vpn/openvpn.conf --auth-user-pass $OTR_ETC/vpn/openvpn.auth --route 192.168.0.0 255.255.254.0" /tmp/ovpn.args &&
  grep -q -- "--auth-retry none" /tmp/ovpn.args && grep -q -- "--up /opt/openthinrdp/vpn.sh openvpn-up" /tmp/ovpn.args'
ok "VPN OpenVPN: a refused password is not tried again at once (account lockout)" '[ -f /run/openthinrdp/vpn/openvpn.authfail ] && grep -q "refused by the server: next try in an hour" $OTR_EVENTS'
ok "VPN OpenVPN: new credentials from the manager clear the wait" 'printf "mario\nnew\n" | $OTR/vpn.sh auth >/dev/null && [ ! -e /run/openthinrdp/vpn/openvpn.authfail ]'
sed -i '/^VPN_ROUTES=/d' $OTR_CONF; rm -rf /usr/local/bin/openvpn /tmp/ovpn.args $OTR_ETC/vpn /run/openthinrdp/vpn
ok "VPN: status off when off; WireGuard without its settings says what is missing" '[ "$($OTR/vpn.sh status)" = off ] && echo VPN=wireguard >> $OTR_CONF && $OTR/vpn.sh apply &&
  $OTR/vpn.sh status | grep -q "VPN_SERVER, VPN_SERVER_KEY and VPN_ADDRESS are needed"'
sed -i '/^VPN=/d' $OTR_CONF; $OTR/vpn.sh apply; rm -rf /run/openthinrdp/vpn

# --- 802.1X on the cable (dot1x.sh) and Wi-Fi Enterprise (otr/net/eap.py): validation, the configurations wpa_supplicant
# gets (parsed by the real one), the secrets, the certificate from the manager, the wait before DHCP and its fallback.
# The protocol itself is tested against hostapd and FreeRADIUS in a lab (docs/configuration.md#8021x-and-wi-fi-enterprise);
# here wpa_supplicant, wpa_cli and systemd are stand-ins and the adapter a directory with its carrier.
ok "802.1X: peap, tls (eap-tls) and off, anything else off; Wi-Fi psk, peap, tls, anything else psk" 'printf "DOT1X=PEAP\nWIFI_SECURITY=EAP-TLS\n" > "$T"; P=$($OTR/save-config.sh "$T" --print 2>&1); echo "$P" | grep -qx DOT1X=peap &&
  echo "$P" | grep -qx WIFI_SECURITY=tls && printf "DOT1X=yes\nWIFI_SECURITY=wpa3\n" > "$T" && P=$($OTR/save-config.sh "$T" --print 2>&1) && echo "$P" | grep -qx DOT1X=off &&
  echo "$P" | grep -qx WIFI_SECURITY=psk'
ok "802.1X: identities DOMAIN\\user, user@domain, host/name, a computer account; quotes and ; refused" 'check x "EAP_IDENTITY=EXAMPLE\\thin-1" && check x "EAP_IDENTITY=host/pc1.example.com" &&
  check x "EAP_IDENTITY=PC1\$" && check x "EAP_ANONYMOUS=anonymous@example.com" && ! check x "EAP_IDENTITY=a\"b" && ! check x "EAP_ANONYMOUS=a;b"'
ok "802.1X: the CA is system (also when empty) or a .crt name of the site folder, never a path" 'printf "EAP_CA=\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx EAP_CA=system &&
  check x "EAP_CA=System" && check x "EAP_CA=corp-root.crt" && ! check x "EAP_CA=../corp.crt" && ! check x "EAP_CA=/etc/ssl/corp.crt" && ! check x "EAP_CA=corp.pem"'
ok "802.1X: server names normalized, a bad one refused" 'printf "EAP_SERVER_NAME=nps1.example.com, nps2.example.com;\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "EAP_SERVER_NAME=nps1.example.com nps2.example.com" &&
  ! check x "EAP_SERVER_NAME=nps_1.example.com"'
ok "802.1X: a missing password or certificate is no error (the device reports it)" 'check x "DOT1X=peap" && check x "DOT1X=tls" && check x "$(printf "WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=peap")"'
# A Wi-Fi whose key is lost (TPM cleared, manager never sent it) must not refuse every save for ever: the settings
# dialog and the Wi-Fi page (--heal) save the rest and leave the Wi-Fi as it is (tests below). Set without a key it
# is refused.
ok "Wi-Fi set now with no key: refused" '! check x "$(printf "WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=psk")"'
ok "802.1X password: 256 characters at most, printed only as a hash" '! check x "EAP_PASSWORD=$(printf "%0257d" 0)" && printf "EAP_PASSWORD=Pw|with=all \$tuff\n" > "$T" &&
  P=$($OTR/save-config.sh "$T" --print 2>&1) && ! echo "$P" | grep -q "tuff" && echo "$P" | grep -qx "EAP_PASSWORD=$(printf "Pw|with=all \$tuff" | sha256sum | cut -c1-64)"'
# a test CA, a client of it, and the CA in the site folder
X=/tmp/x509; mkdir -p $X /etc/openthinrdp/ca
openssl req -x509 -newkey rsa:2048 -nodes -keyout $X/ca.key -subj "/CN=Test CA" -days 30 -out $X/ca.crt 2>/dev/null
cli(){ openssl req -new -newkey rsa:2048 -nodes -keyout $X/$1.key -subj "/CN=$2" -out $X/$1.csr 2>/dev/null
  openssl x509 -req -in $X/$1.csr -CA $X/ca.crt -CAkey $X/ca.key -CAcreateserial ${3:--days 30} -out $X/$1.crt 2>/dev/null; }
cli client 'host\/thin1.example.test'; cli other 'host\/thin2.example.test'; cli old 'old' '-not_before 20200101000000Z -not_after 20200201000000Z'
openssl pkey -in $X/client.key -aes256 -passout pass:Key-Pw1 -out $X/client-enc.key
openssl pkcs12 -export -inkey $X/client.key -in $X/client.crt -certfile $X/ca.crt -passout pass:Pfx-Pw1 -out $X/client.p12
cp $X/ca.crt /etc/openthinrdp/ca/test-ca.crt
# stand-ins: wpa_supplicant keeps its configuration and says the lines of /tmp/wpa.script; wpa_cli writes what it is
# asked (terminate ends the supplicant); systemctl runs the unit of dot1x.sh in the background
mkdir -p /usr/local/sbin
cat > /usr/local/sbin/wpa_supplicant <<'STUB'
#!/bin/bash
rm -f /tmp/wpa.stop; IF=x
while [ $# -gt 0 ]; do case "$1" in -c) cp "$2" /tmp/wpa.conf ;; -i) IF=$2 ;; esac; shift; done
echo start >> /tmp/wpa.starts
[ -f /tmp/wpa.script ] && while IFS= read -r l; do sleep 0.2; echo "$IF: $l"; done < /tmp/wpa.script
n=0; while [ ! -f /tmp/wpa.stop ] && [ $n -lt 300 ]; do sleep 0.2; n=$((n + 1)); done   # 60 s at most: never for ever
STUB
cat > /usr/local/sbin/wpa_cli <<'STUB'
#!/bin/bash
echo "$*" >> /tmp/wpa_cli.log; case "$*" in *terminate*) touch /tmp/wpa.stop ;; esac
STUB
cat > /usr/local/sbin/systemctl <<'STUB'
#!/bin/bash
u=""; for a in "$@"; do case "$a" in openthinrdp-dot1x@*) u=${a#openthinrdp-dot1x@}; u=${u%.service} ;; esac; done
run(){ pgrep -f "dot1x(.sh)? run $u\$" >/dev/null; }
case "$1" in
  is-active) [ -n "$u" ] && run ;;
  start) [ -n "$u" ] && { run || { setsid /opt/openthinrdp/dot1x.sh run "$u" >> /tmp/d1x-run.log 2>&1 < /dev/null & }; } ;;
  stop) [ -n "$u" ] && { pkill -f "dot1x(.sh)? run $u\$"; touch /tmp/wpa.stop; sleep 0.5; } ;;
  list-units) pgrep -af "dot1x(.sh)? run" | awk '{print "openthinrdp-dot1x@" $NF ".service"}' | sort -u ;;
  *) exit 1 ;;
esac
STUB
chmod 755 /usr/local/sbin/wpa_supplicant /usr/local/sbin/wpa_cli /usr/local/sbin/systemctl
export NETSYS=/tmp/sys OTR_DOT1X_NOAUTH=2 OTR_DOT1X_WAIT=10 OTR_DOT1X_HOLD=600
mkdir -p /tmp/sys/eth9; echo 1 > /tmp/sys/eth9/carrier
# one scenario: the lines the "switch" makes the supplicant say, dot1x.sh wait as ifupdown runs it, its duration
scen(){ $OTR/dot1x.sh stop eth9; rm -f /tmp/wpa.* /tmp/wpa_cli.log /run/openthinrdp/dot1x/eth9.*; printf '%s\n' "$@" > /tmp/wpa.script
  [ $# = 0 ] && rm -f /tmp/wpa.script; : > $OTR_EVENTS; S0=$(date +%s); $OTR/dot1x.sh wait eth9; WAITED=$(( $(date +%s) - S0 )); }
st(){ cat /run/openthinrdp-dot1x/eth9 2>/dev/null; }
: > $OTR_CONF
printf 'DOT1X=peap\nEAP_IDENTITY=EXAMPLE\\thin\nEAP_ANONYMOUS=anonymous@example.test\nEAP_CA=test-ca.crt\nEAP_SERVER_NAME=nps1.example.test nps2.example.test\nEAP_PASSWORD=Pw "x" \\ y\n' > "$T"
$OTR/save-config.sh "$T" >/dev/null 2>&1
ok "802.1X password: stored root-only, never in the settings" '[ "$(cat $OTR_ETC/dot1x/password)" = "Pw \"x\" \\ y" ] && [ "$(stat -c %a $OTR_ETC/dot1x/password)" = 600 ] &&
  ! grep -q "Pw " $OTR_CONF && grep -qx "EAP_IDENTITY=EXAMPLE\\\\thin" $OTR_CONF'
printf 'EAP_PASSWORD=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "802.1X password: an empty one keeps the saved one" '[ "$(cat $OTR_ETC/dot1x/password)" = "Pw \"x\" \\ y" ]'
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/O=Test/CN=nps1.example.test' hash=00" \
  "CTRL-EVENT-EAP-SUCCESS EAP authentication completed successfully"
ok "802.1X PEAP: DHCP waits for the authentication, state and event" '[ "$(st)" = "authenticated (PEAP, server nps1.example.test)" ] && [ $WAITED -le 3 ] && grep -q "802.1X: authenticated on eth9 (PEAP, server nps1.example.test)" $OTR_EVENTS'
ok "802.1X PEAP: the configuration of the wired supplicant" 'grep -qx "ap_scan=0" /tmp/wpa.conf && grep -qx "	key_mgmt=IEEE8021X" /tmp/wpa.conf && grep -qx "	eap=PEAP" /tmp/wpa.conf &&
  grep -qx "	identity=\"EXAMPLE\\\\thin\"" /tmp/wpa.conf && grep -qx "	anonymous_identity=\"anonymous@example.test\"" /tmp/wpa.conf &&
  grep -qx "	ca_cert=\"/etc/openthinrdp/ca/test-ca.crt\"" /tmp/wpa.conf && grep -qx "	domain_suffix_match=\"nps1.example.test;nps2.example.test\"" /tmp/wpa.conf &&
  grep -qx "	phase2=\"auth=MSCHAPV2\"" /tmp/wpa.conf'
ok "802.1X PEAP: the password as hex, exactly (quotes, backslash, spaces)" '[ "$(sed -n "s/^	password=//p" /tmp/wpa.conf)" = "$(printf "Pw \"x\" \\\\ y" | od -An -v -tx1 | tr -d " \n")" ] && [ "$(stat -c %a /run/openthinrdp/dot1x/eth9.conf)" = 600 ]'
wpa_ctl(){ printf "bogus line\n" > /tmp/wpa.ctl; timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.ctl 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:"; }   # the control: a broken file IS refused with that text
ok "802.1X: the real wpa_supplicant reads the wired configuration (and refuses a broken one)" '[ -x /usr/sbin/wpa_supplicant ] && wpa_ctl && ! timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.conf 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:" &&
  sed "s/eap=PEAP/eap=PEAPX/" /tmp/wpa.conf > /tmp/wpa.bad && timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.bad 2>&1 | grep -qE "^Line [0-9]+:"'
ok "802.1X: the state readable by all, without secrets" '[ "$(stat -c %a /run/openthinrdp-dot1x/eth9)" = 644 ] && [ "$($OTR/dot1x.sh status)" = "eth9: authenticated (PEAP, server nps1.example.test)" ]'
scen
ok "802.1X: no authenticator, DHCP after the timeout (with EAPOL-Start again meanwhile)" '[ "$(st)" = "no authenticator: DHCP without 802.1X" ] && [ $WAITED -ge 2 ] && [ $WAITED -le 5 ] &&
  grep -q "802.1X: no authenticator on eth9" $OTR_EVENTS && grep -q "reassociate" /tmp/wpa_cli.log'
echo 0 > /tmp/sys/eth9/carrier; scen
ok "802.1X: no cable, ifup is not held (the supplicant authenticates when it comes)" '[ "$(st)" = "no link" ] && [ $WAITED -le 7 ]'
echo 1 > /tmp/sys/eth9/carrier; sleep 1.5
ok "802.1X: the cable plugged in, authenticating again" '[ "$(st)" = authenticating ] || [ "$(st)" = "no authenticator: DHCP without 802.1X" ]'
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "EAP-MSCHAPV2: failure message: 'FAILED' (retry not allowed, error 691)" "CTRL-EVENT-EAP-FAILURE EAP authentication failed"
sleep 2
ok "802.1X PEAP: a refused password stops the supplicant, not tried again for an hour (account lockout)" 'st | grep -q "^failed: password refused by the server: next try at [0-9][0-9]:[0-9][0-9], or as soon as a new password arrives$" &&
  grep -q terminate /tmp/wpa_cli.log && [ -f /run/openthinrdp/dot1x/eth9.hold ] && [ "$(wc -l < /tmp/wpa.starts)" = 1 ] && [ $WAITED -le 3 ]'
$OTR/dot1x.sh stop eth9; S0=$(date +%s); $OTR/dot1x.sh wait eth9; WAITED=$(( $(date +%s) - S0 ))
ok "802.1X PEAP: the adapter restarted meanwhile: still waiting, said at once, nothing sent" 'st | grep -q "^failed: password refused by the server: next try at" && [ $WAITED -le 3 ] && [ "$(wc -l < /tmp/wpa.starts)" = 1 ]'
ok "802.1X: a new password from the manager clears the wait, stored as a secret" 'printf "\xef\xbb\xbfNew-Pw2\r\n" | $OTR/dot1x.sh password | grep -qx OK=password &&
  [ "$(cat $OTR_ETC/dot1x/password)" = New-Pw2 ] && [ ! -f /run/openthinrdp/dot1x/eth9.hold ] && ! echo | $OTR/dot1x.sh password | grep -q OK'
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-TLS-CERT-ERROR reason=9 depth=0 subject='/CN=rogue.example.test' err='Domain suffix mismatch'" "CTRL-EVENT-EAP-FAILURE EAP authentication failed"
ok "802.1X: a server certificate refused is said, the password was not sent (no wait)" '[ "$(st)" = "failed: certificate of the server not accepted: Domain suffix mismatch (/CN=rogue.example.test)" ] &&
  [ ! -f /run/openthinrdp/dot1x/eth9.hold ] && grep -q "802.1X: failed on eth9: certificate of the server not accepted" $OTR_EVENTS'
# a hostile server: control characters and a very long error and name in the certificate it presents reach neither the state nor the events
ER=$(printf 'E%.0s' $(seq 1 300)); scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-TLS-CERT-ERROR reason=9 depth=0 subject='/CN=evil"$'\033'"[31m$ER' err='bad"$'\033'"[1mcert$ER'" "CTRL-EVENT-EAP-FAILURE EAP authentication failed"
ok "802.1X: the error and the name of a refused server certificate are printable and cut to 120 characters in the state and the events" '! st | grep -q "[^[:print:]]" && ! grep -q "$(printf "\033")" $OTR_EVENTS && [ "$(st | grep -o "E\+" | awk "{ if (length(\$0) > m) m = length(\$0) } END { print m }")" -le 120 ]'
# the key of the client is taken away also when the program is ended by a signal
rm -rf /run/openthinrdp/client.*; ( sleep 23 | $OTR/dot1x.sh client >/dev/null 2>&1 ) & sleep 1; pkill -TERM -f "dot1x.sh client"; sleep 1; pkill -f "sleep 23"
ok "802.1X certificate: the folder with the decrypted key is gone after a SIGTERM" '! ls -d /run/openthinrdp/client.* >/dev/null 2>&1'
# the client certificate from the manager
I(){ $OTR/dot1x.sh client; }
ok "802.1X certificate: a key of another certificate, a wrong password, expired, garbage: refused, nothing stored" 'cat $X/client.crt $X/other.key | I | grep -qx "ERROR=the private key does not belong to the certificate" &&
  { echo PASSWORD=nope; cat $X/client.crt $X/client-enc.key; } | I | grep -q "^ERROR=the private key cannot be read" && cat $X/old.crt $X/old.key | I | grep -q "^ERROR=the certificate expired" &&
  echo hello | I | grep -qx "ERROR=no certificate" && { echo PASSWORD=nope; echo "PKCS12=$(base64 -w0 $X/client.p12)"; } | I | grep -q "^ERROR=the PKCS#12 file cannot be opened" &&
  [ ! -e $OTR_ETC/dot1x/client.crt ] && [ ! -e $OTR_ETC/dot1x/client.key ]'
ok "802.1X certificate: PEM with an encrypted key (Windows line ends), stored decrypted as a secret" '{ echo PASSWORD=Key-Pw1; cat $X/client.crt $X/client-enc.key; } | sed "s/\$/\r/" | I | grep -q "^OK=client CN=host/thin1.example.test" &&
  [ "$(stat -c %a $OTR_ETC/dot1x/client.key)" = 600 ] && [ "$(stat -c %a $OTR_ETC/dot1x/client.crt)" = 644 ] && head -1 $OTR_ETC/dot1x/client.key | grep -qx -- "-----BEGIN PRIVATE KEY-----" &&
  grep -q "802.1X: client certificate received from the manager (CN=host/thin1.example.test" $OTR_EVENTS'
ok "802.1X certificate: a PKCS#12 file (.pfx) with its chain" '{ echo PASSWORD=Pfx-Pw1; echo "PKCS12=$(base64 -w0 $X/client.p12)"; } | I | grep -q "^OK=client" &&
  [ "$(grep -c "BEGIN CERTIFICATE" $OTR_ETC/dot1x/client.crt)" = 2 ] && openssl x509 -in $OTR_ETC/dot1x/client.crt -noout -subject | grep -q thin1'
printf 'DOT1X=tls\nEAP_IDENTITY=\nEAP_ANONYMOUS=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-SUCCESS EAP authentication completed successfully"
ok "802.1X EAP-TLS: the certificate and key, the identity from the certificate" '[ "$(st)" = "authenticated (EAP-TLS)" ] && grep -qx "	eap=TLS" /tmp/wpa.conf &&
  grep -qx "	identity=\"host/thin1.example.test\"" /tmp/wpa.conf && grep -qx "	client_cert=\"/etc/openthinrdp/dot1x/client.crt\"" /tmp/wpa.conf &&
  grep -qx "	private_key=\"/etc/openthinrdp/dot1x/client.key\"" /tmp/wpa.conf && ! grep -q "password=" /tmp/wpa.conf &&
  [ -x /usr/sbin/wpa_supplicant ] && wpa_ctl && ! timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.conf 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:"'
mv $OTR_ETC/dot1x/client.crt /tmp/client.crt.save; scen
ok "802.1X EAP-TLS without a certificate: says what is missing, DHCP at once" 'st | grep -q "^incomplete: no client certificate" && [ $WAITED -le 2 ] && grep -q "802.1X: settings incomplete on eth9: no client certificate" $OTR_EVENTS'
mv /tmp/client.crt.save $OTR_ETC/dot1x/client.crt
printf 'EAP_SERVER_NAME=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "802.1X: without a server name the status warns" '$OTR/dot1x.sh status | grep -q "WARNING: EAP_SERVER_NAME empty"'
printf 'EAP_SERVER_NAME=nps1.example.test\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
# Wi-Fi: the same EAP block, WPA2/WPA3-Enterprise; the personal network as before
W=/etc/wpa_supplicant/openthinrdp-wifi.conf
printf 'WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=tls\nWIFI_COUNTRY=it\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi Enterprise EAP-TLS: WPA2/WPA3 (WPA-EAP and SHA256, PMF when offered), the 802.1X certificate" 'grep -qx "country=IT" $W && grep -qx "	ssid=\"Corp\"" $W &&
  grep -qx "	key_mgmt=WPA-EAP WPA-EAP-SHA256" $W && grep -qx "	ieee80211w=1" $W && grep -qx "	eap=TLS" $W && grep -qx "	private_key=\"/etc/openthinrdp/dot1x/client.key\"" $W &&
  [ "$(stat -c %a $W)" = 600 ]'
printf 'WIFI_SECURITY=peap\nEAP_IDENTITY=EXAMPLE\\thin\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi Enterprise PEAP: the 802.1X password, read by the real wpa_supplicant" 'grep -qx "	eap=PEAP" $W && grep -q "^	password=$(printf New-Pw2 | od -An -v -tx1 | tr -d " \n")$" $W &&
  [ -x /usr/sbin/wpa_supplicant ] && wpa_ctl && ! timeout 3 /usr/sbin/wpa_supplicant -D nl80211 -i lo -c $W 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:"'
printf 'WIFI_SECURITY=psk\n' > "$T"
# the key is not there any more: it must be given again
ok "Wi-Fi back to a password: the key must be given again" '! check x "$(printf "WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=psk")"'
printf 'WIFI_SECURITY=psk\nWIFI_PSK=password123\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi personal: the file exactly as before" '[ "$(cat $W)" = "$(printf "ctrl_interface=/run/wpa_supplicant\ncountry=IT\nnetwork={\n\tssid=\"Corp\"\n\tpsk=%s\n\tkey_mgmt=WPA-PSK\n\tieee80211w=1\n}" "$(wpa_passphrase Corp password123 |
  sed -n "s/^[[:space:]]*psk=//p")")" ]'
# the key of the passphrase is made without wpa_passphrase, which takes the passphrase as an argument (any process list
# shows it): a stand-in on the PATH marks every call, and the keys must be the ones wpa_passphrase gives
WPAREAL=$(command -v wpa_passphrase); mkdir -p /tmp/wpastub; printf '#!/bin/bash\ntouch /tmp/wpastub/called\n' > /tmp/wpastub/wpa_passphrase; chmod 755 /tmp/wpastub/wpa_passphrase
PSKCASES=("Corp|password123" "$(printf 'Caf\xc3\xa9 Bar')|$(printf 'p\xc3\xa4\xc3\x9f\xc3\xb6rd-12345')" "a b|it's a \"pass\" \$x\\ 1" "N|$(printf 'x%.0s' $(seq 1 63))" "$(printf 's%.0s' $(seq 1 32))|12345678")
rm -f /tmp/wpastub/called; printf 'WIFI_SECURITY=psk\nWIFI_PSK=p\xc3\xa4ssword-123\n' > "$T"; PATH=/tmp/wpastub:$PATH LC_ALL=C.UTF-8 $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi passphrase saved: its key is the one wpa_passphrase gives, and wpa_passphrase is never called" '[ ! -e /tmp/wpastub/called ] &&
  grep -qx "	psk=$(LC_ALL=C.UTF-8 $WPAREAL Corp "$(printf "p\xc3\xa4ssword-123")" | sed -n "s/^[[:space:]]*psk=//p")" $W'
ok "no script runs wpa_passphrase any more (it would show the passphrase in a process list)" '! grep -rhE "^[^#]*\bwpa_passphrase\b" $OTR/*.sh $OTR/lib/*.sh'
rm -rf /tmp/wpastub; printf 'WIFI_SECURITY=psk\nWIFI_PSK=password123\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
# central settings: the password applied once, compared by hash; a Wi-Fi key left there does not loop on enterprise
printf 'EAP_PASSWORD=Central-Eap1\r\nWIFI_SECURITY=peap\r\nWIFI_PSK=password123\r\n' > $OTR_LIB/central-common.conf; : > $OTR_EVENTS
$OTR/central-apply.sh; $OTR/central-apply.sh
ok "802.1X: the central password applied once (hidden in the events), then in line" '[ "$(cat $OTR_ETC/dot1x/password)" = Central-Eap1 ] &&
  [ "$(grep -c "central configuration applied" $OTR_EVENTS)" = 1 ] && grep -q "EAP_PASSWORD(hidden)" $OTR_EVENTS && grep -q "^in line" $OTR_LIB/central-status'
rm -f $OTR_LIB/central-common.conf; : > $OTR_LIB/central-managed
reportrun
ok "802.1X: the report has the state, never the password or the key" 'grep -q "^DOT1X=eth9: " /run/openthinrdp-status.txt && grep -qx "CFG_DOT1X=tls" /run/openthinrdp-status.txt &&
  ! grep -qE "Central-Eap1|New-Pw2|PRIVATE KEY|$(printf Central-Eap1 | od -An -v -tx1 | tr -d " \n")" /run/openthinrdp-status.txt $OTR_CONF $OTR_EVENTS &&
  ! grep -q "^CFG_EAP_PASSWORD" /run/openthinrdp-status.txt'
printf 'DOT1X=off\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; $OTR/dot1x.sh apply
ok "802.1X off: the supplicants stopped, the status says off" '! pgrep -f "dot1x.sh run" >/dev/null && [ "$($OTR/dot1x.sh status)" = off ] && [ -z "$(ls /run/openthinrdp-dot1x/)" ]'
printf 'SETUP=Dominio\nWAKE_MAC=AA-BB-CC-DD-EE-FF\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "environment and Wake-on-LAN normalized (dominio = domain, MAC in lower case with colons), a bad MAC refused" '[ "$(cfg SETUP)" = domain ] && [ "$(cfg WAKE_MAC)" = aa:bb:cc:dd:ee:ff ] &&
  printf "WAKE_MAC=zz\n" > "$T" && ! $OTR/save-config.sh "$T" >/dev/null 2>&1'
printf 'CONNECTIONS=pc2 192.168.1.30:3390,laptop\nVPN=Tailscale\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "other computers and Tailscale saved; a bad computer refused" '[ "$(cfg CONNECTIONS)" = "pc2 192.168.1.30:3390 laptop" ] && [ "$(cfg VPN)" = tailscale ] && printf "CONNECTIONS=bad_name\n" > "$T" && ! $OTR/save-config.sh "$T" >/dev/null 2>&1'
printf 'BROWSER=Firefox-ESR\nWEB_BUTTON=app\nWEB_URL=https://portal.example.test/home\nWEB_ALLOW=https://docs.example.test/\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; bash /src/rootfs/opt/openthinrdp/browser-policy.sh nostart
ok "browser: Firefox ESR chosen, the same rules for every browser (valid JSON, only the sites allowed)" '[ "$(cfg BROWSER)" = firefox ] &&
  for f in /etc/chromium/policies/managed/openthinrdp.json /etc/brave/policies/managed/openthinrdp.json /etc/opt/edge/policies/managed/openthinrdp.json /etc/firefox/policies/policies.json; do python3 -m json.tool "$f" >/dev/null 2>&1 ||
  echo bad; done | grep -q bad; [ $? = 1 ] && grep -q "\"Exceptions\": \[\"https://portal.example.test/\*\", \"https://docs.example.test/\*\"\]" /etc/firefox/policies/policies.json'
mkdir -p "$OTR_ETC/ca"; echo x > "$OTR_ETC/ca/org-test.crt"; bash /src/rootfs/opt/openthinrdp/browser-policy.sh nostart
ok "browser: the certificate authorities of the organization reach the Firefox policy, and the sites stay as written" 'python3 -m json.tool /etc/firefox/policies/policies.json >/dev/null && grep -q "\"Certificates\": { \"Install\": \[.*\"$OTR_ETC/ca/org-test.crt\"" /etc/firefox/policies/policies.json && grep -q "\"Exceptions\": \[\"https://portal.example.test/\*\", \"https://docs.example.test/\*\"\]" /etc/firefox/policies/policies.json'
rm -f "$OTR_ETC/ca/org-test.crt"
ok "browser: Chrome and Edge refused where they do not exist (arm64), with the reason; Firefox is accepted there" 'printf "BROWSER=edge\n" > "$T"; o=$(OTR_ARCH=arm64 LC_ALL=C.UTF-8 $OTR/save-config.sh "$T" 2>&1); r=$?; [ $r != 0 ] && echo "$o" | grep -qF "$(otr_lang; printf %s "$L_BAD_BROWSER_ARCH")" &&
  printf "BROWSER=firefox\n" > "$T" && OTR_ARCH=arm64 $OTR/save-config.sh "$T" >/dev/null 2>&1; k=$?; sed -i "/^BROWSER=/d" $OTR_CONF; [ $k = 0 ]'
sed -i '/^BROWSER=/d; /^WEB_BUTTON=/d; /^WEB_URL=/d; /^WEB_ALLOW=/d' $OTR_CONF; $OTR/browser-policy.sh nostart
# the key of a browser repository is taken only when it holds the pinned main keys and no other (browser-install.sh): the
# fingerprints are read by lib/pgp-fpr.py (no gpg on the device), from an armored or a binary key file
ok "browser keys: the fingerprints of an armored and of a binary key file are read; a key of the pins is taken, another one or an extra key is refused" '( . $OTR/lib/browsers.sh; F=/src/tests/fixtures; A=5C2CB92015758D6A9AA5FFC2623D2D4B367E743C; B=A33E76C42F50770EBA266522C339CCB29394D399
  OTR_BROWSERS="t1|T|t|amd64|r|k|asc|l|$A
t2|T|t|amd64|r|k|asc|l|$B
t3|T|t|amd64|r|k|asc|l|$A $B
t4|T|t|amd64|r|k|asc|l|"
  [ "$(python3 $OTR/lib/pgp-fpr.py $F/pgp-test-key1.txt)" = $A ] && [ "$(python3 $OTR/lib/pgp-fpr.py $F/pgp-test-key1.bin)" = $A ] &&
  bro_key_ok t1 $F/pgp-test-key1.txt && bro_key_ok t1 $F/pgp-test-key1.bin && ! bro_key_ok t1 $F/pgp-test-key2.txt && ! bro_key_ok t4 $F/pgp-test-key1.txt &&
  cat $F/pgp-test-key1.txt $F/pgp-test-key2.txt > /tmp/pgp-two && ! bro_key_ok t1 /tmp/pgp-two && bro_key_ok t3 /tmp/pgp-two && ! bro_key_ok t1 /nonexistent; r=$?; rm -f /tmp/pgp-two; exit $r )'

sed -i '/^SETUP=/d; /^WAKE_MAC=/d; /^CONNECTIONS=/d; /^VPN=/d' $OTR_CONF
rm -rf /usr/local/sbin/wpa_supplicant /usr/local/sbin/wpa_cli /usr/local/sbin/systemctl /tmp/sys /tmp/wpa.* /tmp/wpa_cli.log /tmp/spec* $X $OTR_ETC/dot1x /etc/openthinrdp/ca
# no stand-in supplicant or dot1x loop of these scenarios outlives them
$OTR/dot1x.sh stop eth9 >/dev/null 2>&1; touch /tmp/wpa.stop; pkill -f /usr/local/sbin/wpa_supplicant 2>/dev/null; pkill -f 'dot1x.sh run' 2>/dev/null; true
sed -i '/^WIFI/d; /^DOT1X/d; /^EAP_/d' $OTR_CONF; rm -f $W; unset OTR_DOT1X_SYS OTR_DOT1X_NOAUTH OTR_DOT1X_WAIT OTR_DOT1X_HOLD

# connect.krb_host, the one the device runs
krb_host(){ python3 -c 'import asyncio, sys; sys.path.insert(0, "/opt/openthinrdp"); from otr.connect import krb_host; print(asyncio.run(krb_host(sys.argv[1])))' "$1"; }
# --- Kerberos: a server's own name instead of an alias shared by two brokers, or an address
broker_hosts
# names from /etc/hosts only: the DNS of the CI runners (Azure) sometimes gives a name to any private address, and the
# test failed now and then
cp /etc/nsswitch.conf /tmp/nsswitch.keep; sed -i 's/^hosts:.*/hosts: files/' /etc/nsswitch.conf
ok "Kerberos: an address with no name stays" '[ "$(krb_host 10.9.9.9)" = 10.9.9.9 ]'
cp /tmp/nsswitch.keep /etc/nsswitch.conf
ok "Kerberos: an unknown name stays" '[ "$(krb_host nowhere.example.test)" = nowhere.example.test ]'
