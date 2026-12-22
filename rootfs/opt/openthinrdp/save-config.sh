#!/bin/bash
# Validate and save the device settings, then apply them. Runs as root: from the settings dialog (sudo, kiosk
# user), from central-apply.sh and from the first boot setup.
# $1 = file with KEY=value lines. Keys not in the file keep their current value. Nothing touches the system
# before everything is valid; on error the messages go to stdout (one per line) and the exit code is 1.
# --print: validate and print every setting in its stored (normalized) form, change nothing.
# central-apply.sh uses it to compare like with like.
# --heal: a saved value no longer valid and not changed now goes back to its default instead of refusing the save.
# Only where the person saving has no other way out: the settings dialog and the Wi-Fi page of the kiosk.
# The central settings stay strict (an invalid one is refused and reported to the manager), and so does the first boot.
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/secrets.sh
. /opt/openthinrdp/lib/eap.sh
otr_lang
otr_pin_migrate   # a PIN hash left in a settings file (a package, the site stick) goes to its file of root first
F="$1"; [ -f "$F" ] || { echo "$L_BAD_NODATA"; exit 1; }
PRINT=""; HEALOK=""; for a in "${@:2}"; do case "$a" in --print) PRINT=1 ;; --heal) HEALOK=1 ;; esac; done
# For the kiosk account (sudo): its file is read with its own rights (never a file of root it names), at most 64 KB.
# The second run that heals is started by this script itself (OTR_HEALING; sudo drops it from the kiosk's environment)
KIOSK=""; if otr_from_kiosk && [ -z "${OTR_HEALING+x}" ]; then
  KIOSK=1; KF=$(mktemp); trap 'rm -f "$KF"' EXIT
  # only a plain file: a link of the kiosk to another file is not followed (what it can read it can read anyway; the answer
  # of this script never carries a line of the file)
  [ -L "$F" ] && { echo "$L_BAD_NODATA"; exit 1; }
  setpriv --reuid="$SUDO_UID" --regid="${SUDO_GID:-$SUDO_UID}" --clear-groups -- head -c 65536 -- "$F" > "$KF" 2>/dev/null || { echo "$L_BAD_NODATA"; exit 1; }
  F=$KF
fi
has(){ grep -q "^$1=" "$F"; }
# value from the input file if present, else the current setting
get(){ if has "$1"; then kv "$1" "$F" | sed 's/^ *//; s/ *$//'; else cur "$1"; fi; }
# the saved value of a key, as the device has it now. The PIN hash is not in the settings files (otr_pin_hash)
cur(){ if [ "$1" = SETTINGS_PIN_SHA256 ]; then otr_pin_hash; else cfg "$1"; fi; }
# a value in lower case. printf, not echo: a value of "-n" or "-e" would otherwise vanish (POWER_ON_DAYS=-n was
# accepted as "all days" instead of being refused)
low(){ printf '%s\n' "$1" | tr 'A-Z' 'a-z'; }
onoff(){ case "$(low "$1")" in on|yes|true|1|si|sì|attivo|acceso) echo on ;; *) echo off ;; esac; }

# What each setting may hold: settings.schema, the file the manager checks with too (manager 1.2.0). The patterns
# (PAT), the lists of keys (LIST), and for each key its kind (KIND) and the rest of its line (ARGS), in the order of the file (SKEYS). Without
# the file nothing is saved: a check left out would let anything in.
declare -A PAT KIND ARGS MACRO LIST; SKEYS=()
[ -r "$OTR/settings.schema" ] || { echo "settings.schema missing"; exit 1; }
while IFS= read -r line || [ -n "$line" ]; do
  line=${line%$'\r'}
  case $line in
    ''|'#'*|'['*) ;;
    @*|%*|'&'*) n=${line%%[[:space:]]*}; r=${line#"$n"}; r=${r#"${r%%[![:space:]]*}"}
           case ${n:0:1} in @) PAT[${n:1}]=$r ;; %) MACRO[${n:1}]=$r ;; *) LIST[${n:1}]="${LIST[${n:1}]:+${LIST[${n:1}]} }$r" ;; esac ;;
    *) read -r k t r <<< "$line"; [ -z "${MACRO[$t]-}" ] || read -r t r <<< "${MACRO[$t]}"
       KIND[$k]=$t; ARGS[$k]=$r; SKEYS+=("$k") ;;
  esac
done < "$OTR/settings.schema"

ipok(){
  [[ $1 =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  local o; for o in "${BASH_REMATCH[@]:1}"; do [ "$o" -le 255 ] || return 1; done
}
ip2int(){ local a b c d; IFS=. read -r a b c d <<< "$1"; echo $(( (10#$a<<24) | (10#$b<<16) | (10#$c<<8) | 10#$d )); }
maskok(){ ipok "$1" || return 1; local m inv; m=$(ip2int "$1"); inv=$(( ~m & 0xFFFFFFFF )); [ "$m" -ne 0 ] && [ $(( inv & (inv + 1) )) -eq 0 ]; }
hostok(){ [[ $1 =~ ${PAT[host]} ]] && ! [[ $1 =~ ^[0-9]+$ ]]; }
# a DNS name: letters, digits, dots and hyphens, and the trailing dot of a fully qualified name as it is copied from
# DNS. Never an underscore (not a host name, whatever the record) and never a bare number (a truncated address).
nameok(){ [[ $1 =~ ${PAT[name]} ]]; }
# an IPv6 address as it is typed: hex groups separated by colons, one "::" at most and eight groups at most. Strict
# enough that a value with a stray colon (a mistyped name:port) is refused instead of passing as an address. It is not
# resolved here: a wrong address fails to connect and the sign-in screen says why.
ipv6ok(){ local a=$1 pre post g n=0
  [[ $a =~ ^[0-9A-Fa-f:]+$ ]] && [[ $a == *:* ]] && [ ${#a} -le 45 ] || return 1
  case "$a" in
    *::*)
      pre=${a%%::*}; post=${a#*::}
      [[ $post == *::* ]] && return 1
      for g in ${pre//:/ }; do [[ $g =~ ^[0-9A-Fa-f]{1,4}$ ]] || return 1; n=$((n + 1)); done
      for g in ${post//:/ }; do [[ $g =~ ^[0-9A-Fa-f]{1,4}$ ]] || return 1; n=$((n + 1)); done
      [ $n -le 6 ] ;;
    *)
      local -a G; IFS=: read -ra G <<< "$a"
      [ ${#G[@]} -eq 8 ] || return 1
      for g in "${G[@]}"; do [[ $g =~ ^[0-9A-Fa-f]{1,4}$ ]] || return 1; done ;;
  esac; }
# a name or an address, optionally :port (1-65535): the remote computer or broker, the fallbacks, the other computers.
# An IPv6 address may be written as it is (fd00::1) or in brackets with a port ([fd00::1]:3389): its own colons are not
# a port, so a value with more than one colon and no brackets is the address alone.
hostportok(){ local h=$1 p="" port=""
  case "$h" in
    \[*\]:*) port=1; p=${h##*]:}; h=${h%%\]:*}; h=${h#\[} ;;
    \[*\])   h=${h%\]}; h=${h#\[} ;;
    *:*)     case "${h#*:}" in
               *:*) ;;                                        # more than one colon: an IPv6 address, no port
               *)   port=1; p=${h##*:}; h=${h%:*} ;;          # one colon: name:port
             esac ;;
  esac
  [ -n "$h" ] || return 1
  { ipok "$h" || ipv6ok "$h" || nameok "$h"; } || return 1
  [ -n "$port" ] || return 0
  [[ $p =~ ^[0-9]{1,5}$ ]] && [ $((10#$p)) -ge 1 ] && [ $((10#$p)) -le 65535 ]; }
urlok(){ [[ $1 =~ ${PAT[url]} ]]; }
textok(){ ! [[ $1 =~ ${PAT[badtext]} ]] && [ ${#1} -le 200 ]; }
# a network and its prefix length: 192.0.2.0/24 (the VPN)
cidrok(){ local a=${1%/*} p=${1#*/}; [ "$p" != "$1" ] && ipok "$a" && [[ $p =~ ^[0-9]{1,2}$ ]] && [ "$p" -le 32 ]; }
# msg MESSAGE: the text of a message the schema names (the key of a text, said as $L_<key>)
msg(){ local v=L_$1; printf '%s' "${!v-}"; }
# err "KEYS" MESSAGE: a value not valid, about the settings KEYS. A value saved earlier and not changed now (a
# rule made stricter by an update, a value written by hand or by another version) would block every later save, and
# nothing in the dialog could clear it: such keys go to HEAL instead and are saved again with the project default
# (below), with --heal only. An error on a value changed now stays an error. OTR_HEALING: the second run, where
# nothing is healed.
# A key of the management folder is never healed, changed or not (the settings dialog sends it back as it is, with --heal): the
# central settings stay strict, the value is refused and the manager is told by central-apply.sh.
E=""; HEAL=""; WKEYLOST=""
changed(){ has "$1" && [ "$(get "$1")" != "$(cur "$1")" ]; }
# a key the management folder sets (a line of central-*.conf): never healed, see err()
central_key(){ grep -qE "^[[:space:]]*$1[[:space:]]*=" "$OTR_LIB"/central-*.conf 2>/dev/null; }
err(){ local k c=1
  if [ -n "$HEALOK" ] && [ -z "${OTR_HEALING+x}" ]; then
    for k in $1; do changed "$k" && { E+="- $2"$'\n'; return; }; central_key "$k" || c=""; done
    # a value the management folder sets is not the person's at the device to mend, nor the default's to replace: it is
    # left as it is and saved as it was (the folder is told by central-apply.sh, which refuses it: "REJECTED" event)
    [ -n "$c" ] && return
    HEAL+=" $1"; return
  fi
  # a real newline, printed with %s below: with \n and printf %b a backslash in a refused value (\c) cut every message
  # after it
  E+="- $2"$'\n'; }
declare -A V
declare -A WIFI_NEWKEY   # the keys of the other networks, filled by check_wifi

# --- the kiosk account (the settings dialog, the Wi-Fi page) may save only what its screen allows: with a PIN set, the
# PIN typed (SETTINGS_PIN=, checked here, never stored; the dialog checks it too, but sudo lets the kiosk run this
# without the dialog). The first start may answer its questions without one (language and keyboard, kind of setup,
# anonymous data: region_open, and SETUP and ANON_STATS while not chosen and no broker). With central settings, nothing the
# management folder sets, and none of the keys that decide who controls the device, changes from here.
# kiosk_gate: what the kiosk account may save, as said above; it ends the script itself when it may not
kiosk_gate(){ local KEYS FIRST LOCKED k
KSEC=${LIST[fixed]}
if [ -n "$KIOSK" ]; then
  KEYS=$(grep -oE '^[A-Z][A-Z0-9_]*=' "$F" | tr -d = | grep -vx SETTINGS_PIN | sort -u)
  FIRST=1; for k in $KEYS; do case $k in
    # only while the kiosk really asks them (its main loop): no broker yet, and not chosen by the device or its site
    SETUP) [ -z "$(cfg BROKER)" ] && [ -z "$(setup_kind)" ] || FIRST="" ;;
    ANON_STATS) [ -z "$(cfg BROKER)" ] && ! anon_decided || FIRST="" ;;
    LANGUAGE|KEYBOARD) region_open || FIRST="" ;;
    # the Screens button of the sign-in screen: the main screen and the order, by anyone when it is on
    DISPLAY_PRIMARY|DISPLAY_ORDER) [ "$(cfg SCREENS_BUTTON)" = on ] || FIRST="" ;;
    *) FIRST="" ;; esac; done
  PINOK=""
  if [ -z "$PRINT" ] && { [ -z "$KEYS" ] || [ -z "$FIRST" ]; }; then
    otr_pin_check "$(kv SETTINGS_PIN "$F")"
    case $? in 1) echo "$L_BAD_PIN_NEEDED"; exit 1 ;; 2) echo "$L_BAD_PIN_LOCKED"; exit 1 ;; esac
    PINOK=1
  fi
  if ls "$OTR_LIB"/central-*.conf >/dev/null 2>&1; then
    LOCKED=""
    # A device with a settings PIN: who has the PIN may change here what the management folder sets for it,
    # but never the keys of KSEC. Such a change is applied at once and kept in local-pending.conf: the manager reads it
    # from the device over SSH (checked by the device's own key) and writes it into the file of this device only, never
    # the settings of the site or of a group; until then central-apply.sh keeps it. The device never writes the folder.
    PENDK=""
    for k in $KSEC $(sed -n 's/^[[:space:]]*\([A-Z][A-Z0-9_]*\)[[:space:]]*=.*/\1/p' "$OTR_LIB"/central-*.conf 2>/dev/null | sort -u); do
      if [ "$k" = HOSTNAME ]; then has HOSTNAME && [ "$(get HOSTNAME)" != "$(hostname)" ] || continue   # not a stored key
      else changed "$k" || continue; fi
      # (never a password: the file of a device holds none of the device's own)
      # (and only with the PIN typed: what the Screens button saves without it stays refused when the folder sets it)
      if [ -n "$PINOK" ] && otr_pin_isset && [[ " $KSEC WIFI_PSK WIFI_PSK_2 WIFI_PSK_3 WIFI_PSK_4 " != *" $k "* ]]; then
        [[ " $PENDK " == *" $k "* ]] || PENDK+="${PENDK:+ }$k"; continue
      fi
      [[ " $LOCKED " == *" $k "* ]] || LOCKED+="${LOCKED:+ }$k"
    done
    [ -z "$LOCKED" ] || { ev "settings from the kiosk refused: set by the management folder or kept for it ($LOCKED)"; printf '%s\n' "$(otr_fmt "$L_BAD_CENTRAL_LOCKED" "$LOCKED")"; exit 1; }
  fi
fi
}

# --- the checks: one function for each part of the settings, called below in this order. Each reads its values (get), keeps them
# in their stored form in V and says what is wrong through err (the messages come out in the order of the calls).

# --- the keys settings.schema checks by itself: a choice, on/off, a number in a range, a text, a pattern. The others
# below, by hand (the network, the Wi-Fi, the lists, what depends on another key). These come first: the checks by hand
# use their values (SETUP, WIFI, WEB_BUTTON...)
check_schema(){ local k t a c n v m lo hi p; local -a C
for k in "${SKEYS[@]}"; do
  t=${KIND[$k]}; a=${ARGS[$k]}
  case $t in
    choice)
      # the first value when nothing matches (- = empty); "value=alias,alias"
      v=$(low "$(get "$k")"); read -ra C <<< "$a"; V[$k]=${C[0]%%=*}; [ "${V[$k]}" != - ] || V[$k]=""
      for c in "${C[@]}"; do
        n=${c%%=*}; [ "$n" != - ] || continue
        if [ "$v" = "$n" ] || { [ "$c" != "$n" ] && [[ ",${c#*=}," == *",$v,"* ]]; }; then V[$k]=$n; break; fi
      done ;;
    int)
      read -r m lo hi <<< "$a"; V[$k]=$(get "$k")
      { [[ ${V[$k]} =~ ^[0-9]{1,${#hi}}$ ]] && [ $((10#${V[$k]})) -ge "$lo" ] && [ $((10#${V[$k]})) -le "$hi" ]; } || err "$k" "$(msg "$m")" ;;
    text)
      V[$k]=$(get "$k"); textok "${V[$k]}" || err "$k" "$(msg "$a")" ;;
    *)
      # a pattern with the message of the device; with ? an empty value too. Without a message: checked by hand below
      p=${t%\?}; [ -n "$a" ] && [ -n "${PAT[$p]-}" ] || continue
      V[$k]=$(get "$k")
      { [ "$p" != "$t" ] && [ -z "${V[$k]}" ]; } || [[ ${V[$k]} =~ ${PAT[$p]} ]] || err "$k" "$(msg "$a")" ;;
  esac
done
}

# --- remote desktop
check_remote(){ local t
V[HOSTNAME]=$(get HOSTNAME); [ -z "${V[HOSTNAME]}" ] && V[HOSTNAME]=$(hostname)
hostok "${V[HOSTNAME]}" || err "HOSTNAME" "$L_BAD_HOSTNAME"
# without a domain the field is the remote computer, and the message says so: there is no broker
V[BROKER]=$(get BROKER)
if [ -n "${V[BROKER]}" ] && ! hostportok "${V[BROKER]}"; then
  if [ "${V[SETUP]:-$(setup_kind)}" = workgroup ]; then err "BROKER" "$L_BAD_PC ${V[BROKER]}"; else err "BROKER" "$L_BAD_BROKER ${V[BROKER]}"; fi
fi
V[BROKER_FALLBACK]=$(get BROKER_FALLBACK | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[BROKER_FALLBACK]}; do hostportok "$t" || err "BROKER_FALLBACK" "$L_BAD_FALLBACK $t"; done
V[WAKE_MAC]=$(get WAKE_MAC | tr 'A-F-' 'a-f:')
[ -z "${V[WAKE_MAC]}" ] || [[ ${V[WAKE_MAC]} =~ ^([0-9a-f]{2}:){5}[0-9a-f]{2}$ ]] || err "WAKE_MAC" "$L_BAD_WAKE_MAC"
V[CONNECTIONS]=$(get CONNECTIONS | tr -s " ,;" " " | sed "s/^ //; s/ $//")
for t in ${V[CONNECTIONS]}; do hostportok "$t" || err "CONNECTIONS" "$L_BAD_CONNECTIONS $t"; done
V[RDP_GATEWAY]=$(get RDP_GATEWAY | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
# RD Gateway: a name or an address, optionally :port (1-65535; 443 when there is none)
if [ -n "${V[RDP_GATEWAY]}" ] && ! hostportok "${V[RDP_GATEWAY]}"; then err "RDP_GATEWAY" "$L_BAD_RDP_GATEWAY ${V[RDP_GATEWAY]}"; fi
}

# the screen: native or WIDTHxHEIGHT; a scale of 100-200 in steps of 25, anything else auto
check_display(){ local ck key mods ok x; local -a P
V[DISPLAY_RESOLUTION]=$(low "$(get DISPLAY_RESOLUTION)" | tr -d ' ' | tr '*' 'x')
case "${V[DISPLAY_RESOLUTION]}" in ""|native|nativa|auto) V[DISPLAY_RESOLUTION]=native ;; esac
[ "${V[DISPLAY_RESOLUTION]}" = native ] || [[ ${V[DISPLAY_RESOLUTION]} =~ ^[1-9][0-9]{2,4}x[1-9][0-9]{2,4}$ ]] || err "DISPLAY_RESOLUTION" "$L_BAD_RESOLUTION"
case "$(get DISPLAY_SCALE | tr -d ' %')" in 100|125|150|175|200) V[DISPLAY_SCALE]=$(get DISPLAY_SCALE | tr -d ' %') ;; *) V[DISPLAY_SCALE]=auto ;; esac
# closing the session from the device: FreeRDP's bar, a key combination in FreeRDP's form (lower case, the
# modifiers in the order shift, ctrl, alt, super, then one key: "ctrl+alt+q"); Control, Win, Meta understood
ck=$(get SESSION_CLOSE_KEY | tr 'A-Z' 'a-z' | tr -d ' ')
V[SESSION_CLOSE_KEY]=""
if [ -n "$ck" ]; then
  IFS=+ read -ra P <<< "$ck"; key=${P[${#P[@]}-1]}; mods=" "; ok=1
  for x in "${P[@]:0:${#P[@]}-1}"; do
    case "$x" in shift|ctrl|alt|super) mods+="$x " ;; control) mods+="ctrl " ;; win|windows|meta) mods+="super " ;; *) ok="" ;; esac
  done
  # one key that is not itself a modifier, with Ctrl, Alt or Super (Shift alone would catch typing)
  case "$key" in shift|ctrl|control|alt|super|win|windows|meta) ok="" ;; esac
  { [[ $ck != *+ ]] && [[ $key =~ ^[a-z0-9_]+$ ]] && [[ $mods =~ \ (ctrl|alt|super)\  ]]; } || ok=""
  if [ -n "$ok" ]; then
    for x in shift ctrl alt super; do [[ $mods == *" $x "* ]] && V[SESSION_CLOSE_KEY]+="$x+"; done; V[SESSION_CLOSE_KEY]+=$key
  else err "SESSION_CLOSE_KEY" "$L_BAD_CLOSEKEY"; fi
fi
}

# --- USB
check_usb(){ 
V[USB_REDIRECT]=$(get USB_REDIRECT | tr -s ' ,;' ' ' | tr 'A-F' 'a-f' | sed 's/^ //; s/ $//')
[[ ${V[USB_REDIRECT]} =~ ^([0-9a-f]{4}:[0-9a-f]{4}( [0-9a-f]{4}:[0-9a-f]{4})*)?$ ]] || err "USB_REDIRECT" "$L_BAD_USBLIST"
V[USB_LOCAL]=$(get USB_LOCAL | tr -s ' ,;' ' ' | tr 'A-F' 'a-f' | sed 's/^ //; s/ $//')
[[ ${V[USB_LOCAL]} =~ ^([0-9a-f]{4}:[0-9a-f]{4}( [0-9a-f]{4}:[0-9a-f]{4})*)?$ ]] || err "USB_LOCAL" "$L_BAD_USBLIST"
# the badge readers (sign-in with a badge): their USB ids, as the lists above
V[BADGE_READER]=$(get BADGE_READER | tr -s ' ,;' ' ' | tr 'A-F' 'a-f' | sed 's/^ //; s/ $//')
[[ ${V[BADGE_READER]} =~ ^([0-9a-f]{4}:[0-9a-f]{4}( [0-9a-f]{4}:[0-9a-f]{4})*)?$ ]] || err "BADGE_READER" "$L_BAD_USBLIST"
}

# --- sign-in with a PIN or a badge: the domain controllers whose certificates the device accepts, DNS names
check_signin(){ local t
V[SIGNIN_KDCS]=$(get SIGNIN_KDCS | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[SIGNIN_KDCS]}; do nameok "$t" || err "SIGNIN_KDCS" "$L_BAD_SIGNIN_KDCS $t"; done
}

# --- network
check_network(){ local m t
V[IPADDR]=$(get IPADDR); V[NETMASK]=$(get NETMASK); V[GATEWAY]=$(get GATEWAY)
V[DNS1]=$(get DNS1); V[DNS2]=$(get DNS2)
if [ "${V[NETMODE]}" = static ]; then
  ipok "${V[IPADDR]}" || err "NETMODE IPADDR" "$L_BAD_IP"
  maskok "${V[NETMASK]}" || err "NETMODE NETMASK" "$L_BAD_NETMASK"
  ipok "${V[GATEWAY]}" || err "NETMODE GATEWAY" "$L_BAD_GATEWAY"
  if ipok "${V[IPADDR]}" && maskok "${V[NETMASK]}" && ipok "${V[GATEWAY]}"; then
    m=$(ip2int "${V[NETMASK]}")
    [ $(( $(ip2int "${V[IPADDR]}") & m )) -eq $(( $(ip2int "${V[GATEWAY]}") & m )) ] || err "NETMODE IPADDR NETMASK GATEWAY" "$L_BAD_SUBNET"
  fi
  ipok "${V[DNS1]}" || err "NETMODE DNS1" "$L_BAD_DNS_STATIC"
else
  # with DHCP the address fields stay as a reminder but are not used
  ipok "${V[IPADDR]}" || V[IPADDR]=""; maskok "${V[NETMASK]}" || V[NETMASK]=""; ipok "${V[GATEWAY]}" || V[GATEWAY]=""
  [ -z "${V[DNS1]}" ] || ipok "${V[DNS1]}" || err "DNS1" "$L_BAD_DNS1"
fi
[ -z "${V[DNS2]}" ] || ipok "${V[DNS2]}" || err "DNS2" "$L_BAD_DNS2"
V[NTP]=$(get NTP | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[NTP]}; do ipok "$t" || nameok "$t" || err "NTP" "$L_BAD_NTP $t"; done
# a time zone the image has: Europe/Amsterdam (empty = the one of the image)
V[TIMEZONE]=$(get TIMEZONE | tr -d " ")
[ -z "${V[TIMEZONE]}" ] || { [[ ${V[TIMEZONE]} =~ ^[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+){0,2}$ ]] && [ -f "/usr/share/zoneinfo/${V[TIMEZONE]}" ]; } || err "TIMEZONE" "$L_BAD_TZ ${V[TIMEZONE]}"
V[REPORT_INTERVAL]=$(get REPORT_INTERVAL | tr -d ' '); [ -z "${V[REPORT_INTERVAL]}" ] && V[REPORT_INTERVAL]=5
{ [[ ${V[REPORT_INTERVAL]} =~ ^[0-9]{1,2}$ ]] && [ $((10#${V[REPORT_INTERVAL]})) -ge 2 ] && [ $((10#${V[REPORT_INTERVAL]})) -le 30 ]; } || err "REPORT_INTERVAL" "$L_BAD_INTERVAL"
}

# --- VPN (vpn.sh). WireGuard needs the server, its key and the address of the device; OpenVPN its profile, which the
# manager sends over SSH (it is not a setting). Missing WireGuard settings are no error: VPN_ADDRESS is set per
# device, and a device without it reports "settings incomplete" instead of refusing the whole central configuration
check_vpn(){ local t
V[VPN_SERVER]=$(get VPN_SERVER | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
if [ -n "${V[VPN_SERVER]}" ] && ! hostportok "${V[VPN_SERVER]}"; then err "VPN_SERVER" "$L_BAD_VPN_SERVER ${V[VPN_SERVER]}"; fi
V[VPN_SERVER_KEY]=$(get VPN_SERVER_KEY | tr -d '[:space:]')
[ -z "${V[VPN_SERVER_KEY]}" ] || [[ ${V[VPN_SERVER_KEY]} =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$ ]] || err "VPN_SERVER_KEY" "$L_BAD_VPN_KEY"
V[VPN_ADDRESS]=$(get VPN_ADDRESS | tr -d '[:space:]')
[ -z "${V[VPN_ADDRESS]}" ] || cidrok "${V[VPN_ADDRESS]}" || err "VPN_ADDRESS" "$L_BAD_VPN_ADDRESS"
V[VPN_ROUTES]=$(get VPN_ROUTES | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[VPN_ROUTES]}; do cidrok "$t" || err "VPN_ROUTES" "$L_BAD_VPN_ROUTE $t"; done
V[VPN_DNS]=$(get VPN_DNS | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[VPN_DNS]}; do ipok "$t" || err "VPN_DNS" "$L_BAD_VPN_DNS $t"; done
}

# --- Wi-Fi: the key lives ONLY in the TPM or in a root-only file (lib/secrets.sh); an empty password keeps the saved one
check_wifi(){ local n s p
V[WIFI]=$(onoff "$(get WIFI)"); V[WIFI_SSID]=$(get WIFI_SSID)
V[WIFI_COUNTRY]=$(get WIFI_COUNTRY | tr 'a-z' 'A-Z'); [[ ${V[WIFI_COUNTRY]} =~ ^([A-Z]{2})?$ ]] || err "WIFI_COUNTRY" "$L_BAD_COUNTRY"
WPIN=$(kv WIFI_PSK "$F"); WHEX=""
if [ -n "$WPIN" ]; then
  if [[ $WPIN =~ ^[0-9a-fA-F]{64}$ ]]; then WHEX=$(low "$WPIN")
  elif [ "$(otr_bytes "$WPIN")" -ge 8 ] && [ "$(otr_bytes "$WPIN")" -le 63 ]; then WHEX=$(otr_wifi_psk "${V[WIFI_SSID]}" "$WPIN")
  else err "WIFI_PSK" "$L_BAD_WIFIPSK"; fi
  [ -n "${V[WIFI_SSID]}" ] || err "WIFI_PSK WIFI_SSID" "$L_BAD_WIFINOSSID"
fi
# SSID and passphrase lengths are bytes (the standard counts bytes; the image runs in UTF-8, where ${#x} counts characters)
BADSSID='["|\\]'
[ -z "${V[WIFI_SSID]}" ] || { [ "$(otr_bytes "${V[WIFI_SSID]}")" -le 32 ] && ! [[ ${V[WIFI_SSID]} =~ $BADSSID ]]; } || err "WIFI_SSID" "$L_BAD_SSID"
# the key already saved, valid only for the same network (a country change rewrites the file with it)
OLDHEX=$(wifi_saved_psk "${V[WIFI_SSID]}")
# Wi-Fi on without an adapter is not an error: a common configuration may enable Wi-Fi for every device,
# and apply.sh simply does nothing on the wired-only ones. Enterprise (peap, tls) needs no key: the 802.1X settings below
if [ "${V[WIFI]}" = on ]; then
  [ -n "${V[WIFI_SSID]}" ] || err "WIFI WIFI_SSID" "$L_BAD_SSID"
  command -v wpa_supplicant >/dev/null || err "WIFI" "$L_BAD_NOWPA"
  # no key for the network: an error when the Wi-Fi is set now. When it was on already (the key kept in the TPM no
  # longer readable) the other settings are saved, the Wi-Fi is left as it is and the dialog says to connect again
  if [ "${V[WIFI_SECURITY]}" = psk ] && [ -z "$WHEX" ] && [ -z "$OLDHEX" ]; then
    if [ -z "$HEALOK" ] || changed WIFI || changed WIFI_SSID || changed WIFI_SECURITY; then E+="- $L_BAD_WIFIMISSING ${V[WIFI_SSID]}"$'\n'
    else WKEYLOST=1; fi
  fi
fi
# the other networks of the settings: WIFI_SSID_2..4 with WIFI_PSK_2..4, WPA2-Personal (two buildings, a branch
# office); the keys as the main one's, only in the Wi-Fi file. A network without its key is an error when it is set
# now; one already there whose key is not readable is left out of the file (lib/eap.sh)
for n in 2 3 4; do
  s=$(get WIFI_SSID_$n); V[WIFI_SSID_$n]=$s
  [ -z "$s" ] || { [ "$(otr_bytes "$s")" -le 32 ] && ! [[ $s =~ $BADSSID ]]; } || err "WIFI_SSID_$n" "$L_BAD_SSID $s"
  p=$(sed -n "s/^WIFI_PSK_$n=//p" "$F" | head -1 | tr -d '\r')
  if [ -n "$p" ]; then
    if [[ $p =~ ^[0-9a-fA-F]{64}$ ]]; then WIFI_NEWKEY[$n]=$(low "$p")
    elif [ "$(otr_bytes "$p")" -ge 8 ] && [ "$(otr_bytes "$p")" -le 63 ]; then WIFI_NEWKEY[$n]=$(otr_wifi_psk "$s" "$p")
    else err "WIFI_PSK_$n" "$L_BAD_WIFIPSK"; fi
    [ -n "$s" ] || err "WIFI_PSK_$n WIFI_SSID_$n" "$L_BAD_WIFINOSSID"
  fi
  if [ -n "$s" ] && [ -z "${WIFI_NEWKEY[$n]:-}" ] && changed "WIFI_SSID_$n" && [ -z "$(wifi_saved_psk "$s")" ]; then
    err "WIFI_SSID_$n" "$L_BAD_WIFIMISSING $s"
  fi
done
}

# --- 802.1X: on the cable (DOT1X, dot1x.sh) and for Wi-Fi Enterprise, one block of settings (lib/eap.sh). The password
# lives ONLY in the TPM or a root-only file, like the Wi-Fi key; an empty one keeps the saved one. A missing password,
# certificate or CA file is no error: the manager sends them later, and the device reports what is missing.
check_8021x(){ local t
V[EAP_CA]=$(get EAP_CA)
case "$(low "${V[EAP_CA]}")" in ''|system) V[EAP_CA]=system ;; *) [[ ${V[EAP_CA]} =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.crt$ ]] || err "EAP_CA" "$L_BAD_EAP_CA" ;; esac
V[EAP_SERVER_NAME]=$(get EAP_SERVER_NAME | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[EAP_SERVER_NAME]}; do nameok "$t" || err "EAP_SERVER_NAME" "$L_BAD_EAP_SERVER $t"; done
EPW=$(kv EAP_PASSWORD "$F")
OLDEPW=$(head -1 "$(secret_path eap-password)" 2>/dev/null)
[ "$(otr_bytes "$EPW")" -le 256 ] || err "EAP_PASSWORD" "$L_BAD_EAP_PASSWORD"
{ [ "${V[DOT1X]}" != off ] || { [ "${V[WIFI]}" = on ] && [ "${V[WIFI_SECURITY]}" != psk ]; }; } && ! command -v wpa_supplicant >/dev/null && err "DOT1X WIFI WIFI_SECURITY" "$L_BAD_NOWPA_8021X"
}

# --- management
# account of the management folder: the user in the settings, the password ONLY in the TPM or a root-only file, like the
# Wi-Fi key; an empty password keeps the saved one. DOMAIN\user, user@domain, or user (then the domain is DOMAIN).
# Without MGMT_USER the file is left as it is (e.g. the smb.cred built into the image).
check_management(){ 
CRED=$(secret_path smb.cred)
MPW=$(kv MGMT_PASSWORD "$F")
OLDPW=$(kv password "$CRED")
[ "$(otr_bytes "$MPW")" -le 256 ] || err "MGMT_PASSWORD" "$L_BAD_MGMT_PASSWORD"
[ -n "$MPW" ] && [ -z "${V[MGMT_USER]}" ] && err "MGMT_PASSWORD MGMT_USER" "$L_BAD_MGMT_NOUSER"
# from the kiosk (sudo), without a password typed now, the saved one stays with the saved server: the kiosk may name any
# server in MGMT_SHARE, and report.sh would mount it with the saved account. Saves as root (central-apply.sh moves the
# folder, the devices follow with their saved account) are not asked.
if otr_from_kiosk && [ -z "$MPW" ] && [ -n "$OLDPW" ] && [ -n "${V[MGMT_SHARE]}" ] &&
   [ "$(smb_share_server "${V[MGMT_SHARE]}")" != "$(smb_share_server "$(cfg MGMT_SHARE)")" ]; then err "MGMT_SHARE MGMT_PASSWORD" "$L_BAD_MGMT_SHARE_NOPASSWORD"; fi
[ -n "${V[MGMT_USER]}" ] && [ -z "$MPW" ] && [ -z "$OLDPW" ] && err "MGMT_USER" "$L_BAD_MGMT_NOPASSWORD"
[ "${V[UPDATE_FROM]}" = share ] && [ -z "${V[MGMT_SHARE]}" ] && err "UPDATE_FROM MGMT_SHARE" "$L_BAD_UPDATE_SHARE"
V[UPDATE_TO]=$(low "$(get UPDATE_TO)")
case "${V[UPDATE_TO]}" in ''|latest|ultima|ultimo) V[UPDATE_TO]=latest ;; *) [[ ${V[UPDATE_TO]} =~ ^[0-9a-z._-]+$ ]] || err "UPDATE_TO" "$L_BAD_UPDATE_TO" ;; esac
V[UPDATE_MAJOR]=$(low "$(get UPDATE_MAJOR)"); [ -z "${V[UPDATE_MAJOR]}" ] || [[ ${V[UPDATE_MAJOR]} =~ ^[0-9a-z._-]+$ ]] || err "UPDATE_MAJOR" "$L_BAD_UPDATE_TO"
V[UPDATE_IGNORE]=$(low "$(get UPDATE_IGNORE)"); [ -z "${V[UPDATE_IGNORE]}" ] || [[ ${V[UPDATE_IGNORE]} =~ ^[0-9a-z._-]+$ ]] || err "UPDATE_IGNORE" "$L_BAD_UPDATE_TO"
V[UPDATE_HOURS]=$(get UPDATE_HOURS | tr -d ' '); [ -z "${V[UPDATE_HOURS]}" ] || [[ ${V[UPDATE_HOURS]} =~ ^([01]?[0-9]|2[0-3])-([01]?[0-9]|2[0-4])$ ]] || err "UPDATE_HOURS" "$L_BAD_UPDATE_HOURS"
# (the same hour twice would leave no hour to install in)
[[ ${V[UPDATE_HOURS]} =~ ^([0-9]+)-([0-9]+)$ ]] && [ $((10#${BASH_REMATCH[1]})) = $((10#${BASH_REMATCH[2]})) ] && err "UPDATE_HOURS" "$L_BAD_UPDATE_HOURS"
anon_known "$(get ANON_STATS)" || err "ANON_STATS" "$L_BAD_ANON_STATS"
V[ANON_STATS]=$(anon_level "$(get ANON_STATS)")
case "$(low "$(get CAMERA_MAX)")" in 720*|hd) V[CAMERA_MAX]=720p ;; 1080*|fhd|fullhd) V[CAMERA_MAX]=1080p ;; max|massima|maximum) V[CAMERA_MAX]=max ;; *) V[CAMERA_MAX]=auto ;; esac
}

# --- web button and kiosk page
check_web(){ local t
case "${V[WEB_BUTTON]}" in app|browser) [ -n "${V[WEB_URL]}" ] || err "WEB_BUTTON WEB_URL" "$L_BAD_WEBURL_NEEDED" ;; esac
V[WEB_ALLOW]=$(get WEB_ALLOW | tr -s ' ,;' ' ' | sed 's/^ //; s/ $//')
for t in ${V[WEB_ALLOW]}; do urlok "$t" || err "WEB_ALLOW" "$L_BAD_WEBALLOW $t"; done
[ "${V[WEB_BUTTON]}" = kiosk ] && [ -z "${V[KIOSK_URL]}" ] && err "WEB_BUTTON KIOSK_URL" "$L_BAD_KIOSKURL_NEEDED"
# a browser its maker does not build for this architecture (lib/browsers.sh: Chrome and Edge are amd64 only)
if [ -n "${V[BROWSER]}" ]; then . "$OTR/lib/browsers.sh"; bro_names "$(otr_arch)" | grep -qx "${V[BROWSER]}" || err "BROWSER" "$L_BAD_BROWSER_ARCH"; fi
}

# --- power schedule
check_power(){ local d
d=$(get POWER_ON_DAYS); [ -z "$(printf '%s' "$d" | tr -d '1-7 ,;')" ] || err "POWER_ON_DAYS" "$L_BAD_DAYS"
V[POWER_ON_DAYS]=$(printf '%s' "$d" | tr -cd '1-7' | fold -w1 | sort -u | tr -d '\n'); [ -z "${V[POWER_ON_DAYS]}" ] && V[POWER_ON_DAYS]=1234567
}

# --- look and language
# of the image or of the management folder; two letters with no file (a language of the folder not there yet,
# or refused): English, so the rest of the settings is not rejected for it (report.sh says it in the events)
check_look(){ local k
V[LANGUAGE]=$(low "$(get LANGUAGE)"); LANGLOST=""
if [[ ${V[LANGUAGE]} =~ ^[a-z]{2}$ ]]; then otr_lang_file "${V[LANGUAGE]}" >/dev/null || { LANGLOST=${V[LANGUAGE]}; V[LANGUAGE]=en; }
else err "LANGUAGE" "$L_BAD_LANGUAGE"; fi
for k in BG_TOP BG_BOTTOM; do V[$k]=$(get $k); [[ ${V[$k]} =~ ^#[0-9a-fA-F]{6}$ ]] || err "$k" "$L_BAD_COLOR $k"; done
# The PIN hash: the salted form only. The plain SHA-256 of the oldest settings is not taken on a save any more (a short PIN is
# reversed in seconds from it); one already on the device, not changed now, stays valid until the right PIN upgrades it.
V[SETTINGS_PIN_SHA256]=$(low "$(get SETTINGS_PIN_SHA256)")
PINRE='^(pbkdf2-sha256:[0-9]{4,7}:[0-9a-f]{32}:[0-9a-f]{64})?$'; PINPLAIN='^[0-9a-f]{64}$'
[[ ${V[SETTINGS_PIN_SHA256]} =~ $PINRE ]] || { [[ ${V[SETTINGS_PIN_SHA256]} =~ $PINPLAIN ]] && ! changed SETTINGS_PIN_SHA256; } || err "SETTINGS_PIN_SHA256" "$L_BAD_PIN"
}

kiosk_gate
# the second run that heals (below) is not the kiosk's: the keys the first one found changed with the PIN come with it
[ -n "${OTR_HEALING+x}" ] && PENDK=${OTR_HEALING_PENDK-}
# these come first: the checks by hand use the values of the schema ones (SETUP, WIFI, WEB_BUTTON...)
check_schema
check_remote
check_display
check_usb
check_signin
check_network
check_vpn
check_wifi
check_8021x
check_management
check_web
check_power
check_look

if [ -n "$E" ]; then printf '%s' "$E"; exit 1; fi
# saved values not valid any more: once more with the project default in their place (a default that is not valid
# either is then an error, as any other)
if [ -n "$HEAL" ]; then
  H=$(mktemp); grep -vE "^($(printf '%s\n' $HEAL | sort -u | paste -sd '|'))=" "$F" > "$H"
  for k in $(printf '%s\n' $HEAL | sort -u); do echo "$k=$(kv "$k" "$OTR_DEFAULTS")" >> "$H"; done
  OTR_HEALING="$(printf '%s\n' $HEAL | sort -u | paste -sd ' ')" OTR_HEALING_KIOSK="$KIOSK" OTR_HEALING_PENDK="${PENDK-}" \
    "$BASH" "$0" "$H" ${PRINT:+--print}; r=$?; rm -f "$H"; exit $r
fi
for k in "${SKEYS[@]}"; do [ "${KIND[$k]}" != int ] || V[$k]=$((10#${V[$k]})); done
if [ -n "$PRINT" ]; then
  # the kiosk account (wifi.sh checking before a try) needs only the answer valid or not: no value, no hash of a
  # secret (a hash without salt is a password to guess offline)
  # (OTR_HEALING_KIOSK: the second run that heals, started by this script; sudo drops it from the kiosk's environment)
  [ -z "$KIOSK" ] && [ -z "${OTR_HEALING_KIOSK:-}" ] || exit 0
  for k in $(cfg_keys); do echo "$k=${V[$k]}"; done
  # secrets as a hash: central-apply.sh compares them, nobody can read them back (the kiosk user may run this)
  hs(){ [ -n "$1" ] && printf '%s' "$1" | sha256sum | cut -c1-64; }
  # (an enterprise network has no key: a WIFI_PSK left in the central files must not look like a change at every run)
  if [ "${V[WIFI_SECURITY]}" = psk ]; then echo "WIFI_PSK=$(hs "${WHEX:-$OLDHEX}")"; else echo "WIFI_PSK="; fi
  for n in 2 3 4; do s=${V[WIFI_SSID_$n]}; echo "WIFI_PSK_$n=$( [ -n "$s" ] && hs "${WIFI_NEWKEY[$n]:-$(wifi_saved_psk "$s")}")"; done
  echo "MGMT_PASSWORD=$(hs "${MPW:-$OLDPW}")"
  echo "EAP_PASSWORD=$(hs "${EPW:-$OLDEPW}")"
  exit 0
fi

# --- save: the device file holds the choices of THIS device, not a copy of the site file and the defaults. A key is
# stored when its value differs from what the site file and the defaults already give (cfg_base), and dropped when it
# stops differing. The settings dialog sends every field back, and storing them all would freeze all of them into the device
# file: from then on a new site.conf (a newer image, the settings the manager writes) would have no effect on that device, and a
# value the site file had got wrong would become the device's own. ANON_STATS always: its presence says
# the question of the first start was answered. Here-string, not a process substitution: this runs as root on a device
# where /dev/fd may not be there (a chroot, an early boot), and a missing /dev/fd would lose every stored key.
mkdir -p "$OTR_ETC" 2>/dev/null
# The PIN hash is a file of root (lib/common.sh), never a line of the settings file that the kiosk account reads: when it is
# set now or the device has one of its own, it is stored when it differs from what the site gives, and dropped when it stops differing.
if has SETTINGS_PIN_SHA256 || [ -e "$OTR_PIN" ]; then
  if [ "${V[SETTINGS_PIN_SHA256]}" = "$(otr_pin_base)" ]; then rm -f "$OTR_PIN"
  elif ! otr_pin_write "$OTR_PIN" "${V[SETTINGS_PIN_SHA256]}"; then printf '%s\n' "$(otr_fmt "$L_BAD_WRITE" "$OTR_PIN")"; exit 1; fi
fi
declare -A OUT
[ -f "$OTR_CONF" ] && while IFS='=' read -r k v; do [ -n "$k" ] && OUT[$k]=$v; done <<< "$(grep -E '^[A-Z][A-Z0-9_]*=' "$OTR_CONF")"
for k in $(cfg_keys); do
  [ "$k" = HOSTNAME ] && continue
  [ "$k" = SETTINGS_PIN_SHA256 ] && continue   # not in this file: below
  # not being set now and not in the device file: it keeps following the site file and the defaults
  { has "$k" || [ -n "${OUT[$k]+x}" ]; } || continue
  if [ "$k" != ANON_STATS ] && [ "${V[$k]}" = "$(cfg_base "$k")" ]; then unset "OUT[$k]"; else OUT[$k]=${V[$k]}; fi
done
# A write that fails must be said, not swallowed: with a read-only or full filesystem (an ext4 that remounted itself
# read-only after an I/O error, a full overlay) everything here failed and the script still ended with 0, so the dialog
# said "settings saved" while nothing was on the disk and the settings came back as before at the next start.
T=$(mktemp "$OTR_ETC/.conf.XXXXXX" 2>/dev/null)
if [ -z "$T" ]; then printf '%s\n' "$(otr_fmt "$L_BAD_WRITE" "$OTR_ETC")"; exit 1; fi
# "true" closes the block: without it the status of the group is the status of the last test in the loop, which is false
# whenever the last setting is not set, and a save that wrote everything said it could not write
if ! { echo "# Settings of this device, written by save-config.sh. See /opt/openthinrdp/defaults.conf."
  for k in $(cfg_keys); do [ -n "${OUT[$k]+x}" ] && echo "$k=${OUT[$k]}"; done; true; } > "$T"; then
  rm -f "$T"; printf '%s\n' "$(otr_fmt "$L_BAD_WRITE" "$OTR_ETC")"; exit 1
fi
chmod 644 "$T"; sync "$T" 2>/dev/null
mv -f "$T" "$OTR_CONF" 2>/dev/null || { rm -f "$T"; printf '%s\n' "$(otr_fmt "$L_BAD_WRITE" "$OTR_CONF")"; exit 1; }
# changes made with the PIN over the management folder (above): their values, as stored, for the manager
if [ -n "${PENDK:-}" ]; then
  PF=$OTR_LIB/local-pending.conf; PT=$(mktemp "$OTR_LIB/.pending.XXXXXX")
  { grep -vE "^($(tr ' ' '|' <<< "$PENDK"))=" "$PF" 2>/dev/null; for k in $PENDK; do echo "$k=${V[$k]}"; done; } > "$PT"
  chmod 600 "$PT"; mv -f "$PT" "$PF"
  ev "settings changed with the PIN over the management folder, kept for the file of this device in the folder: $PENDK"
  printf '%s\n' "NOTE: $(otr_fmt "$L_PENDING_FOR_MANAGER" "$PENDK")"
fi

# the 802.1X password (before the Wi-Fi file, which holds it for an enterprise network)
if [ -n "$EPW" ] && [ "$EPW" != "$OLDEPW" ]; then
  mkdir -p "$EAP_DIR"; NP=$(mktemp); chmod 600 "$NP"; printf '%s\n' "$EPW" > "$NP"; secret_store eap-password "$NP"
fi
# Wi-Fi (lib/eap.sh): the file is written with the new key, or with the saved one of the same network (country
# changed); for an enterprise network with the 802.1X settings
wifi_conf_update "$WHEX"
# account of the management folder (only with MGMT_USER: otherwise the file of the image stays)
if [ -n "${V[MGMT_USER]}" ]; then
  smb_account "${V[MGMT_USER]}" "${V[DOMAIN]}"
  NC=$(mktemp "$OTR_ETC/.cred.XXXXXX"); chmod 600 "$NC"
  { echo "username=$SMB_U"; echo "password=${MPW:-$OLDPW}"; [ -n "$SMB_D" ] && echo "domain=$SMB_D"; } > "$NC"
  if cmp -s "$NC" "$CRED"; then rm -f "$NC"; else secret_store smb.cred "$NC"; fi
fi
# hostname, and /etc/hosts always matching it (otherwise sudo and X look the name up on the network)
H=${V[HOSTNAME]}
[ "$(hostname)" != "$H" ] && { hostnamectl set-hostname "$H" 2>/dev/null || hostname "$H"; }
DOM=$(low "${V[DOMAIN]}")
if [[ $DOM == *.* ]]; then L=$(printf '127.0.1.1\t%s.%s\t%s' "$H" "$DOM" "$H"); else L=$(printf '127.0.1.1\t%s' "$H"); fi
if grep -q '^127\.0\.1\.1' /etc/hosts; then sed -i "s/^127\.0\.1\.1.*/$L/" /etc/hosts; else echo "$L" >> /etc/hosts; fi
# the three that put the settings to work: when one fails (apply.sh gives up when another run does not end in time) the
# settings are saved all the same, and the person is told that they are not all in use yet
APPLYFAIL=""
"$OTR/browser-policy.sh" || APPLYFAIL="$APPLYFAIL browser-policy.sh"
"$OTR/schedule.sh" alarm || APPLYFAIL="$APPLYFAIL schedule.sh"         # power-on alarm reprogrammed at once with the new times
"$OTR/apply.sh" now || APPLYFAIL="$APPLYFAIL apply.sh"
if [ -n "$APPLYFAIL" ]; then ev "settings: saved, but not all of them are in use yet:$APPLYFAIL failed"; printf '%s\n' "NOTE: $L_BAD_APPLY"; fi
# what the person saving should know (the dialog shows the lines starting with "NOTE: ")
if [ -n "${OTR_HEALING:-}" ]; then
  ev "settings: saved values not valid any more, back to the project default: $OTR_HEALING"
  printf '%s\n' "NOTE: $(otr_fmt "$L_BAD_HEALED" "$OTR_HEALING")"
fi
[ -z "$LANGLOST" ] || ev "settings: language $LANGLOST has no file on this device (not in the image, not in config\\lang of the management folder): English"
if [ -n "$WKEYLOST" ]; then
  ev "settings: the Wi-Fi key of ${V[WIFI_SSID]} is not readable on this device (TPM: $(secret_mode)), other settings saved"
  printf '%s\n' "NOTE: $(otr_fmt "$L_BAD_WIFIKEYLOST" "${V[WIFI_SSID]}")"
fi
exit 0
