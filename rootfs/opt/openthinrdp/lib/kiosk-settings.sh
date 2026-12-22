# The settings of the kiosk on its screen: the diagnostics (nothing changed there), the settings dialog with its PIN,
# the keyboard layout of X.
# Part of kiosk.sh (split by what each part does);
# sourced by kiosk.sh only, after its state (the variables at its top) and the other libraries.
# --- diagnostics (no PIN: nothing can be changed here) ------------------------------------------
# What the IT desk asks first on the phone: address, gateway, DNS, can the broker or PC be reached, time, the
# management folder, the last events. Read only, a few seconds at most (3 s per remote desktop host).
diag_port(){ tcp_open "$1" "$2" 3 2>/dev/null && echo "$L_DIAG_OK" || echo "$L_DIAG_FAIL"; }
diag_dialog(){
  local r
  [ "$GREETER" = 1 ] || { ev "diagnostics: not shown, the screens of ui.py cannot open"; return 0; }
  diag_text | ui text --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_TEXT")" --t-close="$L_CLOSE" --button="$L_TEST:20" --button="$L_DIAG_SEND:22"; r=${PIPESTATUS[1]}
  [ "$r" = 20 ] && { selftest_dialog; return; }
  [ "$r" = 22 ] && { diag_send; return; }
  return 0; }
# The whole diagnostics (diag-bundle.sh) for the administrator: in diag\ of the management folder at once (its event
# starts report.sh), or kept on the device when it has none
diag_send(){ local s
  { trap '' PIPE; echo 30; echo "# $L_DIAG_COLLECT"; sudo -n "$OTR/diag-bundle.sh" device >/dev/null 2>&1; echo 100; } 2>/dev/null \
    | ui message --progress --icon=busy --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_COLLECT")"
  cfgv s MGMT_SHARE
  if [ -n "$s" ]; then
    ui message --icon=info --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_SENT")" --button="$L_CLOSE:0" --primary=0 >/dev/null
  else ui message --icon=info --heading="$(plain "$L_DIAG")" --text="$(plain "$L_DIAG_LOCAL")" --button="$L_CLOSE:0" --primary=0 >/dev/null; fi
}
# Hardware test (selftest.sh, as root): the report, and on request a hardware report on GitHub, filled in and
# opened in the browser; the person sends it with their own GitHub account, nothing leaves the device by itself.
selftest_dialog(){
  local f=/run/openthinrdp-selftest.md rc v="" p=""; local -a q
  { trap '' PIPE; echo 20; echo "# $L_TEST_RUN"; sudo -n "$OTR/selftest.sh" --save >/dev/null 2>&1; echo 100; } 2>/dev/null \
    | ui message --progress --icon=busy --heading="$(plain "$L_TEST")" --text="$(plain "$L_TEST_RUN")"
  [ -s $f ] || return 0
  ui text --heading="$(plain "$L_TEST")" --text="$(plain "$L_TEST_TEXT")" --t-close="$L_CLOSE" --button="$L_TEST_SEND:21" < $f; rc=$?
  [ "$rc" = 21 ] || return 0
  { read -r v < /sys/class/dmi/id/sys_vendor; read -r p < /sys/class/dmi/id/product_name; } 2>/dev/null
  # the title and the first 2000 bytes of the report for the address (a longer address may be refused by GitHub and the
  # report would arrive empty), both by one Python; the cut is at the end of a line and said in the text itself; a
  # character cut in two is replaced, not an error that left the report out. The whole report stays in $OTR_LOG/selftest.md
  mapfile -t q < <(python3 - "$f" "Hardware report: $v $p" <<'PY' 2>/dev/null
import sys, urllib.parse
b = open(sys.argv[1], 'rb').read().decode('utf-8', 'replace')
if len(b.encode()) > 2000:
    # the title line, then every problem line (FAIL, WARN: they sit at the end of the report), then the rest
    ls = b.split('\n'); pr = [l for l in ls[1:] if l.startswith('- `FAIL`') or l.startswith('- `WARN`')]
    b = '\n'.join([ls[0]] + pr + [l for l in ls[1:] if l not in pr])
    b = b.encode()[:2000].decode('utf-8', 'ignore').rsplit('\n', 1)[0] + '\n\n(report cut here: the first part only)\n'
print(urllib.parse.quote(sys.argv[2].strip())); print(urllib.parse.quote(b))
PY
)
  # something to fix (a problem, firmware missing): an issue; all well: a new post in Show and tell of the
  # Discussions, so the issues keep the faults
  if grep -qE '^- `FAIL`|^- `WARN` \*\*Missing firmware\*\*' $f; then
    ev "hardware report opened on GitHub to be sent (issue)"
    "$OTR/browser.sh" kiosk "https://github.com/OpenThinRdp/openthinrdp/issues/new?labels=hardware-report&title=${q[0]-}&body=${q[1]-}"
  else
    ev "hardware report opened on GitHub to be sent (discussion)"
    "$OTR/browser.sh" kiosk "https://github.com/OpenThinRdp/openthinrdp/discussions/new?category=show-and-tell&title=${q[0]-}&body=${q[1]-}"
  fi
}
# diag_host LABEL HOST [PORT] [TEXT]: a line of the diagnostics for a computer: its name looked up, its port tried
diag_host(){ local hn hp a
  read -r hn hp <<< "$(host_port "$2" ${3:+"$3"})"
  a=$(timeout 5 getent ahostsv4 "$hn" 2>/dev/null | awk 'NR==1{print $1}')
  if [ -z "$a" ]; then echo "$1 $hn: name $L_DIAG_NOTFOUND (DNS)"
  else echo "$1 $hn ($a): port $hp $(diag_port "$a" "$hp")${4-}"; fi
}
# The labels of this screen stay in English in every language on purpose: the IT desk reads them over the phone and in the diagnostics bundle
diag_text(){
  frdp_caps
  local IF GW h a s hn hp v op="" mac="" ns="" l; local -a hs
  IF=$(main_nic); GW=$(default_gw)
  { read -r op < "/sys/class/net/$IF/operstate"; read -r mac < "/sys/class/net/$IF/address"; } 2>/dev/null
  host_read
  echo "OpenThinRDP $(cat "$OTR/VERSION" 2>/dev/null)   $HOSTN   $(date '+%Y-%m-%d %H:%M')"
  echo
  echo "Network card    ${IF:-none}  $op  MAC $mac"
  echo "IP address      $(nic_addr "$IF")"
  # 802.1X on the cable, as the supplicant of each adapter sees it now (dot1x.sh status needs no root)
  cfgv v DOT1X; [ "$v" != off ] && echo "802.1X          $("$OTR/dot1x.sh" status 2>/dev/null)"
  if [ -n "$GW" ] && command -v ping >/dev/null; then
    echo "Gateway         $GW  ($(ping -c1 -W1 "$GW" >/dev/null 2>&1 && echo "$L_DIAG_OK" || echo "$L_DIAG_FAIL"))"
  else echo "Gateway         ${GW:-none}"; fi
  { while read -r a l _; do [ "$a" = nameserver ] && ns+="$l "; done < /etc/resolv.conf; } 2>/dev/null
  echo "DNS servers     $ns"
  echo "Time            $(date '+%H:%M:%S'), synchronized: $(timedatectl show -p NTPSynchronized --value 2>/dev/null)"
  echo
  cfgv v BROKER; [ -z "$v" ] && echo "Remote desktop  no broker or PC set"
  # through an RD Gateway the brokers are not reached straight: the gateway on its HTTPS port is what counts
  cfgv s RDP_GATEWAY
  if [ -n "$s" ]; then
    cfgv v RDP_GATEWAY_USE
    diag_host "RD Gateway     " "$s" 443 "   use: $v"
  fi
  # each on its own port (name:port, 3389 by default); without a domain the other computers of the sign-in screen too
  cfgv v BROKER; cfgv s BROKER_FALLBACK; [ "$(setup_kind)" = workgroup ] && cfgv s CONNECTIONS
  read -ra hs <<< "$v $s"
  for h in "${hs[@]}"; do diag_host "Remote desktop " "$h"; done
  cfgv v TRANSPORT
  echo "Transport       $v, FreeRDP ${FRV:-?}$([ "$HASUDP" = 1 ] && echo ' with UDP')"
  # the state of the tunnel as the last report saw it (vpn.sh runs as root)
  cfgv v VPN; [ "$v" != off ] && echo "VPN             $(kv VPN /run/openthinrdp-status.txt)"
  cfgv s MGMT_SHARE
  echo "Management      ${s:-none}${s:+   last report: $(tail -1 "$OTR_LOG/report.log" 2>/dev/null | cut -c1-90)}"
  echo
  echo "Last events:"
  tail -n 10 "$OTR_EVENTS" 2>/dev/null
}

# --- settings dialog ----------------------------------------------------------------------------
# The settings, the Wi-Fi and the Bluetooth pages are screens of ui.py only. Without them the settings of the device come from the management folder or the manager.
# The settings can be protected by a PIN: anyone at the device could change the broker. Its hash is readable by root only
# (lib/common.sh): what is typed is checked by settings-pin.sh (sudo), which keeps the lockout of the other scripts that check
# the PIN and puts the salted form in place of an old plain hash. The kiosk only knows that a PIN is set (otr_pin_isset).
pin_ok(){
  local p r a; otr_pin_isset || { PIN_TYPED=""; return 0; }
  PIN_TYPED=""
  p=$(ui pin --heading="$(plain "$L_PIN_ASK")" --t-save="$L_OK" --t-close="$L_CANCEL"); r=$?
  [ $r = "$UI_NONE" ] && ev "settings: the PIN cannot be asked, the screens of ui.py cannot open"
  [ $r = 0 ] || return 1
  a=$(printf '%s\n' "$p" | sudo -n "$OTR/settings-pin.sh" check 2>/dev/null)
  case $a in
    # kept in memory while the settings are open: the scripts that save (save-config.sh, wifi.sh, through sudo) check it again
    ok) PIN_TYPED=$p; return 0 ;;
    locked) ui message --icon=error --heading="$(plain "$L_BAD_PIN_LOCKED")" --timeout=3 >/dev/null ;;
    *) [ "$a" = wrong ] || ev "settings: the PIN could not be checked (settings-pin.sh gave no answer)"
       ui message --icon=error --heading="$(plain "$L_PIN_WRONG")" --timeout=3 >/dev/null ;;
  esac
  return 1
}
# the settings screen of ui.py (form): sections, and per field KEY type label value choices hint (tab separated)
spec_sec(){ printf 'S\t%s\n' "$1"; }
spec_fld(){ local t=$'\t'; printf 'F\t%s\t%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "${4//$t/ }" "$5" "$6"; }
# a button in a section that tries the values of some fields before Save, its answer under it: ACTION (one ui.py knows),
# its label, the keys of the fields it reads (comma separated), the text while it works. The action gets the PIN of the
# settings too (spec_pin), and checks it again: sudo lets the kiosk account run it without the screen
spec_act(){ printf 'A\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4"; }
spec_pin(){ printf 'P\t%s\n' "${PIN_TYPED-}"; }
# the choices of a field from two arrays (values, labels): "value=label|..."
spec_chs(){ local -n vs=$1 ls=$2; local i o=""; for i in "${!vs[@]}"; do o+="${o:+|}${vs[$i]}=${ls[$i]}"; done; printf '%s' "$o"; }
# The Screens button of the sign-in screen: with two monitors or more, SCREENS_BUTTON on, and neither the main
# screen nor the order set by the management folder (those change only there, or with the PIN in the settings)
screens_offered(){ [ "$(cfg SCREENS_BUTTON)" = on ] && [ "$(xr_conn | grep -c .)" -ge 2 ] &&
  ! grep -qsxE 'DISPLAY_(PRIMARY|ORDER)' "$OTR_LIB/central-keys"; }   # (the names only: the files are root's)
# its page: each screen with a picture shows its number; the main one and the order saved without the PIN
# (save-config.sh takes these two keys so while SCREENS_BUTTON is on), then laid out at once
# shellcheck disable=SC2154  # the L_Label_ and L_Help_ texts are loaded by name from the language file, every one of them
screens_page(){ local l g="" n=0 pri ord out
  while IFS= read -r l; do [ -n "$l" ] || continue; n=$((n + 1)); [[ $l == *' '* ]] && g+="${g:+;}$n ${l#* }"; done <<< "$(xr_conn)"
  cfgv pri DISPLAY_PRIMARY; cfgv ord DISPLAY_ORDER
  out=$(ui screens --heading="$L_SCREENS" --text="$L_SCREENS_TEXT" --screens="$g" --primary="$pri" --default="$ord" \
        --t-main="$L_Label_DISPLAY_PRIMARY" --t-order="$L_Label_DISPLAY_ORDER" --t-auto="$L_AUTOMATIC" \
        --t-save="$L_SAVE" --t-close="$L_CANCEL") || return 0
  [ "$out" = "$pri|$ord" ] && return 0
  if save_keys "DISPLAY_PRIMARY=${out%%|*}" "DISPLAY_ORDER=${out#*|}"; then
    ev "screens chosen on the sign-in screen: main ${out%%|*}, order ${out#*|}"
    display_apply
  else
    ui message --icon=error --heading="$(plain "$L_INVALID")" --text="$(plain "$SAVE_MSG")" --button="$L_OK:0" --primary=0 >/dev/null
  fi; }
# the orders of N screens from left to right: 2,1,3 ... every one, up to 4 screens (24)
screen_orders(){ local pre=$1 rest=$2 i
  [ -n "$rest" ] || { local o=""; for ((i = 0; i < ${#pre}; i++)); do o+="${o:+,}${pre:i:1}"; done; echo "$o"; return; }
  for ((i = 0; i < ${#rest}; i++)); do screen_orders "$pre${rest:i:1}" "${rest:0:i}${rest:i+1}"; done; }
# Reads the values of settings_dialog (bash: the caller's locals are visible here)
# shellcheck disable=SC2154  # the L_Label_, L_Help_ and L_TestBtn texts are loaded by name from the language file
settings_spec(){
  spec_pin
  # domain or not first: without a domain (one PC or VM) only what that needs is shown, the rest keeps its value hidden
  spec_sec "$L_SEC_REMOTE"
  spec_fld SETUP choice "$L_F_SETUP" "$kind" "$(spec_chs SETV SETL)" "$L_H_SETUP"
  spec_fld HOSTNAME text "$L_F_HOSTNAME" "$h" "" "$L_H_HOSTNAME"
  if [ "$kind" = workgroup ]; then
    spec_fld BROKER combo "$L_F_PC" "$br" "$found" "$L_H_PC"
    spec_fld CONNECTIONS text "$L_F_CONNS" "$conns" "" "$L_H_CONNS"
    spec_fld DEFAULT_USER text "$L_F_USER" "$u" "" "$L_H_USER_WORKGROUP"
    spec_fld REMEMBER_PASSWORD choice "$L_F_REMEMBER" "$rem" "$(spec_chs ONV ONL)" "$L_H_REMEMBER"
    spec_fld WAKE_MAC text "$L_F_WAKEMAC" "$wmac" "" "$L_H_WAKEMAC"
    spec_fld TRANSPORT choice "$L_F_TRANSPORT" "$tr" "$(spec_chs TRV TRL)" "$L_H_TRANSPORT"
  else
    spec_fld DEFAULT_USER text "$L_F_USER" "$u" "" "$L_H_USER"
    spec_fld BROKER text "$L_F_BROKER" "$br" "" "$L_H_BROKER"
    spec_fld BROKER_FALLBACK text "$L_F_FALLBACK" "$brf" "" "$L_H_FALLBACK"
    spec_fld DOMAIN text "$L_F_DOMAIN" "$dom" "" "$L_H_DOMAIN"
    spec_fld LOAD_BALANCE_INFO text "$L_F_COLLECTION" "$lbi" "" "$L_H_COLLECTION"
    spec_fld TRANSPORT choice "$L_F_TRANSPORT" "$tr" "$(spec_chs TRV TRL)" "$L_H_TRANSPORT"
  fi
  spec_fld SHUTDOWN_SECS text "$L_F_SHUTDOWN" "$off" "" "$L_H_SHUTDOWN"
  spec_fld SESSION_BAR choice "$L_F_SESSIONBAR" "$sbar" "$(spec_chs ONV ONL)" "$L_H_SESSIONBAR"
  spec_fld SESSION_CLOSE_KEY text "$L_F_CLOSEKEY" "$ckey" "" "$L_H_CLOSEKEY"
  # the screen: the resolutions the main monitor offers, the scale, every monitor or the main one only
  spec_sec "$L_SEC_SCREEN"
  spec_fld DISPLAY_RESOLUTION choice "$L_F_RESOLUTION" "$dres" "$(spec_chs RESV RESL)" "$L_H_RESOLUTION"
  spec_fld DISPLAY_SCALE choice "$L_F_SCALE" "$dsc" "$(spec_chs SCV SCL)" "$L_H_SCALE"
  spec_fld MULTIMON choice "$L_F_MULTIMON" "$mm" "$(spec_chs MMV MML)" "$L_H_MULTIMON"
  spec_fld DISPLAY_MAX_BPC choice "$L_F_BPC" "$bpc" "$(spec_chs BPCV BPCL)" "$L_H_BPC"
  spec_fld DISPLAY_PRIMARY choice "$L_Label_DISPLAY_PRIMARY" "$dpri" "$(spec_chs PRIV PRIL)" "$L_Help_DISPLAY_PRIMARY"
  spec_fld DISPLAY_ORDER choice "$L_Label_DISPLAY_ORDER" "$dord" "$(spec_chs ORDV ORDL)" "$L_Help_DISPLAY_ORDER"
  spec_fld SCREENS_BUTTON choice "$L_Label_SCREENS_BUTTON" "$sbtn" "$(spec_chs ONV ONL)" "$L_Help_SCREENS_BUTTON"
  spec_sec "$L_SEC_NETWORK"
  spec_fld NETMODE choice "$L_SEC_NETWORK" "$nm" "$(spec_chs NETV NETL)" "$L_H_NETWORK"
  spec_fld IPADDR text "$L_F_IP" "$ip" "" "$L_H_IP"
  spec_fld NETMASK text "$L_F_NETMASK" "$mask" "" "$L_H_NETMASK"
  spec_fld GATEWAY text "$L_F_GATEWAY" "$gw" "" "$L_H_GATEWAY"
  spec_fld DNS1 text "$L_F_DNS1" "$d1" "" "$L_H_DNS1"
  spec_fld DNS2 text "$L_F_DNS2" "$d2" "" "$L_H_DNS2"
  spec_fld NTP text "$L_F_NTP" "$ntp" "" "$L_H_NTP"
  spec_fld TIMEZONE tz "$L_F_TZ" "$tz" "" "$L_H_TZ"
  spec_sec "$L_F_WIFI"
  spec_fld WIFI choice "$L_F_WIFI" "$wf" "$(spec_chs ONV ONL)" "$L_H_WIFI"
  spec_fld WIFI_SSID text "$L_F_SSID" "$ws" "" "$L_H_SSID"
  spec_fld WIFI_SECURITY choice "$L_F_WIFISEC" "$wsec" "$(spec_chs WSECV WSECL)" "$L_H_WIFISEC"
  spec_fld WIFI_PSK password "$L_F_WIFIPSK" "" "" "$L_H_WIFIPSK"
  if [ "$kind" = workgroup ]; then
    spec_sec "$L_SEC_TAILSCALE"
    spec_fld VPN choice "$L_F_TAILSCALE" "$vpn" "$(spec_chs VPNV VPNL)" "$L_H_TAILSCALE"
    spec_fld TS_STATE ro "$L_F_STATUS" "$tss" "" ""
    spec_sec "$L_SEC_USB"
    spec_fld USB_MODE choice "$L_F_USBMODE" "$um" "$(spec_chs USBV USBL)" "$L_H_USBMODE"
    spec_sec "$L_SEC_POWER"
    spec_fld POWER_ON_TIME text "$L_F_POWERON" "$pon" "" "$L_H_POWERON"
    spec_fld POWER_OFF_TIME text "$L_F_POWEROFF" "$poff" "" "$L_H_POWEROFF"
    spec_fld POWER_ON_DAYS text "$L_F_DAYS" "$pdays" "" "$L_H_DAYS"
    spec_sec "$L_SEC_SYSTEM"
    spec_fld SECURITY_UPDATES choice "$L_F_UPDATES" "$su" "$(spec_chs ONV ONL)" "$L_H_UPDATES"
    spec_fld LANGUAGE choice "$L_F_LANGUAGE" "$ln" "$(spec_chs LNV LNL)" "$L_H_LANGUAGE"
    spec_fld KEYBOARD choice "$L_F_KEYBOARD" "$kb" "$(spec_chs KBV KBL)" "$L_H_KEYBOARD"
    spec_fld ANON_STATS choice "$L_F_ANON" "$an" "$(spec_chs STV STL)" "$L_H_ANON"
    return
  fi
  spec_sec "$L_SEC_DOT1X"
  spec_fld DOT1X_STATE ro "$L_F_STATUS" "$d1xs" "" ""
  spec_fld DOT1X choice "$L_F_DOT1X" "$d1x" "$(spec_chs D1XV D1XL)" "$L_H_DOT1X"
  spec_fld EAP_IDENTITY text "$L_F_EAPID" "$eid" "" "$L_H_EAPID"
  spec_fld EAP_ANONYMOUS text "$L_F_EAPANON" "$ean" "" "$L_H_EAPANON"
  spec_fld EAP_PASSWORD password "$L_F_EAPPW" "" "" "$L_H_EAPPW"
  spec_fld EAP_CA text "$L_F_EAPCA" "$eca" "" "$L_H_EAPCA"
  spec_fld EAP_SERVER_NAME text "$L_F_EAPSERVER" "$esn" "" "$L_H_EAPSERVER"
  spec_sec "$L_SEC_USB"
  spec_fld USB_MODE choice "$L_F_USBMODE" "$um" "$(spec_chs USBV USBL)" "$L_H_USBMODE"
  spec_fld USB_REDIRECT text "$L_F_USBLIST" "$ur" "" "$L_H_USBLIST"
  spec_fld USB_LOCAL text "$L_F_USBLOCAL" "$ul" "" "$L_H_USBLOCAL"
  spec_sec "$L_SEC_WEB"
  spec_fld WEB_BUTTON choice "$L_F_WEB" "$wb" "$(spec_chs WEBV WEBL)" "$L_H_WEB"
  spec_fld BROWSER choice "$L_F_BROWSER" "$bro" "$(spec_chs BROV BROL)" "$L_H_BROWSER"
  spec_fld WEB_URL text "$L_F_WEBURL" "$wu" "" "$L_H_WEBURL"
  spec_fld KIOSK_URL text "$L_F_KIOSKURL" "$ku" "" "$L_H_KIOSKURL"
  spec_fld KIOSK_RELOAD_MIN text "$L_F_RELOAD" "$kr" "" "$L_H_RELOAD"
  spec_sec "$L_SEC_POWER"
  spec_fld POWER_ON_TIME text "$L_F_POWERON" "$pon" "" "$L_H_POWERON"
  spec_fld POWER_OFF_TIME text "$L_F_POWEROFF" "$poff" "" "$L_H_POWEROFF"
  spec_fld POWER_ON_DAYS text "$L_F_DAYS" "$pdays" "" "$L_H_DAYS"
  spec_sec "$L_SEC_MGMT"
  spec_fld MGMT_SHARE text "$L_F_SHARE" "$share" "" "$L_H_SHARE"
  spec_fld MGMT_USER text "$L_F_MGMTUSER" "$mu" "" "$L_H_MGMTUSER"
  spec_fld MGMT_PASSWORD password "$L_F_MGMTPW" "" "" "$L_H_MGMTPW"
  spec_act share-test "$L_TestBtn" MGMT_SHARE,MGMT_USER,MGMT_PASSWORD,DOMAIN "$L_SHARE_TESTING"
  spec_fld SECURITY_UPDATES choice "$L_F_UPDATES" "$su" "$(spec_chs ONV ONL)" "$L_H_UPDATES"
  spec_fld LANGUAGE choice "$L_F_LANGUAGE" "$ln" "$(spec_chs LNV LNL)" "$L_H_LANGUAGE"
  spec_fld KEYBOARD choice "$L_F_KEYBOARD" "$kb" "$(spec_chs KBV KBL)" "$L_H_KEYBOARD"
  spec_fld ANON_STATS choice "$L_F_ANON" "$an" "$(spec_chs STV STL)" "$L_H_ANON"
}
# KEY=value lines of the settings screen into the values of settings_dialog. SESSION_THRESHOLD is not in the dialog
# (the desktop on the screen tells an open session, not a number of seconds)
settings_read(){
  local l v
  while IFS= read -r l; do
    v=${l#*=}
    case ${l%%=*} in
      HOSTNAME) h=$v ;; DEFAULT_USER) u=$v ;; BROKER) br=$v ;; BROKER_FALLBACK) brf=$v ;; DOMAIN) dom=$v ;;
      LOAD_BALANCE_INFO) lbi=$v ;; NETMODE) nm=$v ;; IPADDR) ip=$v ;; NETMASK) mask=$v ;; GATEWAY) gw=$v ;;
      DNS1) d1=$v ;; DNS2) d2=$v ;; NTP) ntp=$v ;; SHUTDOWN_SECS) off=$v ;; SESSION_BAR) sbar=$v ;; SESSION_CLOSE_KEY) ckey=$v ;;
      TRANSPORT) tr=$v ;; LANGUAGE) ln=$v ;; MGMT_SHARE) share=$v ;; MGMT_USER) mu=$v ;; MGMT_PASSWORD) mp=$v ;;
      USB_MODE) um=$v ;; USB_REDIRECT) ur=$v ;; USB_LOCAL) ul=$v ;; SECURITY_UPDATES) su=$v ;; ANON_STATS) an=$v ;; TIMEZONE) tz=$v ;; WEB_BUTTON) wb=$v ;; WEB_URL) wu=$v ;;
      KIOSK_URL) ku=$v ;; KIOSK_RELOAD_MIN) kr=$v ;; POWER_ON_TIME) pon=$v ;; POWER_OFF_TIME) poff=$v ;;
      POWER_ON_DAYS) pdays=$v ;; WIFI) wf=$v ;; WIFI_SSID) ws=$v ;; WIFI_PSK) wp=$v ;;
      WIFI_SECURITY) wsec=$v ;; DOT1X) d1x=$v ;; EAP_IDENTITY) eid=$v ;; EAP_ANONYMOUS) ean=$v ;; EAP_PASSWORD) epw=$v ;;
      EAP_CA) eca=$v ;; EAP_SERVER_NAME) esn=$v ;;
      SETUP) kind=$v ;; REMEMBER_PASSWORD) rem=$v ;; WAKE_MAC) wmac=$v ;; CONNECTIONS) conns=$v ;; VPN) vpn=$v ;; BROWSER) bro=$v ;;
      DISPLAY_RESOLUTION) dres=$v ;; DISPLAY_SCALE) dsc=$v ;; MULTIMON) mm=$v ;; DISPLAY_MAX_BPC) bpc=$v ;; KEYBOARD) kb=$v ;;
      DISPLAY_PRIMARY) dpri=$v ;; DISPLAY_ORDER) dord=$v ;; SCREENS_BUTTON) sbtn=$v ;;
    esac
  done <<< "$1"
}
# The Wi-Fi page (ui.py wifi, wifi.sh as root): the networks around, one chosen, its password, the result on the page.
# The network is tried before anything is saved: a wrong password leaves the Wi-Fi of before.
wifi_page(){ local w
  [ "$GREETER" = 1 ] || return 0
  w=$(wifi_nics); [ -n "$w" ] || { ui message --icon=warn --text="$(plain "$L_WP_NOWIFI")" --timeout=8 --button="$L_OK:0" --primary=0 --default=0; return 0; }
  printf '%s\t%s\n' heading "$L_F_WIFI" status_wifi "$L_WP_ST_WIFI" status_wired "$L_WP_ST_WIRED" status_none "$L_WP_ST_NONE" \
    list "$L_WP_LIST" refresh "$L_WP_REFRESH" scanning "$L_WP_SCANNING" nonefound "$L_WP_NONEFOUND" choose "$L_WP_CHOOSE" \
    chosen "$L_WP_CHOSEN" password "$L_PASSWORD" show "$L_WP_SHOW" connect "$L_CONNECT" close "$L_CLOSE" current "$L_WP_CURRENT" \
    sec_psk "$L_WP_SEC_PSK" sec_eap "$L_WP_SEC_EAP" sec_open "$L_WP_SEC_OPEN" sec_wep "$L_WP_SEC_WEP" \
    step_stop "$L_WP_STEP_STOP" step_test "$L_WP_STEP_TEST" step_save "$L_WP_STEP_SAVE" step_dhcp "$L_WP_STEP_DHCP" \
    ok "$L_WP_OK" noip "$L_WP_NOIP" wrongkey "$L_WP_WRONGKEY" notfound "$L_WP_NOTFOUND" timeout "$L_WP_TIMEOUT" \
    invalid "$L_WP_INVALID" nowifi "$L_WP_NOWIFI" scanfail "$L_WP_SCANFAIL" busy "$L_WP_BUSY" notpersonal "$L_WP_NOTPERSONAL" error "$L_WP_ERROR" saveerror "$L_WP_SAVEERROR" central "$L_WP_CENTRAL" \
    added "$L_WP_ADDED" forget "$L_WP_FORGET" forgotten "$L_WP_FORGOTTEN" away "$L_WP_AWAY" \
    known_main "$L_WP_KNOWN_MAIN" known_extra "$L_WP_KNOWN_EXTRA" known_personal "$L_WP_KNOWN_PERSONAL" \
    pin "$L_PIN_WRONG" pinvalue "${PIN_TYPED-}" \
    | ui wifi --heading="$(plain "$L_F_WIFI")"
  # what it saved, read again
  settings_load
}
# ts_text LINE: the state of Tailscale as vpn.sh writes it ("kind data") in the language of the device
ts_text(){ local k d; read -r k d <<< "$1"
  case "$k" in
    "") return 0 ;;
    notinstalled) printf '%s' "$L_TS_NOTINSTALLED" ;;
    installing) printf '%s' "$L_TS_INSTALLING" ;;
    up) otr_fmt "$L_TS_UP" "$d" ;;
    signin) otr_fmt "$L_TS_SIGNIN" "${d:-$L_TS_NOLINK}" ;;
    down) printf '%s' "$L_TS_DOWN" ;;
    *) otr_fmt "$L_TS_OTHER" "$d" ;;
  esac; }
# The Bluetooth page (ui.py bt, bt.sh as root): headsets, keyboards, mice
bt_page(){
  printf '%s\t%s\n' heading "$L_BT_HEADING" hint "$L_BT_HINT" scanning "$L_BT_SCANNING" nonefound "$L_BT_NONEFOUND" paired "$L_BT_PAIRED" \
    pair "$L_BT_PAIR" remove "$L_BT_REMOVE" refresh "$L_WP_REFRESH" close "$L_CLOSE" ok "$L_BT_OK" fail "$L_BT_FAIL" pinvalue "${PIN_TYPED-}" \
    | ui bt --heading="$(plain "$L_BT_HEADING")"
}

# The computer of the settings saved is checked at once: a wrong address or Remote Desktop off is said now and not at
# the first sign-in. Check again (10) after fixing the PC; 11 = back to the settings to change it (returned as is)
settings_check_address(){ local dg l chk=0
  while true; do
    dg=$(diag_screen "$1"); ev "connection check after saving: $dg"
    if [ "$dg" = rdp-answers ]; then
      printf -v l "$L_HX_OK" "$1"
      ui message --icon=ok --heading="$(plain "$L_HX_OK_T")" --text="$(plain "$l")" \
         --timeout=5 --button="$L_OK:0" --primary=0 --default=0 >/dev/null; return 0
    fi
    help_screen "$dg" "$1" setup >/dev/null; chk=$?
    [ $chk -eq 10 ] || break
  done
  [ $chk -eq 11 ] && return 11
  return 0
}

# The settings dialog: the PIN is asked once, the page is drawn again after the Wi-Fi or the Bluetooth page or a change
# of the kind of setup (settings_page answers 100). The PIN typed is forgotten when the dialog is over; the round
# trip to the Wi-Fi and Bluetooth pages keeps it as long as the dialog is open (PIN_TYPED).
settings_dialog(){ local rc
  [ "$GREETER" = 1 ] || { ev "settings: not shown, the screens of ui.py cannot open (the settings come from the management folder or the manager)"; return 0; }
  pin_ok || return 0
  while true; do settings_page; rc=$?; [ "$rc" = 100 ] || break; done
  PIN_TYPED=""
  return 0
}

settings_page(){
  local IF IPC PFX GWC mac="" sync st rep="" wli wst iwl l ssid="" sig="" out r note dg
  IF=$(main_nic); IPC=$(nic_addr "$IF"); PFX=${IPC#*/}; IPC=${IPC%/*}
  GWC=$(default_gw)
  { read -r mac < "/sys/class/net/$IF/address"; } 2>/dev/null
  [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = yes ] && sync=$L_TIME_SYNC || sync=$L_TIME_NOSYNC
  wli=$(wifi_nics); wli=${wli%%$'\n'*}
  # iw is in /usr/sbin, outside the path of the kiosk user: the line said "not connected" on a connected Wi-Fi.
  # One %s in the text (the name): the signal is added after it. iw is asked once
  if [ -z "$wli" ]; then wst=$L_WIFI_NONE
  elif iwl=$(/usr/sbin/iw dev "$wli" link 2>/dev/null) && [[ $iwl == *Connected* ]]; then
    while IFS= read -r l; do l=${l#"${l%%[![:space:]]*}"}
      case "$l" in "SSID: "*) ssid=${l#SSID: } ;; "signal: "*) sig=${l#signal: } ;; esac; done <<< "$iwl"
    printf -v wst "$L_WIFI_CONNECTED" "$ssid"; printf -v wst "$L_WIFI_SIGNAL" "$wst" "$sig"
  else wst=$L_WIFI_DISCONNECTED; fi
  rep=$(tail -1 "$OTR_LOG/report.log" 2>/dev/null); rep=${rep:0:60}
  [ -z "$IPC" ] && [ "$(net_state)" != none ] && IPC=$L_NO_ADDR
  printf -v st "$L_STATUS_LINE" "${IPC:-$L_NO_NETWORK}" "$mac" "$(date +%H:%M)" "$sync" "$wst" "${rep:-$L_NEVER}"

  local -a NETV=(dhcp static) NETL=("DHCP" "$L_STATIC") USBV=(auto all disks list) USBL=("$L_USB_AUTO" "$L_USB_ALL" "$L_USB_DISKS" "$L_USB_LIST")
  local -a ONV=(on off) ONL=("$L_ON" "$L_OFF") TRV=(auto udp tcp) TRL=("$L_TR_AUTO" "$L_TR_UDP" "$L_TR_TCP")
  local -a STV=(full errors off) STL=("$L_STATS_FULL" "$L_STATS_ERRORS" "$L_STATS_OFF")
  local -a WEBV=(none app browser kiosk) WEBL=("$L_WEB_NONE" "$L_WEB_APP" "$L_F_BROWSER" "$L_KIOSK")
  # every language that has a file, of the image or of the management folder, by the name it gives
  # itself; one that is not the image's says it is not signed. Built from the files: a value the list does not know
  # falls back to the first (en), so a language missing from a fixed list would be turned into English at the first Save.
  local -a LNV=() LNL=(); local lc lnm
  while read -r lc; do lnm=$(otr_lang_name "$lc"); lnm=${lnm//\!/}; lnm=${lnm//|/}; lnm=${lnm//=/}
    otr_lang_signed "$lc" || printf -v lnm "$L_LANG_UNSIGNED" "$lnm"; LNV+=("$lc"); LNL+=("$lnm"); done < <(otr_langs)
  # the keyboard: the layouts by the name they have in their own language; the one in use selected, kept in
  # the list when it is another one (set centrally). Saved only when changed here: a keyboard that follows the
  # language (KEYBOARD empty) or the site keeps doing so after a Save
  local -a KBV=() KBL=(); local kc kn
  while IFS=$'\t' read -r kc kn; do KBV+=("$kc"); KBL+=("$kn"); done < <(otr_kbds)
  local kb kb0; kb=$(otr_keyboard); kb0=$kb
  [[ " ${KBV[*]} " == *" $kb "* ]] || { KBV+=("$kb"); KBL+=("$kb"); }
  local -a WSECV=(psk peap tls) WSECL=("$L_WSEC_PSK" "$L_WSEC_PEAP" "$L_WSEC_TLS") D1XV=(off peap tls) D1XL=("$L_OFF" "$L_D1X_PEAP" "$L_D1X_TLS")
  local h u br brf dom lbi nm ip mask gw d1 d2 ntp off share mu mp="" um ur ul su an tz tr wb wu ku kr pon poff pdays wf ws wp="" ln
  local wsec d1x d1xs eid ean epw="" eca esn kind kind0 rem wmac conns vpn tss="" found="" bro br0 sbar ckey
  local -a BROV=() BROL=(); local bn; . "$OTR/lib/browsers.sh"
  for bn in $(bro_names "$(otr_arch)"); do BROV+=("$bn"); BROL+=("$(bro "$bn" label)"); done
  cfgv bro BROWSER
  local -a SETV=(domain workgroup) SETL=("$L_SETUP_DOMAIN" "$L_SETUP_WORKGROUP") VPNV=(off tailscale) VPNL=("$L_OFF" "$L_ON")
  kind=$SETUP_KIND; [ -z "$kind" ] && kind=workgroup; kind0=$kind; cfgv rem REMEMBER_PASSWORD; cfgv wmac WAKE_MAC
  cfgv conns CONNECTIONS; cfgv vpn VPN; { read -r tss < /run/openthinrdp-tailscale; } 2>/dev/null; tss=$(ts_text "$tss")
  # a VPN of the office (WireGuard, OpenVPN) set from the manager stays selectable as it is
  case "$vpn" in off|tailscale) ;; *) VPNV+=("$vpn"); VPNL+=("$vpn") ;; esac
  # in a workgroup the computers with Remote Desktop on this network, offered in the computer field: looked for once a
  # minute at most (not at every opening, also coming back from the Wi-Fi page)
  if [ "$kind" = workgroup ]; then
    (( EPOCHSECONDS - RDPSCAN_T < 60 )) || { RDPSCAN=$(rdp_scan); RDPSCAN_T=$EPOCHSECONDS; }
    found=$RDPSCAN
  fi
  cfgv wsec WIFI_SECURITY; cfgv d1x DOT1X; cfgv eid EAP_IDENTITY; cfgv ean EAP_ANONYMOUS; cfgv eca EAP_CA; cfgv esn EAP_SERVER_NAME
  d1xs=$("$OTR/dot1x.sh" status 2>/dev/null)
  host_read; h=$HOSTN; cfgv u DEFAULT_USER; cfgv br BROKER; br0=$br; cfgv brf BROKER_FALLBACK; cfgv dom DOMAIN; cfgv mu MGMT_USER
  cfgv lbi LOAD_BALANCE_INFO; cfgv nm NETMODE
  if [ "$nm" = static ]; then cfgv ip IPADDR; cfgv mask NETMASK; cfgv gw GATEWAY
  else ip=$IPC; mask=""; [ -n "$IPC" ] && [ "$IPC" != "$L_NO_ADDR" ] && mask=$(pfx2mask "$PFX"); [ -n "$mask" ] || cfgv mask NETMASK
    gw=$GWC; [ -n "$gw" ] || cfgv gw GATEWAY; fi
  cfgv d1 DNS1; cfgv d2 DNS2; cfgv ntp NTP; off=$(cfg_num SHUTDOWN_SECS 10)
  cfgv sbar SESSION_BAR; cfgv ckey SESSION_CLOSE_KEY
  cfgv share MGMT_SHARE; cfgv um USB_MODE; cfgv ur USB_REDIRECT; cfgv ul USB_LOCAL; cfgv su SECURITY_UPDATES; an=$(anon_level); cfgv tz TIMEZONE; cfgv tr TRANSPORT
  cfgv wb WEB_BUTTON; cfgv wu WEB_URL; cfgv ku KIOSK_URL; kr=$(cfg_num KIOSK_RELOAD_MIN 10)
  cfgv pon POWER_ON_TIME; cfgv poff POWER_OFF_TIME; cfgv pdays POWER_ON_DAYS; cfgv wf WIFI; cfgv ws WIFI_SSID; cfgv ln LANGUAGE
  # the screen: native and the modes of the main monitor (once each, 1024 pixels wide and more), the value set centrally
  # even when this monitor lacks it; the scale with what auto means here now
  local dres dsc mm bpc o0 o pm XRCSET=1 XRC; local -a RESV=(native) RESL=() SCV=(auto 100 125 150 175 200) SCL=() MMV=(auto off) MML=("$L_MM_ALL" "$L_MM_MAIN")
  local -a BPCV=(auto 8 10 12 16) BPCL=("$L_BPC_AUTO" "$L_BPC_8" 10 12 16)
  cfgv dres DISPLAY_RESOLUTION; cfgv dsc DISPLAY_SCALE; cfgv mm MULTIMON; cfgv bpc DISPLAY_MAX_BPC
  XRC=$(xrandr --current 2>/dev/null); xr_scan; o0=${XR_OUT[0]-}
  # the screens by number: the main one and the orders of the screens connected now, and the values set even
  # when fewer are connected
  local dpri dord sbtn n; local -a PRIV=(auto) PRIL=("$L_AUTOMATIC") ORDV=("") ORDL=("$L_AUTOMATIC")
  cfgv dpri DISPLAY_PRIMARY; cfgv dord DISPLAY_ORDER; cfgv sbtn SCREENS_BUTTON
  n=$(xr_conn | grep -c .); (( n > 4 )) && n=4
  for ((o = 1; o <= n; o++)); do PRIV+=("$o"); PRIL+=("$o"); done
  [[ " ${PRIV[*]} " == *" $dpri "* ]] || { PRIV+=("$dpri"); PRIL+=("$dpri"); }
  (( n > 1 )) && for o in $(screen_orders "" "$(seq -s "" "$n")"); do ORDV+=("$o"); ORDL+=("${o//,/ → }"); done
  [ -z "$dord" ] || [[ " ${ORDV[*]} " == *" $dord "* ]] || { ORDV+=("$dord"); ORDL+=("${dord//,/ → }"); }
  # the preferred mode of the monitor (+ in the list of xrandr) is its native resolution
  pm=$(out_pref "$o0")
  if [ -n "$pm" ]; then printf -v o "$L_RES_NATIVE" "$pm"; RESL=("$o"); else RESL=("$L_RES_NATIVE_PLAIN"); fi
  for o in $(out_modes "$o0" | awk -Fx '/^[0-9]+x[0-9]+$/ && $1 >= 1024 && !s[$0]++'); do RESV+=("$o"); RESL+=("$o"); done
  [ "$dres" = native ] || [[ " ${RESV[*]} " == *" $dres "* ]] || { RESV+=("$dres"); RESL+=("$dres"); }
  if (( XR_MAXW >= 3200 )); then printf -v o "$L_SCALE_AUTO" 200; else printf -v o "$L_SCALE_AUTO" 100; fi
  SCL=("$o" "100%" "125%" "150%" "175%" "200%")
  while true; do
    # a device with a Wi-Fi adapter: the Wi-Fi page from here (13), the settings again after it with what it saved
    local -a wbt=(); [ -n "$wli" ] && wbt=(--button="$L_WIFI_PAGE:13")
    compgen -G '/sys/class/bluetooth/hci*' >/dev/null && wbt+=(--button="$L_BT_PAGE:14")
    out=$(settings_spec | ui form --heading="$(plain "$L_SETTINGS")" --small="$(plain "$st")" \
            --t-save="$L_SAVE" --t-close="$L_CLOSE" --t-terminal="$L_TERMINAL" --t-show="$L_WP_SHOW" "${wbt[@]}"); r=$?
    case $r in
      0) wp=""; mp=""; epw=""; settings_read "$out" ;;
      13) wifi_page; return 100 ;;
      14) bt_page; return 100 ;;
      12) ev "settings: the terminal is opened"; xterm -fa Monospace -fs 11 2>/dev/null; ev "settings: the terminal is closed"; return 0 ;;
      11) return 0 ;;
      *) ev "settings: the settings screen failed (code $r)"; return 0 ;;
    esac
    local -a kv=("HOSTNAME=$h" "DEFAULT_USER=$u" "BROKER=$br" "BROKER_FALLBACK=$brf" "DOMAIN=$dom" \
      "LOAD_BALANCE_INFO=$lbi" "NETMODE=$nm" "IPADDR=$ip" "NETMASK=$mask" "GATEWAY=$gw" "DNS1=$d1" "DNS2=$d2" \
      "NTP=$ntp" "SHUTDOWN_SECS=$off" "SESSION_BAR=$sbar" "SESSION_CLOSE_KEY=$ckey" "MGMT_SHARE=$share" "MGMT_USER=$mu" "USB_MODE=$um" \
      "USB_REDIRECT=$ur" "USB_LOCAL=$ul" "SECURITY_UPDATES=$su" "ANON_STATS=$an" "TIMEZONE=$tz" "TRANSPORT=$tr" "WEB_BUTTON=$wb" "WEB_URL=$wu" "KIOSK_URL=$ku" \
      "KIOSK_RELOAD_MIN=$kr" "POWER_ON_TIME=$pon" "POWER_OFF_TIME=$poff" "POWER_ON_DAYS=$pdays" "LANGUAGE=$ln" \
      "WIFI=$wf" "WIFI_SSID=$ws" "WIFI_SECURITY=$wsec" "DOT1X=$d1x" "EAP_IDENTITY=$eid" "EAP_ANONYMOUS=$ean" \
      "EAP_CA=$eca" "EAP_SERVER_NAME=$esn" "SETUP=$kind" "REMEMBER_PASSWORD=$rem" "WAKE_MAC=$wmac" \
      "CONNECTIONS=$conns" "VPN=$vpn" "BROWSER=$bro" "DISPLAY_RESOLUTION=$dres" "DISPLAY_SCALE=$dsc" "MULTIMON=$mm" "DISPLAY_MAX_BPC=$bpc" \
      "DISPLAY_PRIMARY=$dpri" "DISPLAY_ORDER=$dord" "SCREENS_BUTTON=$sbtn" \
      "KEYBOARD=$(kbd_saved "$kb" "$kb0" "$ln")")
    [ -n "$wp" ] && kv+=("WIFI_PSK=$wp")
    [ -n "$mp" ] && kv+=("MGMT_PASSWORD=$mp")
    [ -n "$epw" ] && kv+=("EAP_PASSWORD=$epw")
    # the PIN typed (pin_ok), checked again by save-config.sh: never stored
    [ -n "${PIN_TYPED-}" ] && kv+=("SETTINGS_PIN=$PIN_TYPED")
    if save_keys "${kv[@]}"; then
      ev "settings saved from the dialog: hostname=$h user=$u network=$nm ip=$ip broker=$br"
      otr_lang     # the language may have changed
      # the keyboard at once, for what is typed next: it may have changed, or follow the language
      kbd_set
      ui message --icon=ok --heading="$(plain "$L_SAVED")" --timeout=2 >/dev/null
      # saved, with something to know: saved values back to their default, the Wi-Fi key no longer readable
      note=""; while IFS= read -r l; do [[ $l == "NOTE: "* ]] && note+="${note:+$'\n'}${l#NOTE: }"; done <<< "$SAVE_MSG"
      [ -n "$note" ] && ui message --icon=warn --heading="$(plain "$L_SAVED")" --text="$(plain "$note")" --button="$L_OK:0" --primary=0 --default=0 >/dev/null
      # another kind of setup: the settings again at once, with the fields of that kind
      [ "$kind" != "$kind0" ] && { ev "kind of setup: $kind0 -> $kind"; return 100; }
      # the password remembered no more: forgotten now
      [ "$rem" = off ] && sudo -n "$OTR/remember.sh" forget >/dev/null 2>&1
      # one PC: a new address is checked at once, so a wrong one or Remote Desktop off is said now and not
      # at the first sign-in. Check again (10) after fixing the PC; back to the settings (11) to change it
      if [ "$kind" = workgroup ] && [ -n "$br" ] && [ "$br" != "$br0" ]; then
        settings_check_address "$br"; [ $? -eq 11 ] && continue
      fi
      return 0
    fi
    ev "settings rejected: ${SAVE_MSG//$'\n'/ }"
    ui message --icon=error --heading="$(plain "$L_INVALID")" --text="$(plain "$SAVE_MSG")" --button="$L_FIX:0" --primary=0 >/dev/null
  done
}

# --- keyboard -------------------------------------------------------------------------------------------------------
# The keyboard of the settings in X, now, and the layout X really has after it, for the status (report.sh
# KEYBOARD_X: the manager shows a device whose keys are not the ones set). KBSET is the layout X took: only when
# setxkbmap succeeded (set also on a failure, the sign-in loop would never try again)
kbd_set(){ local k v l=""
  KBNOW=$(otr_keyboard)
  setxkbmap "$KBNOW" 2>/dev/null && KBSET=$KBNOW
  while IFS=: read -r k v; do [ "$k" = layout ] && { l=${v#"${v%%[! ]*}"}; break; }; done < <(setxkbmap -query 2>/dev/null)
  if [ -n "$l" ]; then echo "$l"; fi > "$OTR_KRUN/kiosk.kbd" 2>/dev/null
  return 0; }
# KEYBOARD as the settings save it: <shown> <shown at the opening> <language saved>. Untouched with the language too: as
# it was (empty = it follows the language). Otherwise what the field shows: empty when that is the language's own
# layout, else the layout itself; so changing only the language never changes the keys under the fingers
kbd_saved(){ local l k; cfgv l LANGUAGE
  if [ "$1" = "$2" ] && [ "$3" = "$l" ]; then cfgv k KEYBOARD; echo "$k"
  elif [ "$1" = "$(otr_lang_kbd "$3")" ]; then echo ""; else echo "$1"; fi; }
