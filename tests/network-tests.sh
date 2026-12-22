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
# od without -v folds repeated lines into "*": a 32-byte name whose halves are equal lost half of its hex digits
# the real wifi.sh connect with fakes: ls adds wlan0, wpa_supplicant keeps the file it was given and reports a wrong key.
# od -v: the name of 32 characters with two equal halves must reach the file as 64 hex digits (od alone folds the
# repeated line into "*")
WFB=$(mktemp -d)
printf '#!/bin/sh\nif [ "$1" = /sys/class/net ]; then /bin/ls /sys/class/net; echo wlan0; else exec /bin/ls "$@"; fi\n' > $WFB/ls
printf '#!/bin/bash\nwhile [ $# -gt 0 ]; do case $1 in -c) c=$2;; -f) l=$2;; esac; shift; done\ncp "$c" %s/try.conf; echo "pre-shared key may be incorrect" > "$l"\n[ -e /proc/$$/fd/9 ] && echo open > %s/fd9 || echo closed > %s/fd9\n' $WFB $WFB $WFB > $WFB/wpa_supplicant
chmod +x $WFB/ls $WFB/wpa_supplicant
WFS=ABCDEFGHIJKLMNOPABCDEFGHIJKLMNOP
wf_res=$(printf '%s\npassword123\n\n' "$WFS" | PATH=$WFB:$PATH $OTR/wifi.sh connect | tail -1)
wf_hex=$(sed -n 's/^  ssid=//p' $WFB/try.conf); wf_fd9=$(cat $WFB/fd9)
# names and passwords count in bytes (the image runs in UTF-8): 17 accented letters are 34 bytes, 16 are 32
wf_long=$(printf '%s\npassword123\n\n' "$(printf '\xc3\xa9%.0s' $(seq 1 17))" | LC_ALL=C.UTF-8 PATH=$WFB:$PATH $OTR/wifi.sh connect | tail -1)
wf_fit=$(printf '%s\npassword123\n\n' "$(printf '\xc3\xa9%.0s' $(seq 1 16))" | LC_ALL=C.UTF-8 PATH=$WFB:$PATH $OTR/wifi.sh connect | tail -1)
wf_pl=$(printf '%s\n%s\n\n' Net "$(printf '\xc3\xa9%.0s' $(seq 1 32))" | LC_ALL=C.UTF-8 PATH=$WFB:$PATH $OTR/wifi.sh connect | tail -1)
# a search that fails every time (the adapter busy) is exit 3 and an event, not an empty list that looks like "no networks"
printf '#!/bin/sh\necho "command failed: Device or resource busy (-16)" >&2\nexit 240\n' > $WFB/iw; chmod +x $WFB/iw; : > $OTR_EVENTS
wf_scan=$(PATH=$WFB:$PATH $OTR/wifi.sh scan); wf_scan_rc=$?
rm -rf $WFB /run/otr-wifi-test
ok "wifi.sh: the name goes to wpa_supplicant in hex, od must not fold it" '[ "$wf_res" = "result wrongkey" ] && [ "$wf_hex" = "$(printf "%s" "$WFS" | od -An -v -tx1 | tr -d " \n")" ] && [ ${#wf_hex} = 64 ]'
ok "wifi.sh scan: five failed searches end with exit 3, nothing on the output, and the events say why" '[ $wf_scan_rc = 3 ] && [ -z "$wf_scan" ] && grep -q "Wi-Fi: the search of networks failed 5 times: command failed: Device or resource busy" $OTR_EVENTS'
ok "wifi.sh: the supplicant of the try does not inherit the lock of the script (fd 9), as the comment of up() says" '[ "$wf_fd9" = closed ]'
ok "wifi.sh: the name counts in bytes (17 accented letters = 34 are refused, 16 = 32 go on), so does the password (32 = 64 bytes refused)" '[ "$wf_long" = "result invalid" ] && [ "$wf_fit" = "result wrongkey" ] && [ "$wf_pl" = "result invalid" ]'
ok "RD Gateway: use always, detect (rileva), anything else always" 'printf "RDP_GATEWAY_USE=Rileva\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "RDP_GATEWAY_USE=detect" &&
  printf "RDP_GATEWAY_USE=x\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "RDP_GATEWAY_USE=always"'
# FreeRDP as connect starts it: on its command line only /args-from:fd:3, its arguments in that pipe one per line
# up to an empty one (client/common/cmdline.c, args_from_fp). The stand-in keeps the two apart: frdp.argv, frdp.args
frdp(){
  xfreerdp3(){ local l me; printf '%s\n' "$@" > /tmp/frdp.argv; : > /tmp/frdp.args
    # where its input and its output go (no console to ask on, the log of the session)
    me=$BASHPID; l=$(readlink /proc/$me/fd/0); echo "$l" > /tmp/frdp.stdin; l=$(readlink /proc/$me/fd/1); echo "$l" > /tmp/frdp.stdout; cp $OTR_KRUN/kiosk.user /tmp/frdp.user 2>/dev/null || rm -f /tmp/frdp.user
    [ "$*" = /args-from:fd:3 ] && while IFS= read -r l <&3 && [ -n "$l" ]; do printf '%s\n' "$l" >> /tmp/frdp.args; done
    echo "${WLOG_FILTER:-}" > /tmp/frdp.wlog; return 0; }
  # FreeRDP starts through setsid (no console) and stdbuf (its log line by line): here they run the stand-in
  setsid(){ echo "$*" > /tmp/frdp.setsid; [ "$1" = -w ] && shift; "$@"; }
  stdbuf(){ echo "$*" > /tmp/frdp.stdbuf; [ "$1" = -oL ] && shift; "$@"; }; }
(
  kload
  usb_reclaim(){ :; }; usb_reset_id(){ :; }; usb_opt(){ echo /usb:auto; }; touch_ids(){ :; }; audio_defaults(){ echo "speaker none, microphone none"; }
  sleep(){ :; }; xrandr(){ :; }; sudo(){ :; }; frdp
  HASUDP=1 HASCAM=0 NTLMPKG=n KRBPKG=k MTUDP=(/multitransport:udp) FRCAPS=1 CAMID=""
  cp $OTR_CONF /tmp/conf.save; cp $OTR_EVENTS /tmp/frdp.evkeep
  # the password never on the command line of FreeRDP (every account reads /proc/<pid>/cmdline); one with a line break
  # cannot go through the pipe: refused as a wrong password (134), FreeRDP not started
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; connect u 'S3cret pass|w' rdbroker.example.test; echo $? > /tmp/frdp.rc; cp /tmp/frdp.argv /tmp/frdp.argv1; cp /tmp/frdp.args /tmp/frdp.pw; cp /tmp/frdp.user /tmp/frdp.user1 2>/dev/null; [ -e $OTR_KRUN/kiosk.user ] && echo left > /tmp/frdp.user1
  # a very long value (200000 characters, far more than a pipe holds at once) reaches FreeRDP whole, as one line
  connect u "$(head -c 200000 /dev/zero | tr '\0' a)" rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.longpw
  rm -f /tmp/frdp.argv; : > $OTR_EVENTS; connect u $'S3cret\npass' rdbroker.example.test; echo $? >> /tmp/frdp.rc; [ -e /tmp/frdp.argv ] && echo started >> /tmp/frdp.rc
  grep -c "a value with a line break cannot be given to FreeRDP" $OTR_EVENTS >> /tmp/frdp.rc
  # Cancel pressed while connect prepares (kiosk.cancel, or the time limit: kiosk.timeout): 130, FreeRDP not started
  rm -f /tmp/frdp.argv; : > $OTR_KRUN/kiosk.cancel; connect u p rdbroker.example.test; echo $? > /tmp/frdp.cancel; [ -e /tmp/frdp.argv ] && echo started >> /tmp/frdp.cancel
  rm -f $OTR_KRUN/kiosk.cancel; : > $OTR_KRUN/kiosk.timeout; connect u p rdbroker.example.test; echo $? >> /tmp/frdp.cancel; rm -f $OTR_KRUN/kiosk.timeout
  # the camera channel with its options; the bar and the close key; USB_MODE=list without USB_LOCAL: no drives
  HASCAM=1; printf 'RDP_AUTH=ntlm\nCAMERA_H264=on\nCAMERA_HWACCEL=off\nCAMERA_MAX=720p\nSESSION_BAR=on\nSESSION_CLOSE_KEY=ctrl+alt+q\nUSB_MODE=list\n' > $OTR_CONF
  connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.cam; HASCAM=0
  printf 'RDP_AUTH=ntlm\nUSB_MODE=list\nUSB_LOCAL=abcd:0001\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.local
  # the speaker and the microphone: the defaults of PipeWire, named in the events
  : > $OTR_EVENTS; audio_defaults(){ echo "speaker Jabra SPEAK 510 USB, microphone Jabra SPEAK 510 USB"; }; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.snd; cp $OTR_EVENTS /tmp/frdp.sndev
  # /multimon only for monitors that each show their own picture; two at 0,0 (X started them as a clone) are one screen
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF
  xrandr(){ printf '%s\n' "$XRT"; }
  XRT=$'DP-1 connected primary 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+\nHDMI-1 connected 1920x1080+1920+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+'
  connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.mmside
  XRT=$'DP-1 connected primary 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+\nHDMI-1 connected 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+'
  : > $OTR_EVENTS; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.mmclone; cp $OTR_EVENTS /tmp/frdp.mmev
  XRT=$'DP-1 connected primary 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+\nHDMI-1 connected 1920x1080+1920+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+'
  printf 'RDP_AUTH=ntlm\nMULTIMON=off\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.mmoff
  xrandr(){ :; }; cp /tmp/frdp.evkeep $OTR_EVENTS
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.none
  printf 'RDP_AUTH=ntlm\nRDP_GATEWAY=rdg.example.test\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.always
  printf 'RDP_AUTH=ntlm\nRDP_GATEWAY=rdg.example.test:8443\nRDP_GATEWAY_USE=detect\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.detect
  # the probe of the VM counted by a stand-in of tcp_open: none through a gateway, two (5 s apart) without one
  echo 10.9.9.9 > $OTR_KRUN/kiosk.vm; TCPO=$(declare -f tcp_open); tcp_open(){ echo "$*" >> /tmp/frdp.probes; }
  rm -f /tmp/frdp.probes; vm_alive; echo "rc=$? probes=$(cat /tmp/frdp.probes 2>/dev/null | wc -l)" > /tmp/frdp.vm
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; rm -f /tmp/frdp.probes; vm_alive; echo "rc=$? probes=$(cat /tmp/frdp.probes 2>/dev/null | wc -l)" >> /tmp/frdp.vm
  eval "$TCPO"
  # a PC behind port forwarding: FreeRDP gets name:port, and after a drop the VM is asked on that port. The listener
  # takes a free port (0) and says which; the port nobody listens on is another free one
  python3 -c 'import socket,time; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1], flush=True); s.listen(8); time.sleep(30)' > /tmp/frdp.lport & LP=$!
  for i in $(seq 1 25); do [ -s /tmp/frdp.lport ] && break; command sleep 0.2; done
  LPORT=$(cat /tmp/frdp.lport); DPORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
  printf 'RDP_AUTH=ntlm\nSETUP=workgroup\n' > $OTR_CONF; connect u p pc.example.test:$LPORT; cp /tmp/frdp.args /tmp/frdp.port
  for i in $(seq 1 25); do timeout 1 bash -c "exec 3<>/dev/tcp/127.0.0.1/$LPORT" 2>/dev/null && break; command sleep 0.2; done
  echo 127.0.0.1:$LPORT > $OTR_KRUN/kiosk.vm; vm_alive && echo alive > /tmp/frdp.vmport || echo dead > /tmp/frdp.vmport
  echo 127.0.0.1:$DPORT > $OTR_KRUN/kiosk.vm; vm_alive && echo alive >> /tmp/frdp.vmport || echo dead >> /tmp/frdp.vmport
  kill $LP 2>/dev/null; wait $LP 2>/dev/null
  # the scale of the screens to Windows
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; SCALE=200; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.s200
  SCALE=125; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.s125
  SCALE=100; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.s100
  printf 'RDP_AUTH=ntlm\nRDP_EXTRA=/scale-desktop:150\n' > $OTR_CONF; SCALE=200; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.sextra; SCALE=100
  # after the UDP transport stalled (watchdog 3): TCP with auto, still UDP when UDP was asked for
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; touch $OTR_KRUN/kiosk.udpstall; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.stalled
  printf 'RDP_AUTH=ntlm\nTRANSPORT=udp\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.stalledudp
  rm -f $OTR_KRUN/kiosk.udpstall
  # a FreeRDP before 3.34: /multitransport takes no value
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; MTUDP=(); connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.oldmt; MTUDP=(/multitransport:udp)
  cp /tmp/conf.save $OTR_CONF
) < /dev/zero   # a stdin that is not /dev/null: connect must give FreeRDP its own
ok "FreeRDP 3.34: UDP with Soft-Sync asked with /multitransport:udp, never over TCP or through a gateway, never to an older FreeRDP" 'grep -qx "/multitransport:udp" /tmp/frdp.none &&
  grep -qx "/multitransport:udp" /tmp/frdp.detect && grep -qx "/multitransport:udp" /tmp/frdp.stalledudp && ! grep -q "^/multitransport" /tmp/frdp.always &&
  ! grep -q "^/multitransport" /tmp/frdp.stalled && ! grep -q "^/multitransport" /tmp/frdp.oldmt && grep -qx "/network:auto" /tmp/frdp.oldmt &&
  ( kload; frdp_set 0 0 3.34.1 1 1; [ "${MTUDP[*]}" = /multitransport:udp ] && frdp_set 0 0 3.34.1 1 0 && [ ${#MTUDP[@]} = 0 ] && frdp_set 0 0 3.34.1 0 1 && [ ${#MTUDP[@]} = 0 ] )'
# what this FreeRDP can do, from the same build: kept in a file with the inode, size and time of xfreerdp3; another
# build (a new inode) is asked again; NTLM and Kerberos alone in the form of its version (a FreeRDP quirk)
ok "FreeRDP capabilities: NTLM or Kerberos alone as its version wants it, the USB filter with webcams when the camera channel is there" '( kload; frdp_set 1 1 3.16.0 1 0; [ "$NTLMPKG" = "ntlm,!kerberos" ] &&
  [ "$KRBPKG" = "kerberos,!ntlm" ] && [ "$USBFILTER" = ",filter:03#09#0b#e0#01#0e" ] && frdp_set 0 1 3.17.0 1 0 && [ "$NTLMPKG" = none,ntlm ] && [ "$KRBPKG" = none,kerberos ] &&
  [ "$USBFILTER" = ",filter:03#09#0b#e0#01" ] && frdp_set 0 0 "" 0 0 && [ "$NTLMPKG" = "ntlm,!kerberos" ] && [ -z "$USBFILTER" ] )'
ok "FreeRDP capabilities: asked once per build of xfreerdp3, read back from the file, asked again for another build" '( kload; D=$(mktemp -d); FRCAPS_F=$D/caps; printf "#!/bin/sh\ncase \"\$1\" in /help) echo \"/usb:[dbg,][id:<vid>:<pid>#...,][addr:<bus>:<addr>#...,][auto][,filter:<class>] /multitransport[:tcp-only|udp|udp-preferred]\" ;; --version) echo \"This is FreeRDP version 3.34.1 (n/a)\" ;; --buildconfig) echo \"WITH_RDPEUDP=ON\" ;; esac\n" > $D/xfreerdp3; chmod +x $D/xfreerdp3; PATH=$D:$PATH; hash -r; frdp_ask; [ "$FRV $HASUDP $USBFILTER ${MTUDP[*]}" = "3.34.1 1 ,filter:03#09#0b#e0#01 /multitransport:udp" ] &&
  grep -qx MT=1 $FRCAPS_F && FRCAPS="" FRV="" && frdp_caps_read && [ "$FRV" = 3.34.1 ] && cp $D/xfreerdp3 $D/x2 && mv -f $D/x2 $D/xfreerdp3 && hash -r && ! frdp_caps_read; r=$?; rm -rf $D; exit $r )'
# the arguments through the pipe, the password never in argv; a line break refused; Cancel before FreeRDP started
ok "connect: while FreeRDP runs kiosk.user says the user (the password never), gone when it ends (manager)" '[ "$(cat /tmp/frdp.user1)" = u ] && ! grep -q S3cret /tmp/frdp.user1'
ok "connect: FreeRDP gets only /args-from:fd:3 on its command line, the password in the pipe; a line break refused as a wrong password" '[ "$(cat /tmp/frdp.argv1)" = /args-from:fd:3 ] &&
  grep -qxF "/p:S3cret pass|w" /tmp/frdp.pw && grep -qx "/v:rdbroker.example.test" /tmp/frdp.pw && [ "$(tr "\n" " " < /tmp/frdp.rc)" = "0 134 1 " ]'
ok "connect: stopped before FreeRDP starts when Cancel was pressed or the time is up (130)" '[ "$(tr "\n" " " < /tmp/frdp.cancel)" = "130 130 " ]'
ok "connect: the camera channel with its options, the bar and the close key when set; USB_MODE=list drives only with USB_LOCAL" 'grep -qx "/dvc:rdpecam,h264:on,hwaccel:off,maxres:1280x720" /tmp/frdp.cam &&
  grep -qx "/floatbar:sticky:off,default:visible,show:fullscreen" /tmp/frdp.cam && grep -qx "/action-script:$OTR/rdp-action.sh" /tmp/frdp.cam && ! grep -q "^/drive:" /tmp/frdp.cam &&
  grep -qxF "/drive:hotplug,*" /tmp/frdp.local && ! grep -q "^/dvc:rdpecam" /tmp/frdp.local && ! grep -q "^/floatbar" /tmp/frdp.none && ! grep -q "^/action-script" /tmp/frdp.none &&
  grep -qxF "/drive:hotplug,*" /tmp/frdp.none && grep -qx -- "-toggle-fullscreen" /tmp/frdp.none'
ok "connect: the arguments of FreeRDP through a pipe whatever their length (a value of 200000 characters arrives whole), no here-string" '! grep -q "3<<<" $KSH && [ "$(grep -c "^/p:" /tmp/frdp.longpw)" = 1 ] && [ "$(grep "^/p:" /tmp/frdp.longpw | wc -c)" = 200004 ] && [ "$(grep "^/p:" /tmp/frdp.longpw | cut -c4- | tr -d "a\n" | wc -c)" = 0 ]'
ok "connect: speaker and microphone on the default of PipeWire, which a USB headset becomes when plugged in; named in the events" 'grep -qx "/microphone:sys:alsa" /tmp/frdp.snd &&
  grep -qx "/sound:sys:alsa" /tmp/frdp.snd && ! grep -q "dev:" /tmp/frdp.snd && grep -q "sound: speaker Jabra SPEAK 510 USB, microphone Jabra SPEAK 510 USB" /tmp/frdp.sndev &&
  grep -qx "/sound:sys:alsa" /tmp/frdp.none && grep -qx "/microphone:sys:alsa" /tmp/frdp.none'
ok "connect: /multimon for monitors side by side, never for two showing the same picture (a clone), never with MULTIMON=off" 'grep -qx /multimon /tmp/frdp.mmside &&
  ! grep -qx /multimon /tmp/frdp.mmclone && grep -q "2 monitors show the same picture" /tmp/frdp.mmev && ! grep -qx /multimon /tmp/frdp.mmoff && ! grep -qx /multimon /tmp/frdp.none'
ok "after a UDP stall: the next connections over TCP (auto), UDP stays when it is required" 'grep -qx -- "-multitransport" /tmp/frdp.stalled && grep -qx "/network:lan" /tmp/frdp.stalled &&
  grep -qx "/network:auto" /tmp/frdp.stalledudp && ! grep -qx -- "-multitransport" /tmp/frdp.stalledudp'
ok "watchdog 3: a UDP stall is FreeRDP sending for 60 s with nothing back: kept in session-hang.log, then TCP; an idle session is never one" '( kload; rm -f /tmp/sw.ev /tmp/sw.hang $OTR_KRUN/kiosk.udpstall; ev(){ echo "$*" >> /tmp/sw.ev; }; hang_report(){ echo "$1" >> /tmp/sw.hang; }
  cfgv(){ printf -v "$1" %s "$FT"; }; udp_countsv(){ UDP_IN=$FIN; UDP_OUT=$FOUT; }; FT=auto; sleep 60 & fp=$!; trap "kill $fp 2>/dev/null" EXIT
  SSU=1; lui=""; luo=0; lut=0; FIN=100; FOUT=5; sw_udp_stall; [ "$lui" = 100 ] && [ "$luo" = 5 ] && [ $lut -ge $((EPOCHSECONDS - 1)) ] || exit 1
  lut=$((EPOCHSECONDS - 61)); FOUT=24; sw_udp_stall; kill -0 $fp && [ ! -e /tmp/sw.hang ] || exit 1
  FIN=101; sw_udp_stall; [ "$lui" = 101 ] && [ $lut -ge $((EPOCHSECONDS - 1)) ] && kill -0 $fp || exit 1
  lut=$((EPOCHSECONDS - 61)); FOUT=44; sw_udp_stall; wait $fp 2>/dev/null; [ $? = 137 ] && [ "$lui" = "" ] && [ -e $OTR_KRUN/kiosk.udpstall ] && [ "$(cat /tmp/sw.hang)" = $fp ] && grep -q "received nothing over UDP for 6[1-2] s while it sent 20 datagrams, killed: TCP until the device restarts" /tmp/sw.ev || exit 1
  rm -f $OTR_KRUN/kiosk.udpstall; FT=udp; sleep 60 & fp=$!; trap "kill $fp 2>/dev/null" EXIT; lui=101; luo=0; lut=$((EPOCHSECONDS - 61)); FIN=101; FOUT=50; sw_udp_stall; wait $fp 2>/dev/null; [ $? = 137 ] && [ ! -e $OTR_KRUN/kiosk.udpstall ] || exit 1
  SSU=0; lui=5; sw_udp_stall; [ -z "$lui" ] )'
ok "watchdog 3: the UDP counters are read from the kernel (udp_countsv)" '( kload; udp_countsv && [[ $UDP_IN =~ ^[0-9]+$ && $UDP_OUT =~ ^[0-9]+$ ]] )'
ok "watchdog 4: the clock changed (daylight saving time): the session is opened again once a minute at most, so Windows shows the new time" '( kload; rm -f /tmp/sw.ev; ev(){ echo "$*" >> /tmp/sw.ev; }; date(){ if [ "$1" = +%z ]; then echo "$TZNOW"; echo x >> /tmp/sw.date; else command date "$@"; fi; }
  U=frank; s3=1; tzo=+0100; sleep 60 & fp=$!; trap "kill $fp 2>/dev/null" EXIT; TZNOW=+0200; rm -f /tmp/sw.date
  tzt=$EPOCHSECONDS; sw_clock && [ ! -e /tmp/sw.date ] && kill -0 $fp || exit 1
  tzt=$((EPOCHSECONDS - 61)); TZNOW=+0100; sw_clock && [ "$(wc -l < /tmp/sw.date)" = 1 ] && [ $tzt -ge $((EPOCHSECONDS - 1)) ] && kill -0 $fp || exit 1
  tzt=$((EPOCHSECONDS - 61)); TZNOW=+0200; sw_clock; r=$?; wait $fp 2>/dev/null; w=$?; [ $r = 1 ] && [ $w = 137 ] && [ $tzo = +0200 ] && grep -q "the time changed (+0100 to +0200, daylight saving time), opened again so Windows shows the new time" /tmp/sw.ev )'
ok "watchdog 4: the session starts with the UTC offset of the moment and the time of the check" 'sed -n "/^session_watch(){/,/^}/p" $KSH | grep -qF "tzo=\$(date +%z); tzt=\$EPOCHSECONDS"'
ok "camera channel: the options h264, hwaccel and maxres from CAMERA_H264, CAMERA_HWACCEL and CAMERA_MAX (off, on, auto by default)" 'grep -qx "/dvc:rdpecam,h264:on,hwaccel:off,maxres:1280x720" /tmp/frdp.cam &&
  grep -qx "CAMERA_H264=off" $OTR/defaults.conf && grep -qx "CAMERA_HWACCEL=on" $OTR/defaults.conf && grep -qx "CAMERA_MAX=auto" $OTR/defaults.conf'
ok "connect without a gateway: no /gateway, /network:auto (UDP)" '! grep -q "^/gateway" /tmp/frdp.none && grep -qx "/network:auto" /tmp/frdp.none && ! grep -qx -- "-multitransport" /tmp/frdp.none'
ok "connect with RDP_GATEWAY: through it, same credentials, no UDP offered" 'grep -qx "/gateway:g:rdg.example.test,type:auto,usage-method:direct" /tmp/frdp.always &&
  grep -qx -- "-multitransport" /tmp/frdp.always && [ "$(grep -cx "/network:auto" /tmp/frdp.always)" = 1 ] && grep -qx "/v:rdbroker.example.test" /tmp/frdp.always'
ok "connect with RDP_GATEWAY_USE=detect: the gateway only when needed" 'grep -qx "/gateway:g:rdg.example.test:8443,type:auto,usage-method:detect" /tmp/frdp.detect &&
  ! grep -qx -- "-multitransport" /tmp/frdp.detect && grep -qx "/network:auto" /tmp/frdp.detect'
ok "through a gateway the VM is not probed after a drop (no probe at all), without one it is (two probes, answered)" '[ "$(sed -n 1p /tmp/frdp.vm)" = "rc=1 probes=0" ] && [ "$(sed -n 2p /tmp/frdp.vm)" = "rc=0 probes=2" ]'
ok "a PC on another port: FreeRDP gets name:port" 'grep -qx "/v:pc.example.test:$(cat /tmp/frdp.lport)" /tmp/frdp.port'
ok "after a drop the VM is asked on the port of the session, not on 3389" '[ "$(cat /tmp/frdp.vmport | tr "\n" " ")" = "alive dead " ]'
ok "scale 200: Windows gets desktop scale 200 and device scale 180" 'grep -qx "/scale-desktop:200" /tmp/frdp.s200 && grep -qx "/scale-device:180" /tmp/frdp.s200'
ok "scale 125: desktop scale 125, device scale 100; at 100 no scale option at all" 'grep -qx "/scale-desktop:125" /tmp/frdp.s125 && grep -qx "/scale-device:100" /tmp/frdp.s125 && ! grep -q "^/scale" /tmp/frdp.s100'
ok "a /scale option in RDP_EXTRA wins over the scale of the screens" '! grep -q "^/scale-device" /tmp/frdp.sextra && [ "$(grep -c "^/scale-desktop" /tmp/frdp.sextra)" -le 1 ]'
# the screen of the kiosk with a stand-in xrandr: which mode on which monitor, the scale auto
(
  kload
  ev(){ echo "$*" >> /tmp/disp.ev; }
  xrandr(){ if [ "$1" = --current ]; then printf '%s\n' "$XR"; else echo "$*" >> /tmp/disp.calls; fi; }
  cp $OTR_CONF /tmp/conf.save; rm -f /tmp/disp.*
  XR='Screen 0: minimum 320 x 200, current 3840 x 2160, maximum 16384 x 16384
HDMI-1 connected primary 3840x2160+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   3840x2160     60.00*+  30.00
   2560x1440     59.95
   1920x1080     60.00    50.00
   1920x1080i    60.00
DP-1 disconnected (normal left inverted right x axis y axis)'
  : > $OTR_CONF; xr_scan; display_scale; echo $SCALE > /tmp/disp.auto4k
  printf 'DISPLAY_SCALE=150\n' > $OTR_CONF; display_scale; echo $SCALE > /tmp/disp.s150
  printf 'DISPLAY_RESOLUTION=1920x1080\n' > $OTR_CONF; display_modes; mv /tmp/disp.calls /tmp/disp.fhd
  printf 'DISPLAY_RESOLUTION=1280x1024\n' > $OTR_CONF; display_modes; mv /tmp/disp.calls /tmp/disp.none
  out_modes HDMI-1 > /tmp/disp.modes
  XR='Screen 0: minimum 320 x 200, current 3840 x 1080, maximum 16384 x 16384
HDMI-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 530mm x 300mm
   1920x1080     60.00*+
   1280x720      60.00
DP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 530mm x 300mm
   1920x1080     60.00*+
   1280x720      60.00'
  : > $OTR_CONF; xr_scan; display_scale; echo $SCALE > /tmp/disp.autofhd; printf '%s ' "${XR_OUT[@]}" > /tmp/disp.order
  printf 'DISPLAY_RESOLUTION=1280x720\n' > $OTR_CONF; display_modes; mv /tmp/disp.calls /tmp/disp.two
  # at the start: monitors on their preferred mode = native; one on another mode (a kiosk started again) = other
  display_apply(){ :; }; background(){ :; }; kiosk_state(){ :; }
  DRES=""; look; echo "$DRES" > /tmp/disp.dres1
  XR='Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384
HDMI-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   3840x2160     60.00 +  30.00
   1920x1080     60.00*   50.00'
  DRES=""; look; echo "$DRES" > /tmp/disp.dres2
  cp /tmp/conf.save $OTR_CONF
)
ok "screen at the start: monitors on their preferred mode are native, one on another mode is put back when native is chosen" '[ "$(cat /tmp/disp.dres1)" = native ] && [ "$(cat /tmp/disp.dres2)" = other ]'
ok "screen auto: 200 on a monitor 3840 pixels wide, 100 on two Full HD side by side; a chosen scale as it is" '[ "$(cat /tmp/disp.auto4k)" = 200 ] && [ "$(cat /tmp/disp.autofhd)" = 100 ] && [ "$(cat /tmp/disp.s150)" = 150 ]'
ok "screen: a resolution the monitor offers is set on it; out_modes lists its modes" 'grep -qx -- "--output HDMI-1 --mode 1920x1080" /tmp/disp.fhd && [ "$(head -3 /tmp/disp.modes | paste -sd" ")" = "3840x2160 2560x1440 1920x1080" ]'
ok "screen: a monitor without the resolution keeps its own, and the event log says so" 'grep -qx -- "--output HDMI-1 --auto" /tmp/disp.none && grep -q "HDMI-1 has no 1280x1024 mode" /tmp/disp.ev'
ok "screen: monitors from left to right; side by side they stay side by side, in the same order" '[ "$(cat /tmp/disp.order)" = "DP-1 HDMI-1 " ] &&
  grep -qx -- "--output DP-1 --mode 1280x720" /tmp/disp.two && grep -qx -- "--output HDMI-1 --right-of DP-1" /tmp/disp.two'
# the bits per colour on the cable (a monitor behind a DisplayPort to HDMI adapter is black at 16): what xrandr
# --prop says of amdgpu, a monitor already at 8, one not connected, a driver without the setting, an Intel range up to 10
(
  kload
  ev(){ echo "$*" >> /tmp/bpc.ev; }
  xrandr(){ if [ "$1 $2" = "--current --prop" ]; then printf "$XP"; else echo "$*" >> /tmp/bpc.calls; fi; }
  cp $OTR_CONF /tmp/conf.save; rm -f /tmp/bpc.*
  XP='Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384
DisplayPort-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
\tEDID: \n\t\t00ffffffffffff00\n\tmax bpc: 16 \n\t\trange: (8, 16)\n\tunderscan hborder: 0 \n\t\trange: (0, 128)
   1920x1080     60.00*+
HDMI-A-0 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 527mm x 296mm
\tmax bpc: 8 \n\t\trange: (8, 16)
   1920x1080     60.00*+
DisplayPort-0 disconnected (normal left inverted right x axis y axis)
\tmax bpc: 16 \n\t\trange: (8, 16)
VGA-1 connected 1024x768+0+0 (normal left inverted right x axis y axis) 0mm x 0mm
\tlink-status: Good \n\t\tsupported: Good, Bad\n\tunderscan vborder: 0 \n\t\trange: (0, 128)
DP-2 connected 2560x1440+0+0 (normal left inverted right x axis y axis) 0mm x 0mm
\tmax bpc: 6 \n\t\trange: (6, 10)
'
  : > $OTR_CONF; display_bpc; [ -f /tmp/bpc.calls ] && mv /tmp/bpc.calls /tmp/bpc.def
  printf 'DISPLAY_MAX_BPC=8\n' > $OTR_CONF; display_bpc; mv /tmp/bpc.calls /tmp/bpc.8
  printf 'DISPLAY_MAX_BPC=12\n' > $OTR_CONF; display_bpc; mv /tmp/bpc.calls /tmp/bpc.12
  printf 'DISPLAY_MAX_BPC=99; reboot\n' > $OTR_CONF; display_bpc; [ -f /tmp/bpc.calls ] && mv /tmp/bpc.calls /tmp/bpc.bad
  # a change of the setting applies again before the next form; the same settings do nothing more
  XR='DisplayPort-1 connected primary 1920x1080+0+0 (normal) 527mm x 296mm
   1920x1080     60.00*+'
  display_bpc(){ echo bpc >> /tmp/bpc.apply; }; DRES=native; DISP=""
  : > $OTR_CONF; display_apply; display_apply; printf 'DISPLAY_MAX_BPC=10\n' > $OTR_CONF; display_apply
  cp /tmp/conf.save $OTR_CONF
)
ok "bits per colour: by default nothing is touched (a change blacks the monitor out at every start), garbage neither" '[ ! -f /tmp/bpc.def ] && [ ! -f /tmp/bpc.bad ]'
ok "bits per colour: 8 when asked on a monitor at 16, none on one already at 8, not connected or without the setting" '[ "$(cat /tmp/bpc.8)" = "--output DisplayPort-1 --set max bpc 8
--output DP-2 --set max bpc 8" ] && grep -qx "screen DisplayPort-1: 8 bits per colour (was 16)" /tmp/bpc.ev'
ok "bits per colour: within what the driver allows (12 on a range up to 10 = 10)" 'grep -qx -- "--output DP-2 --set max bpc 10" /tmp/bpc.12 && grep -qx -- "--output DisplayPort-1 --set max bpc 12" /tmp/bpc.12'
ok "bits per colour: set again when the setting changes, not at every form; also when a monitor comes back" '[ "$(wc -l < /tmp/bpc.apply)" = 2 ] && grep -q "display_modes; display_layout; display_bpc;" $OTR/lib/kiosk-x.sh'
ok "bits per colour: auto by default, one of auto 8 10 12 16 in the schema, on the settings screen and in the manager texts" 'grep -qx "DISPLAY_MAX_BPC=auto" $OTR/defaults.conf &&
  grep -qE "^DISPLAY_MAX_BPC +choice auto 8 10 12 16$" $OTR/settings.schema && grep -q "spec_fld DISPLAY_MAX_BPC choice" $OTR/lib/kiosk-settings.sh &&
  ( for f in /src/translations/*.txt; do grep -q "^Label_DISPLAY_MAX_BPC = " $f && grep -q "^H_BPC = " $f || exit 1; done )'
rm -f /tmp/bpc.* /tmp/conf.save
# the screens by number: the order of the connectors, the order chosen and the main screen in one call of xrandr;
# back to automatic once; a monitor without a picture left out of the row; the Screens button and its page
(
  kload
  ev(){ echo "$*" >> /tmp/lay.ev; }
  xrandr(){ if [ "$1" = --current ]; then printf '%s\n' "$XR"; else echo "$*" >> /tmp/lay.calls; fi; }
  cp $OTR_CONF /tmp/conf.save; rm -f /tmp/lay.*
  XR='Screen 0: minimum 320 x 200, current 4480 x 1080, maximum 16384 x 16384
DisplayPort-0 connected 1920x1080+2560+0 (normal left inverted right x axis y axis) 530mm x 300mm
   1920x1080     60.00*+
HDMI-A-0 disconnected (normal left inverted right x axis y axis)
DisplayPort-1 connected primary 2560x1440+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   2560x1440     59.95*+
VGA-0 connected (normal left inverted right x axis y axis)
   1024x768      60.00 +'
  xr_conn > /tmp/lay.conn
  DLAY=""; : > $OTR_CONF; display_layout; [ -f /tmp/lay.calls ] && echo called > /tmp/lay.none
  printf 'DISPLAY_ORDER=2,1\nDISPLAY_PRIMARY=1\n' > $OTR_CONF; display_layout; mv /tmp/lay.calls /tmp/lay.21
  printf 'DISPLAY_ORDER=3,1\nDISPLAY_PRIMARY=9\n' > $OTR_CONF; display_layout; mv /tmp/lay.calls /tmp/lay.dark
  : > $OTR_CONF; display_layout; mv /tmp/lay.calls /tmp/lay.back; display_layout; [ -f /tmp/lay.calls ] && echo called > /tmp/lay.again
  printf 'SCREENS_BUTTON=on\n' > $OTR_CONF; cfg_load 2>/dev/null; screens_offered && echo yes > /tmp/lay.btn
  printf 'SCREENS_BUTTON=off\n' > $OTR_CONF; cfg_load 2>/dev/null; screens_offered || echo no > /tmp/lay.btnoff
  # the folder sets the order: the names of its keys (never the values, the files stay root's) tell the kiosk
  printf 'SCREENS_BUTTON=on\n' > $OTR_CONF; cfg_load 2>/dev/null; mkdir -p /tmp/lay.cbak; mv $OTR_LIB/central-* /tmp/lay.cbak/ 2>/dev/null
  printf '\xEF\xBB\xBFDISPLAY_ORDER = 2,1\r\nWIFI_PSK=secret-psk\r\n' > $OTR_LIB/central-host.conf; chmod 600 $OTR_LIB/central-host.conf
  central_keys_write; screens_offered || echo no > /tmp/lay.btncentral
  { stat -c %a $OTR_LIB/central-keys; runuser -u kiosk -- cat $OTR_LIB/central-keys; } > /tmp/lay.keys 2>&1
  rm -f $OTR_LIB/central-host.conf; central_keys_write; screens_offered && echo yes > /tmp/lay.btnfree
  rm -f $OTR_LIB/central-keys; mv /tmp/lay.cbak/* $OTR_LIB/ 2>/dev/null; rmdir /tmp/lay.cbak
  screen_orders "" 123 | paste -sd" " > /tmp/lay.orders
  cp /tmp/conf.save $OTR_CONF
)
ok "screens: numbered by connector (connected ones only), with their place when they show a picture" '[ "$(cat /tmp/lay.conn)" = "DisplayPort-0 2560 0 1920 1080
DisplayPort-1 0 0 2560 1440
VGA-0" ]'
ok "screens: nothing set = xrandr untouched; 2,1 with main 1 = one call, screen 2 on the left, screen 1 primary" '[ ! -f /tmp/lay.none ] &&
  [ "$(cat /tmp/lay.21)" = "--output DisplayPort-1 --pos 0x0 --output DisplayPort-0 --right-of DisplayPort-1 --output DisplayPort-0 --primary" ]'
ok "screens: one without a picture stays out of the row, a main screen not connected = none; back to automatic laid out once as X does" '[ "$(cat /tmp/lay.dark)" = "--output DisplayPort-0 --pos 0x0 --output DisplayPort-1 --right-of DisplayPort-0 --noprimary" ] &&
  [ "$(cat /tmp/lay.back)" = "--output DisplayPort-0 --pos 0x0 --output DisplayPort-1 --right-of DisplayPort-0 --noprimary" ] && [ ! -f /tmp/lay.again ]'
ok "screens: the button with two monitors or more while SCREENS_BUTTON is on; every order of three screens" '[ "$(cat /tmp/lay.btn)" = yes ] && [ "$(cat /tmp/lay.btnoff)" = no ] && [ "$(cat /tmp/lay.orders)" = "1,2,3 1,3,2 2,1,3 2,3,1 3,1,2 3,2,1" ]'
ok "screens: no button when the management folder sets the order, read by the kiosk from the names of the central keys (readable by all, never a value), the button back when the folder no longer sets it" '[ "$(cat /tmp/lay.btncentral)" = no ] && [ "$(cat /tmp/lay.btnfree)" = yes ] &&
  [ "$(cat /tmp/lay.keys)" = "644
DISPLAY_ORDER
WIFI_PSK" ]'
ok "screens: in the schema, the defaults, the settings page, the sign-in screen (code 9) and the texts of every language" 'grep -qE "^DISPLAY_PRIMARY +choice auto 1 2 3 4 5 6 7 8$" $OTR/settings.schema &&
  grep -qE "^DISPLAY_ORDER +order\? BAD_ORDER$" $OTR/settings.schema && grep -qx "SCREENS_BUTTON=on" $OTR/defaults.conf && grep -q "spec_fld DISPLAY_ORDER choice" $OTR/lib/kiosk-settings.sh &&
  grep -q "rc -eq 9 ] && { screens_page" $OTR/kiosk.sh &&
  ( for f in /src/translations/*.txt; do for k in SCREENS SCREENS_TEXT AUTOMATIC BAD_ORDER Label_DISPLAY_PRIMARY Label_DISPLAY_ORDER Label_SCREENS_BUTTON Help_SCREENS_BUTTON; do grep -q "^$k = " $f ||
  { echo "$f $k"; exit 1; }; done; done )'
rm -f /tmp/lay.* /tmp/conf.save
# xr_scan, read by the shell: the order, the monitors without a picture, the widest, side by side, apart. X
# starts monitors as a clone (all at 0,0) when one has no preferred mode that fits: one picture, not one desktop each
xrs(){ ( kload; XRCSET=1; XRC=$(printf "%s\n" "$@"); xr_scan; echo "${XR_OUT[*]}|${XR_DARK[*]}|$XR_MAXW|$XR_SIDE|$XR_APART" ); }
ok "screen: xr_scan gives the monitors from left to right, the dark ones, the widest; side by side, stacked, or a clone" '[ "$(xrs "A connected 1280x1024+1920+0 (normal) 0mm x 0mm" "   1280x1024 60.00*+" "B connected primary 1920x1080+0+0 (normal) 0mm x 0mm" "C connected (normal left inverted right x axis y axis)" "D disconnected (normal)")" = "B C A|C|1920|1|1" ] &&
  [ "$(xrs "A connected 1920x1080+0+0 (normal)" "B connected primary 1920x1080+0+0 (normal)")" = "A B||1920|0|0" ] &&
  [ "$(xrs "A connected 1920x1080+0+0 (normal)" "B connected 1920x1080+0+1080 (normal)")" = "A B||1920|0|1" ] && [ "$(xrs "A connected primary 3840x2160+0+0 (normal)")" = "A||3840|0|0" ] &&
  [ "$(xrs "Screen 0: minimum 8 x 8")" = "||0|0|0" ]'
ok "ui.py: every size goes through the scale of the screens (no fixed pixels left)" '! grep -nE "set_size_request\([0-9]|[^_]spacing=[0-9]|margin=[0-9]|set_margin_[a-z]+\([0-9]|set_spacing\([0-9]" $OTR/ui.py &&
  ! grep -nE "^[[:space:]]*dp *=|[^.a-z_]dp *= " $OTR/ui.py && python3 -m py_compile $OTR/ui.py'
ok "ui.py: the address under the name of the device follows the network (the form is often up before DHCP answers)" 'grep -q "^ *di_host = (A.info or .\{0,2\}).split(" $OTR/ui.py &&
  sed -n "/^ *def net_tick(/,/return True/p" $OTR/ui.py | grep -q "if di: di.set_text(di_host + " && grep -q "^ *if di:$" $OTR/ui.py &&
  grep -q -- "--info=\"\$HOSTN\${IPNOW:+  ·  \$IPNOW}\"" $OTR/kiosk.sh'
BRD=$(mktemp -d); mkdir -p $BRD/bin $BRD/home
for c in chromium firefox-esr; do printf '#!/bin/sh\n{ echo "$*"; echo "GDK_SCALE=${GDK_SCALE:-} GDK_DPI_SCALE=${GDK_DPI_SCALE:-}"; } > %s/$(basename $0).out\n' $BRD > $BRD/bin/$c; chmod +x $BRD/bin/$c; done
brs(){ rm -f $BRD/*.out; cp $OTR_CONF /tmp/conf.br; printf 'WEB_BUTTON=app\nWEB_URL=https://app.example.test/\nBROWSER=%s\n' "$1" > $OTR_CONF; ( PATH=$BRD/bin:$PATH HOME=$BRD/home OTR_UI_SCALE=$2 GDK_SCALE=2 GDK_DPI_SCALE=2 $OTR/browser.sh >/dev/null 2>&1 ); cp /tmp/conf.br $OTR_CONF; }
brs chromium 150; cp $BRD/chromium.out $BRD/ch150; brs chromium 100; cp $BRD/chromium.out $BRD/ch100; brs firefox 150; cp $BRD/firefox-esr.out $BRD/ff150.out; cp $BRD/home/.config/otr-web-ff/user.js $BRD/ff150.js; brs firefox 100; cp $BRD/home/.config/otr-web-ff/user.js $BRD/ff100.js
ok "browser.sh: the scale of the screens to Chromium (option) and Firefox (profile), not the GTK scale of the kiosk on top" 'grep -q -- "--force-device-scale-factor=1.50" $BRD/ch150 &&
  grep -q "GDK_SCALE= GDK_DPI_SCALE=$" $BRD/ch150 && ! grep -q -- "--force-device-scale-factor" $BRD/ch100 && ! grep -q -- "--force-device-scale-factor" $BRD/ff150.out &&
  grep -qx "user_pref(\"layout.css.devPixelsPerPx\", \"1.50\");" $BRD/ff150.js && grep -qx "user_pref(\"layout.css.devPixelsPerPx\", \"-1.0\");" $BRD/ff100.js &&
  [ "$(grep -c devPixelsPerPx $BRD/ff100.js)" = 1 ]'
rm -rf $BRD
rm -f /tmp/disp.* /tmp/conf.save
rm -f /tmp/frdp.* /tmp/conf.save $OTR_KRUN/kiosk.vm

# --- VPN (vpn.sh): validation, the DNS of the tunnel in front of resolv.conf and back, the OpenVPN profile and password
WGK=xZdCoEDtS1ifk4PSADylZOMj2EMm3Ik7bFRPoRxrxAo=
ok "VPN: WireGuard settings accepted, wg and ovpn as aliases" 'check x "$(printf "VPN=WG\nVPN_SERVER=vpn.example.com\nVPN_SERVER_KEY=%s\nVPN_ADDRESS=10.8.0.15/24\nVPN_ROUTES=192.168.0.0/23, 10.1.0.0/16\nVPN_DNS=192.168.1.10" $WGK)" &&
  printf "VPN=WG\nVPN_ROUTES=192.168.0.0/23, 10.1.0.0/16\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=wireguard" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN_ROUTES=192.168.0.0/23 10.1.0.0/16" && printf "VPN=ovpn\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=openvpn"'
ok "VPN: anything else is off" 'printf "VPN=yes\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=off"'
ok "VPN: a bad server, key, address, route or DNS is refused" '! check x "VPN_SERVER=vpn example" && ! check x "VPN_SERVER=vpn.example.com:0" && ! check x "VPN_SERVER_KEY=abc=" &&
  ! check x "VPN_SERVER_KEY=${WGK%??}B=" && ! check x "VPN_ADDRESS=10.8.0.15" && ! check x "VPN_ADDRESS=10.8.0.15/33" && ! check x "VPN_ROUTES=192.168.0.0" && ! check x "VPN_DNS=dc1"'
ok "VPN: WireGuard without its settings is no error (the address comes per device)" 'check x "VPN=wireguard"'
(
  RUN=/tmp/vpnrun; RES=/tmp/vpnres; OURS='# OpenThinRDP VPN (vpn.sh)'; DOM=example.test; mkdir -p $RUN
  eval "$(xsed -n '/^res_write(){/,/^}/p; /^dns_on(){/,/^}/p; /^dns_off(){/,/^}/p' $OTR/vpn.sh)"
  printf 'search lan\nnameserver 192.0.2.1\nnameserver 192.0.2.2\n' > $RES; cp $RES /tmp/vpnres.orig
  dns_on 10.8.0.1 192.0.2.2; cp $RES /tmp/vpnres.on; cp $RUN/resolv.before /tmp/vpnres.before1
  dns_on 10.8.0.1 192.0.2.2; cmp -s $RES /tmp/vpnres.on && cmp -s $RUN/resolv.before /tmp/vpnres.before1 && echo same > /tmp/vpnres.again
  dns_off; cp $RES /tmp/vpnres.off
  printf 'nameserver 192.0.2.1\n' > $RES; dns_on 10.8.0.1; printf 'nameserver 198.51.100.1\n' > $RES; dns_on 10.8.0.1; cp $RES /tmp/vpnres.dhcp; dns_off; cp $RES /tmp/vpnres.dhcpoff
  dns_on; cp $RES /tmp/vpnres.none
)
ok "VPN DNS: the tunnel's first, the earlier ones after (no duplicate), the domain before the local search" '[ "$(grep ^nameserver /tmp/vpnres.on | tr "\n" " ")" = "nameserver 10.8.0.1 nameserver 192.0.2.2 nameserver 192.0.2.1 " ] &&
  grep -qx "search example.test lan" /tmp/vpnres.on && head -1 /tmp/vpnres.on | grep -qx "# OpenThinRDP VPN (vpn.sh)"'
ok "VPN DNS: applied again, nothing changes and the saved file stays the original" '[ -f /tmp/vpnres.again ]'
ok "VPN DNS: the tunnel down, resolv.conf exactly as before" 'cmp -s /tmp/vpnres.off /tmp/vpnres.orig'
ok "VPN DNS: DHCP rewrote it: the new servers after the tunnel's, and back to them at the end" 'grep -qx "nameserver 198.51.100.1" /tmp/vpnres.dhcp &&
  [ "$(grep -m1 ^nameserver /tmp/vpnres.dhcp)" = "nameserver 10.8.0.1" ] && [ "$(cat /tmp/vpnres.dhcpoff)" = "nameserver 198.51.100.1" ]'
ok "VPN DNS: no DNS of the tunnel, resolv.conf untouched" '[ "$(cat /tmp/vpnres.none)" = "nameserver 198.51.100.1" ]'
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
# the real vpn.sh with a fake wg and ip (they log what they are told): the pre-shared key goes into the tunnel when
# there is one, /dev/null (none) when not, and the status follows
WGB=$(mktemp -d); WGL=$WGB/wg.set
printf '#!/bin/sh\ncase "$1" in genkey) echo privatekey ;; pubkey) cat >/dev/null; echo publickey ;; set) echo "$*" >> %s ;; show) echo "publickey 1700000000" ;; esac\n' "$WGL" > $WGB/wg
printf '#!/bin/sh\nif [ "$1 $2" = "link show" ]; then [ -e %s/up ]; exit; fi\n[ "$1 $2" = "link add" ] && touch %s/up\nexit 0\n' $WGB $WGB > $WGB/ip
chmod +x $WGB/wg $WGB/ip
printf 'VPN=wireguard\nVPN_SERVER=192.0.2.10\nVPN_SERVER_KEY=%s\nVPN_ADDRESS=10.8.0.15/24\nVPN_ROUTES=10.1.0.0/16\n' "$WGK" >> $OTR_CONF
wgrun(){ PATH=$WGB:$PATH $OTR/vpn.sh "$@"; }
wgrun apply >/dev/null; wg_none=$(tail -1 $WGL); wg_st1=$(wgrun status)
printf '%s\r\n' "$WGK" | wgrun psk >/dev/null; wg_psk=$(tail -1 $WGL); wg_st2=$(wgrun status)
printf '\n' | wgrun psk >/dev/null; wg_gone=$(tail -1 $WGL); wg_st3=$(wgrun status)
sed -i "/^VPN/d" $OTR_CONF; rm -rf $WGB /run/openthinrdp/vpn/wg.*
ok "VPN WireGuard key: used in the tunnel when there is one (/dev/null takes it away), and the status says post-quantum or classic" '[[ $wg_none == *"preshared-key /dev/null "* ]] &&
  [[ $wg_st1 == *"classic key exchange"* ]] && [[ $wg_psk == *"preshared-key $OTR_ETC/vpn/wg.psk "* ]] && [[ $wg_st2 == *"post-quantum (pre-shared key)"* ]] &&
  [[ $wg_gone == *"preshared-key /dev/null "* ]] && [[ $wg_st3 == *"classic key exchange"* ]]'
# full tunnel with no default route (the network is not there yet): no route halves into the tunnel, the tunnel stays down, and it
# is made when the check finds a way out
WGB=$(mktemp -d); IPL=$WGB/ip.log
printf '#!/bin/sh\ncase "$1" in genkey) echo privatekey ;; pubkey) cat >/dev/null; echo publickey ;; show) echo "publickey 0" ;; esac\nexit 0\n' > $WGB/wg
printf '#!/bin/sh\necho "$*" >> %s\ncase "$1 $2" in "link show") [ -e %s/up ]; exit ;; "link add") touch %s/up ;; "link del") rm -f %s/up ;; "-4 route") [ -e %s/gw ] && echo "default via 192.0.2.1 dev eth9 proto dhcp" ;; esac\nexit 0\n' $IPL $WGB $WGB $WGB $WGB > $WGB/ip
chmod +x $WGB/wg $WGB/ip
printf 'VPN=wireguard\nVPN_SERVER=192.0.2.10\nVPN_SERVER_KEY=%s\nVPN_ADDRESS=10.8.0.15/24\n' "$WGK" >> $OTR_CONF
wgrun apply >/dev/null; nogw_halves=$(grep -c "0.0.0.0/1\|128.0.0.0/1" $IPL); nogw_st=$(wgrun status); nogw_up=$([ -e $WGB/up ] && echo up || echo down); nogw_add=$(grep -c "^link add" $IPL)
touch $WGB/gw; : > $IPL; wgrun check >/dev/null
gw_host=$(grep -c "^route replace 192.0.2.10/32 via 192.0.2.1 dev eth9$" $IPL); gw_halves=$(grep -c "^route replace \(0.0.0.0\|128.0.0.0\)/1 dev otr-wg$" $IPL)
# the route to the server is gone (the cable came out, the Wi-Fi took over): the silent tunnel makes it again at the next check
: > $IPL; wgrun check >/dev/null; gw_again=$(grep -c "^route replace 192.0.2.10/32 via 192.0.2.1 dev eth9$" $IPL)
sed -i "/^VPN/d" $OTR_CONF; rm -rf $WGB /run/openthinrdp/vpn/wg.* /run/openthinrdp/vpn/state
ok "VPN WireGuard full tunnel: no default route = no route into the tunnel and the tunnel down; with one the server route and the two halves are made" '[ "$nogw_halves" = 0 ] && [ "$nogw_up" = down ] && [[ $nogw_st == *"waiting for the network"* ]] &&
  [ "$gw_host" = 1 ] && [ "$gw_halves" = 2 ] && [ "$nogw_add" = 0 ]'
ok "VPN WireGuard full tunnel: the route to the server is made again when it is gone and the handshake is silent" '[ "$gw_again" = 1 ]'
# Tailscale: the state file for the settings screen is "kind data", readable by the group of the kiosk and not by every account
TSB=$(mktemp -d)
cat > $TSB/tailscale <<'EOT'
#!/bin/sh
[ "$1" = status ] && printf '  "BackendState": "NeedsLogin",\n  "AuthURL": "https://login.example/a/abc123",\n'
exit 0
EOT
chmod +x $TSB/tailscale
echo VPN=tailscale >> $OTR_CONF
ts_st=$(PATH=$TSB:$PATH $OTR/vpn.sh status); PATH=$TSB:$PATH $OTR/vpn.sh apply >/dev/null 2>&1
ts_file=$(cat /run/openthinrdp-tailscale); ts_mode=$(stat -c "%a %G" /run/openthinrdp-tailscale)
sed -i "/^VPN/d" $OTR_CONF; rm -rf $TSB /run/openthinrdp-tailscale
ok "VPN Tailscale: the state file is a kind and its data (the screen words it), mode 640 for the group of the kiosk; the report line is the same in English" '[ "$ts_file" = "signin https://login.example/a/abc123" ] && [ "$ts_mode" = "640 kiosk" ] &&
  [ "$ts_st" = "tailscale: sign in at https://login.example/a/abc123" ]'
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

# --- 802.1X on the cable (dot1x.sh) and Wi-Fi Enterprise (lib/eap.sh): validation, the configurations wpa_supplicant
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
run(){ pgrep -f "dot1x.sh run $u\$" >/dev/null; }
case "$1" in
  is-active) [ -n "$u" ] && run ;;
  start) [ -n "$u" ] && { run || { setsid /opt/openthinrdp/dot1x.sh run "$u" >> /tmp/d1x-run.log 2>&1 < /dev/null & }; } ;;
  stop) [ -n "$u" ] && { pkill -f "dot1x.sh run $u\$"; touch /tmp/wpa.stop; sleep 0.5; } ;;
  list-units) pgrep -af "dot1x.sh run" | awk '{print "openthinrdp-dot1x@" $NF ".service"}' | sort -u ;;
  *) exit 1 ;;
esac
STUB
chmod 755 /usr/local/sbin/wpa_supplicant /usr/local/sbin/wpa_cli /usr/local/sbin/systemctl
export OTR_DOT1X_SYS=/tmp/sys OTR_DOT1X_NOAUTH=2 OTR_DOT1X_WAIT=10 OTR_DOT1X_HOLD=600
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
ok "Wi-Fi key from a passphrase: the same as wpa_passphrase's (names and passphrases with accents, spaces, quotes, 63 bytes)" '( for c in "${PSKCASES[@]}"; do
  [ "$(LC_ALL=C.UTF-8 otr_wifi_psk "${c%%|*}" "${c#*|}")" = "$(LC_ALL=C.UTF-8 $WPAREAL "${c%%|*}" "${c#*|}" | sed -n "s/^[[:space:]]*psk=//p")" ] || exit 1; done )'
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
# the settings screen of the device (kiosk.sh: the spec ui.py shows, and what comes back from it)
(
  kload; otr_lang
  NETV=(dhcp static) NETL=(a b) USBV=(all) USBL=(a) ONV=(on off) ONL=(a b) STV=(full errors off) STL=(a b c) TRV=(auto) TRL=(a) WEBV=(none) WEBL=(a) LNV=(en) LNL=(a)
  WSECV=(psk peap tls) WSECL=(a b c) D1XV=(off peap tls) D1XL=("$L_OFF" "$L_D1X_PEAP" "$L_D1X_TLS")
  # shellcheck disable=SC1007   # the empty values are meant: each name is set to nothing
  h= u= br= brf= dom= lbi= tr=auto thr= off= sbar=off ckey= nm=dhcp ip= mask= gw= d1= d2= ntp= wf=on ws= wp= um=all ur= ul= wb=none wu= ku= kr=
  pon= poff= pdays= share= mu= mp= su=on an=on tz= ln=en kb=de KBV=(us de) KBL=(a b) ean= epw= SETV=(domain workgroup) SETL=(a b) kind=domain rem=off wmac= found="pc1|192.168.1.20" conns= vpn=off tss= VPNV=(off tailscale) VPNL=(a b) bro=chromium BROV=(chromium firefox) BROL=(a b)
  wsec=peap d1x=tls d1xs="eth0: authenticated (EAP-TLS)" eid='EXAMPLE\thin' eca=system esn=nps.example.test
  dres=native dsc=auto mm=auto RESV=(native 1920x1080) RESL=("Native (3840x2160)" 1920x1080) SCV=(auto 100 200) SCL=(a b c) MMV=(auto off) MML=(a b)
  settings_spec > /tmp/spec
  settings_read "$(printf 'DOT1X=peap\nEAP_PASSWORD=p w=x\nEAP_IDENTITY=EX\\u\nWIFI_SECURITY=tls\nEAP_SERVER_NAME=a.example b.example\nDISPLAY_RESOLUTION=1920x1080\nDISPLAY_SCALE=150\nMULTIMON=off\n')"
  echo "$d1x|$epw|$eid|$wsec|$esn|$dres|$dsc|$mm" > /tmp/spec.read
  kind=workgroup; settings_spec > /tmp/spec.wg
  # SESSION_THRESHOLD: not on the screen any more (a session is open when its desktop shows), never read back
  thr=keep; settings_read "SESSION_THRESHOLD=30"; echo "$thr" > /tmp/spec.thr
)
ok "settings screen: no SESSION_THRESHOLD on it, nor in what the dialog saves; a value of it in a file is ignored, not checked" '! grep -q SESSION_THRESHOLD /tmp/spec /tmp/spec.wg && [ "$(cat /tmp/spec.thr)" = keep ] &&
  ! sed -n "/^settings_page(){/,/^}/p" $KSH | grep -q SESSION_THRESHOLD && ! grep -q "SESSION_THRESHOLD" $OTR/settings.schema $OTR/defaults.conf &&
  printf "SESSION_THRESHOLD=999\n" > "$T" && $OTR/save-config.sh "$T" --print >/dev/null 2>&1'
ok "settings screen: an 802.1X section with the state, the method, the identity, an empty password field" 'grep -qP "^S\t802.1X$" /tmp/spec &&
  grep -qP "^F\tDOT1X_STATE\tro\t[^\t]+\teth0: authenticated \(EAP-TLS\)\t" /tmp/spec &&
  grep -qP "^F\tDOT1X\tchoice\t[^\t]+\ttls\toff=Off\|peap=PEAP \(user and password\)\|tls=EAP-TLS \(certificate\)\t" /tmp/spec &&
  grep -qP "^F\tEAP_IDENTITY\ttext\tIdentity\tEXAMPLE\\\\thin\t" /tmp/spec && grep -qP "^F\tEAP_PASSWORD\tpassword\t[^\t]+\t\t" /tmp/spec &&
  grep -qP "^F\tWIFI_SECURITY\tchoice\t[^\t]+\tpeap\t" /tmp/spec'
ok "settings screen: the keyboard right after the language, with its value and its list, in both kinds of setup" 'for s in /tmp/spec /tmp/spec.wg; do grep -A1 -P "^F\tLANGUAGE\t" $s | tail -1 | grep -qP "^F\tKEYBOARD\tchoice\t[^\t]+\tde\tus=a\|de=b\t" ||
  echo "no $s"; done | grep -q no; [ $? = 1 ]'
ok "settings screen: what it gives back" '[ "$(cat /tmp/spec.read)" = "peap|p w=x|EX\\u|tls|a.example b.example|1920x1080|150|off" ]'
ok "settings screen: a Screen section with the resolutions, the scale and the monitors, in both kinds of setup" 'grep -qP "^F\tDISPLAY_RESOLUTION\tchoice\t[^\t]+\tnative\tnative=Native \(3840x2160\)\|1920x1080=1920x1080\t" /tmp/spec &&
  grep -qP "^F\tDISPLAY_SCALE\tchoice\t" /tmp/spec && grep -qP "^F\tMULTIMON\tchoice\t" /tmp/spec && grep -qP "^F\tDISPLAY_SCALE\tchoice\t" /tmp/spec.wg'
ok "settings screen in a workgroup: the PC, the password remembered, Wake-on-LAN; no 802.1X, domain or management folder" 'grep -qP "^F\tSETUP\tchoice\t[^\t]+\tworkgroup\t" /tmp/spec.wg &&
  grep -qP "^F\tREMEMBER_PASSWORD\t" /tmp/spec.wg && grep -qP "^F\tWAKE_MAC\t" /tmp/spec.wg && grep -qP "^F\tBROKER\tcombo\t[^\t]+\t[^\t]*\tpc1\|192\.168\.1\.20\t" /tmp/spec.wg &&
  grep -qP "^F\tVPN\tchoice\t" /tmp/spec.wg && ! grep -qP "^F\t(DOT1X|DOMAIN|MGMT_SHARE|BROKER_FALLBACK)\t" /tmp/spec.wg'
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
ok "browser: the certificate authorities of the organization reach the Firefox policy, and the sites stay as written" 'python3 -m json.tool /etc/firefox/policies/policies.json >/dev/null && grep -qF "\"Certificates\": { \"Install\": [\"$OTR_ETC/ca/org-test.crt\"] }" /etc/firefox/policies/policies.json && grep -q "\"Exceptions\": \[\"https://portal.example.test/\*\", \"https://docs.example.test/\*\"\]" /etc/firefox/policies/policies.json'
rm -f "$OTR_ETC/ca/org-test.crt"
ok "browser: Chrome and Edge refused where they do not exist (arm64), with the reason; Firefox is accepted there" 'printf "BROWSER=edge\n" > "$T"; o=$(OTR_ARCH=arm64 LC_ALL=C.UTF-8 $OTR/save-config.sh "$T" 2>&1); r=$?; [ $r != 0 ] && echo "$o" | grep -qF "$(otr_lang; printf %s "$L_BAD_BROWSER_ARCH")" &&
  printf "BROWSER=firefox\n" > "$T" && OTR_ARCH=arm64 $OTR/save-config.sh "$T" >/dev/null 2>&1; k=$?; sed -i "/^BROWSER=/d" $OTR_CONF; [ $k = 0 ]'
sed -i '/^BROWSER=/d; /^WEB_BUTTON=/d; /^WEB_URL=/d; /^WEB_ALLOW=/d' $OTR_CONF; $OTR/browser-policy.sh nostart
# the browsers: one table (lib/browsers.sh) for the installer, the start of a page, the settings page and the check of
# the settings; the schema takes the same names
ok "browsers: one table, the schema takes its names, the settings page and the check of the settings follow it by architecture" '( . $OTR/lib/browsers.sh; [ "$(sed -n "s/^BROWSER  *choice //p" $OTR/settings.schema | tr " " "\n" | cut -d= -f1 | tr "\n" " ")" = "$(bro_names | tr "\n" " ")" ] &&
  [ "$(bro_names arm64 | tr "\n" " ")" = "chromium firefox brave " ] && [ "$(bro chrome pkg)" = google-chrome-stable ] && [ "$(bro brave list)" = brave-browser-release ] &&
  [ -z "$(bro firefox repo)" ] && ! bro nope pkg ) && printf "BROWSER=brave\n" > "$T" && OTR_ARCH=arm64 $OTR/save-config.sh "$T" >/dev/null 2>&1 && sed -i "/^BROWSER=/d" $OTR_CONF &&
  ! grep -rnE "firefox-esr|google-chrome-stable|microsoft-edge-stable|brave-browser\b" $OTR/browser.sh $OTR/browser-install.sh $OTR/lib/kiosk-settings.sh $OTR/save-config.sh'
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

# --- Kerberos: a server's own name instead of an alias shared by two brokers, or an address
cp /etc/hosts /tmp/hosts.keep
printf '%s\n' '10.9.9.1 broker1.example.test broker1' '10.9.9.2 broker2.example.test broker2' \
  '10.9.9.1 rdbroker.example.test' '10.9.9.2 rdbroker.example.test' >> /etc/hosts
ok "Kerberos: shared alias becomes one broker's own name" '[[ $(krb_host rdbroker.example.test) =~ ^broker[12]\.example\.test$ ]]'
ok "Kerberos: both brokers get picked" 'for i in $(seq 1 40); do krb_host rdbroker.example.test; done | sort -u | [ $(wc -l) = 2 ]'
ok "Kerberos: an address becomes its server's name" '[ "$(krb_host 10.9.9.2)" = broker2.example.test ]'
# names from /etc/hosts only: the DNS of the CI runners (Azure) sometimes gives a name to any private address, and the
# test failed now and then
cp /etc/nsswitch.conf /tmp/nsswitch.keep; sed -i 's/^hosts:.*/hosts: files/' /etc/nsswitch.conf
ok "Kerberos: an address with no name stays" '[ "$(krb_host 10.9.9.9)" = 10.9.9.9 ]'
cp /tmp/nsswitch.keep /etc/nsswitch.conf
ok "Kerberos: an unknown name stays" '[ "$(krb_host nowhere.example.test)" = nowhere.example.test ]'
# the broker names stay in /etc/hosts for the kiosk tests that follow; kiosk-tests.sh puts /etc/hosts back at its end
