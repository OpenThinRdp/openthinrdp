# limit=3600
# A device behind the proxy of a company, with no other way out: qemu lets it reach the proxy alone (Squid, in a
# container, with github.com, openthinrdp.com and a desktop behind it, under names only the proxy knows). Without PROXY
# nothing goes out; with a wrong password the proxy refuses and the device says so; with PROXY (NTLM, signed in by the
# relay of the device) the licence list of the website, the update from the releases and the session (RDP_PROXY) work;
# then the same session and apt through a proxy that asks for "Basic".
PROXY_PASS='Pr0xy-p@ss/w!'
NTLM_AT=10.0.2.101:3128
BASIC_AT=10.0.2.101:3129

scenario() {
  local ntlm_ct basic_ct image
  rdp_server
  throwaway_key
  publish "$LATEST"
  web_certificate github.com openthinrdp.com
  licence_keys_web
  image=otr-rt-proxy
  docker build -q -t "$image" "$LIB/proxy" >/dev/null || notrun "the image $image could not be built"
  GUEST_FWD=()
  proxy_server ntlm "$NTLM_AT"
  ntlm_ct=$PROXY_CT
  proxy_server basic "$BASIC_AT"
  basic_ct=$PROXY_CT

  OFFLINE=1
  device bios BROKER=rdp.example.test:3389 DEFAULT_USER=tester RDP_CERT=ignore LANGUAGE=en KEYBOARD=us \
    SHUTDOWN_SECS=0 UPDATE_FROM=github RDP_PROXY=on SIGNIN=pin
  vm_off
  trust_disk "$DISK"
  boot_behind_proxy
  licence_keys
  promise over

  say "without PROXY: nothing goes out"
  forget_and_ask
  check "no way to the Internet" gssh \
    "test -z \"\$(timeout 8 bash -c '</dev/tcp/1.1.1.1/80 && echo reached' 2>/dev/null)\""
  check "the website is not reached" absent \
    "curl -s -m 15 -o /dev/null -w '%{http_code}' https://openthinrdp.com/licenses/active.txt | grep -q 200" gssh
  need 120 "the device says it has no Internet" internet_is no
  check "no list of licences came" licence_is no
  check "nothing asked of the NTLM proxy" proxy_untouched "$ntlm_ct"

  say "a wrong password of the proxy"
  set_proxy "PROXY=TEST\\otr@$NTLM_AT" "PROXY_PASSWORD=wrong-$PROXY_PASS"
  boot_behind_proxy
  forget_and_ask
  need 180 "the device says the proxy refuses the password" internet_is proxy-auth
  need 60 "in the events" gssh "sudo -n grep -q 'asks for a user name and a password' /var/log/openthinrdp/events.log"
  check "no list of licences came" licence_is no

  say "PROXY with NTLM"
  set_proxy "PROXY=TEST\\otr@$NTLM_AT" "PROXY_PASSWORD=$PROXY_PASS"
  boot_behind_proxy
  check "the relay of the device runs" gssh "systemctl is-active -q openthinrdp-proxy"
  forget_and_ask
  need 240 "the licence of the site, from the website through the proxy" licence_is yes
  need 60 "the device says the Internet answers" internet_is yes
  need 60 "the proxy passed openthinrdp.com for the user" proxy_passed "$ntlm_ct" openthinrdp.com:443 otr
  check "the password is in no file others read" absent \
    "sudo -n grep -rqF '$PROXY_PASS' /etc/openthinrdp/openthinrdp.conf /var/log/openthinrdp /run/openthinrdp-status.txt" \
    gssh

  say "the update through the proxy"
  gssh "echo 0.5.0 | sudo -n tee /opt/openthinrdp/VERSION >/dev/null" || fail "the version could not be set back"
  forget_and_ask
  wait_update
  need 60 "the proxy passed github.com for the user" proxy_passed "$ntlm_ct" github.com:443 otr
  no_failed_units

  say "the session through the proxy"
  gssh "sudo -n sed -i '/^SIGNIN=/d' /etc/openthinrdp/site.conf /etc/openthinrdp/openthinrdp.conf" || true
  boot_behind_proxy
  session_through "a session through the NTLM proxy"
  need 60 "the proxy passed the desktop for the user" proxy_passed "$ntlm_ct" rdp.example.test:3389 otr
  journal_clean
  no_failed_units

  say "PROXY with Basic"
  set_proxy "PROXY=otr@$BASIC_AT" "PROXY_PASSWORD=$PROXY_PASS"
  boot_behind_proxy
  check "apt through the proxy" gssh "sudo -n apt-get -o APT::Update::Error-Mode=any update -qq"
  session_through "a session through the Basic proxy"
  need 60 "the proxy passed the desktop for the user" proxy_passed "$basic_ct" rdp.example.test:3389 otr

  say "PROXY taken away: nothing goes out again"
  set_proxy PROXY=
  boot_behind_proxy
  check "no password left" gssh "sudo -n test ! -e /etc/openthinrdp/proxy-password"
  signin_screen 330
  vm_type 'Prova-0300!'
  vm_key ret
  need 180 "without PROXY the desktop is not reached" screen_has 'cannot be resolved|not reachable|not found'
  check "no session on the server" no_session
  vm_off
  unset OFFLINE
}

# proxy_server SCHEME ADDRESS: a proxy of the company of its own, which the device finds at ADDRESS; sets PROXY_CT
proxy_server() {
  local at
  at=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$RDP_CT")
  PROXY_CT=$(docker run -d -p 127.0.0.1::3128 --add-host "rdp.example.test:$at" --add-host github.com:127.0.0.1 \
    --add-host openthinrdp.com:127.0.0.1 -e "SCHEME=$1" -e PROXY_USER=otr -e "PROXY_PASSWORD=$PROXY_PASS" \
    -e PROXY_DOMAIN=TEST -v "$LIB/https.py:/lib-https.py:ro" -v "$WWW:/www:ro" -v "$S/web:/certs:ro" otr-rt-proxy) ||
    notrun "the proxy did not start"
  CT+=("$PROXY_CT")
  at=$(docker port "$PROXY_CT" 3128/tcp | sed 's/.*://')
  GUEST_FWD+=("$2=$at")
  need 60 "the $1 proxy listens" docker exec "$PROXY_CT" sh -c 'grep -q ":0C38 .* 0A" /proc/net/tcp /proc/net/tcp6'
}
# licence_keys_web: the keys of the licence and, on the website, a list with the line of this site
licence_keys_web() {
  licence_make_keys
  licence_web "$WWW/licenses"
}
# boot_behind_proxy: the device started again. A company's network has its gateway all the same; qemu names none when it
# restricts the device, and the sign-in waits for one
boot_behind_proxy() {
  vm_off
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  gssh "sudo -n ip route add default via 10.0.2.2" || fail "the gateway could not be set"
  need 180 "the start finished" booted
}
# set_proxy SETTING...: saved as the settings screen saves them
set_proxy() {
  printf '%s\n' "$@" | vm_ssh "cat >/tmp/proxy.set && sudo -n /opt/openthinrdp/save-config.sh /tmp/proxy.set" ||
    fail "the settings could not be saved: $*"
}
# forget_and_ask: the report runs now, and asks the licence list and the release again
forget_and_ask() {
  gssh "sudo -n rm -f /var/lib/openthinrdp/license-asked /var/lib/openthinrdp/update/github-checked
    sudo -n systemctl restart --no-block openthinrdp-report" || fail "the report could not be started"
}
internet_is() { gssh "cat /run/openthinrdp-status.txt" | grep -qx "INTERNET=$1"; }
# proxy_log CONTAINER: what the proxy was asked, one line for each request
proxy_log() { docker exec "$1" cat /var/log/squid/access.log; }
proxy_untouched() {
  # (an empty log is the good answer: looked at once it could be read)
  proxy_log "$1" >"$S/proxy.asked" && none -E 'CONNECT|GET|HEAD' "$S/proxy.asked"
}
# proxy_passed CONTAINER NAME:PORT USER: a tunnel to it, for that user
proxy_passed() { grep -qE "TCP_TUNNEL/200 .* CONNECT $2 [^ ]*$3 " <<<"$(proxy_log "$1")"; }
# session_through WHAT: signed in from its screen, the session on the desktop, then ended
session_through() {
  signin_screen 330
  vm_type 'Prova-0300!'
  vm_key ret
  need 180 "$1" rdp_session
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
  docker exec "$RDP_CT" pkill -u tester openbox
  need 90 "the session ended" no_session
}
