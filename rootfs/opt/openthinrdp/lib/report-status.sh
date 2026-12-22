# The status of this device (report.sh writes it to $OUT, then copies it to status\<hostname>.txt of the management
# folder): KEY=value lines for the manager, then the last errors and events. Part of report.sh: sourced there only, after the address, the adapter and the session of the device are known.
CAM=$(usb_dev_id /dev/video0)
MON=$(for c in /sys/class/drm/card*-*; do [ "$(cat "$c/status" 2>/dev/null)" = connected ] && printf '%s %s  ' "$(basename "$c" | cut -d- -f2-)" "$(head -1 "$c/modes")"; done)
TEMP=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)
FAILED=$(systemctl --failed --no-legend --plain 2>/dev/null | awk '{print $1}' | tr '\n' ' ')
NERR=$(journalctl -b -p err --no-pager -q 2>/dev/null | wc -l)
INUSE="no session"; [ $INS = 1 ] && { ss -uanp 2>/dev/null | grep -q xfreerdp3 && INUSE=udp || INUSE=tcp; }
# as a service there is no HOME, and without it xfreerdp3 prints nothing ("KNOWN_PATH_HOME is nullptr")
HOME=${HOME:-/root} xfreerdp3 --buildconfig 2>/dev/null | grep -q 'WITH_RDPEUDP=ON' || INUSE="$INUSE, FreeRDP without UDP"

# one KEY=value line: a name from outside (USB, DMI, a network) with a line break in it adds no line of its own
line(){ local s="$*"; printf '%s\n' "${s//[[:cntrl:]]/}"; }
{
  line "UPDATED=$(date '+%Y-%m-%d %H:%M:%S')"
  # the same moment in UTC: the manager may be in another time zone than the device (the ISO is built with Etc/UTC)
  line "UPDATED_UTC=$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  line "HOSTNAME=$H"
  line "IP=${IPC:-none}"
  line "MAC=$(cat "/sys/class/net/$IF/address" 2>/dev/null)"
  line "NIC=$IF"
  line "NETWORK=$(cfg NETMODE)"
  line "GATEWAY=$(ip -4 route show default 2>/dev/null | awk '{print $3}' | head -1)"
  line "DNS=$(awk '/^nameserver/{printf "%s ", $2}' /etc/resolv.conf)"
  line "DEFAULT_USER=$(cfg DEFAULT_USER)"
  line "SESSION=$([ $INS = 1 ] && echo "active${SU:+ ($SU)}" || echo none)"
  # the server the session runs on: the session host or the VM after the broker's redirect (kiosk.vm, written by the
  # watchdog of the kiosk: address:port), by its name in the DNS when it has one. The manager shows it without reading
  # the brokers. Read as data: an address only, the name only of the letters of a host name.
  if [ $INS = 1 ]; then SA=$(kread kiosk.vm 80 | head -1); SA=${SA%:*}; SA=${SA#[}; SA=${SA%]}
    if [[ $SA =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ || $SA =~ ^[0-9a-fA-F:]{2,39}$ ]]; then
      SN=$(timeout 3 getent hosts "$SA" 2>/dev/null | awk '{print $2; exit}'); [[ $SN =~ ^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$ ]] || SN=""
      line "SESSION_SERVER=${SN:-$SA}"
    fi
  fi
  line "TRANSPORT=$(cfg TRANSPORT) (in use: $INUSE)"
  line "TIME_SYNC=$(timedatectl show -p NTPSynchronized --value 2>/dev/null)"
  line "UPTIME=$(uptime -p | sed 's/^up //')"
  line "BOOT_TIME=$(systemd-analyze 2>/dev/null | head -1 | sed 's/.*= //')"
  line "MONITORS=${MON:-none}"
  line "WEBCAM=${CAM:-none}"
  line "USB=$(for d in /sys/bus/usb/devices/[0-9]*-[0-9]*; do [ -f "$d/idVendor" ] && [ "$(cat "$d/bDeviceClass")" != 09 ] && printf '%s:%s %s; ' "$(cat "$d/idVendor")" "$(cat "$d/idProduct")" "$(cat "$d/product" 2>/dev/null)"; done)"
  # the peripherals by kind, for the manager (the device page, and the notice when a required one is gone):
  # <kind> <vendor:product> <name>; kind from the class of the device or of its first interface
  line "PERIPHERALS=$(for d in /sys/bus/usb/devices/[0-9]*-[0-9]*; do [ -f "$d/idVendor" ] || continue
    c=$(cat "$d/bDeviceClass"); [ "$c" = 09 ] && continue; [ "$c" = 00 ] || [ "$c" = ef ] && c=$(cat "$d"/*:1.0/bInterfaceClass 2>/dev/null | head -1)
    case "$c" in 07) k=printer ;; 0e) k=camera ;; 01) k=audio ;; 08) k=storage ;; 0b) k=smartcard ;; 02|0a) k=serial ;; 03) k=input ;; e0) k=wireless ;; ff) k=serial ;; *) k=other ;; esac
    [ "$c" = ff ] && ! ls -d "$d"/*:1.0/ttyUSB* >/dev/null 2>&1 && k=other
    printf '%s %s:%s %s; ' "$k" "$(cat "$d/idVendor")" "$(cat "$d/idProduct")" "$(cat "$d/product" 2>/dev/null | tr -d ';')"; done)"
  # the hardware, for the inventory of the manager (the serial number only root reads)
  line "HW_MODEL=$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null) $(cat /sys/class/dmi/id/product_name 2>/dev/null)"
  line "HW_SERIAL=$(cat /sys/class/dmi/id/product_serial 2>/dev/null)"
  line "BIOS=$(cat /sys/class/dmi/id/bios_version 2>/dev/null) $(cat /sys/class/dmi/id/bios_date 2>/dev/null)"
  # what a Dell does when the power comes back (dell-wmi-sysman, read without the BIOS password): Off = it stays off,
  # and the alarm of POWER_ON_TIME goes with the power
  F=/sys/class/firmware-attributes/dell-wmi-sysman/attributes
  [ "$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null)" = "Dell Inc." ] && { [ -d $F ] || modprobe -q dell-wmi-sysman 2>/dev/null; }
  [ -r $F/AcPwrRcvry/current_value ] && line "FW_AC_RECOVERY=$(cat $F/AcPwrRcvry/current_value)"
  # the session now (the watchdog of the kiosk session writes it every ~5 s): latency and what comes in
  # the kiosk account writes the file and this runs as root: numbers only, checked before any arithmetic (bash would
  # run a $(...) hidden in an array index of a value)
  Q=(); read -r -a Q <<< "$(kread kiosk.quality 256)"; QN=0; for x in "${Q[@]:0:7}"; do [[ $x =~ ^(0|[1-9][0-9]{0,14})$ ]] && QN=$((QN + 1)); done
  [ $QN = 7 ] && [ $INS = 1 ] && [ "${Q[0]}" -gt 0 ] && line "SESSION_QUALITY=$(( Q[1] / Q[0] / 10 )).$(( Q[1] / Q[0] % 10 )) ms $(( (Q[4] - Q[3]) * 8 / 1000 / (Q[6] > 0 ? Q[6] : 1) )) kbit/s"
  # the keyboard: the one of the settings (KEYBOARD, else the usual one of the language), and the layout X really has,
  # as the kiosk found it after setting it (kiosk.kbd, written by the kiosk account: a layout name or nothing). The manager shows a device whose keys are not the ones set.
  line "KEYBOARD=$(otr_keyboard)"
  KX=$(kread kiosk.kbd 64 | head -1); [[ $KX =~ ^[a-z][a-z0-9_,-]{0,40}$ ]] && line "KEYBOARD_X=$KX"
  # the scheduled jobs (schedule.sh): <id>=<result> <when>, the last of each
  # (no job run yet: no file, and no error in the journal every 5 minutes)
  line "JOBS=$([ -r "$OTR_LIB/jobs-last" ] && tr '\n' ' ' < "$OTR_LIB/jobs-last")"
  line "TEMPERATURE=$(( ${TEMP:-0} / 1000 )) C"
  line "DISK_FREE=$(df -h / | awk 'NR==2{print $4}')"
  line "RAM=$(free -m | awk '/^Mem/{print $3" / "$2" MB"}')"
  # how busy the processor is: the load of the last 5 minutes over its cores (100% = every core busy), e.g. 12% (0.48 / 4)
  line "CPU_LOAD=$(awk -v n="$(nproc 2>/dev/null || echo 1)" '{n = n > 0 ? n : 1; printf "%d%% (%s / %d)", $2 * 100 / n + 0.5, $2, n}' /proc/loadavg)"
  line "FAILED_UNITS=${FAILED:-none}"
  line "SYSTEM_ERRORS=$NERR"
  line "FREERDP=$(dpkg-query -W -f '${Version}' libfreerdp-client3-3 2>/dev/null)"
  line "SOFTWARE=$(cat "$OTR/VERSION" 2>/dev/null)"
  line "UPDATE_VERSION=$(cat "$OTR_LIB/update-version" 2>/dev/null || echo none)"
  line "CENTRAL_CONFIG=$(cat "$OTR_LIB/central-status" 2>/dev/null || echo 'never read')"
  # settings changed here with the PIN over the management folder: the keys only; the manager reads their values
  # from the device itself over SSH, never from this file (any device of the folder could write one in its name)
  line "LOCAL_PENDING=$(sed -n 's/^\([A-Z][A-Z0-9_]*\)=.*/\1/p' "$OTR_LIB/local-pending.conf" 2>/dev/null | tr '\n' ' ' | sed 's/ $//')"
  line "UPDATE_FROM=$(cfg UPDATE_FROM)"
  # which signatures the updates from the folder need, and the site key this device has (its fingerprint): the
  # manager shows which devices have not got the site key yet
  line "UPDATE_KEY=$(cfg UPDATE_KEY)"
  line "UPDATE_TO=$(cfg UPDATE_TO)"
  line "SITE_KEY=$(key_fingerprint "$OTR_ETC/update-key.asc" 2>/dev/null || echo none)"
  # the post-quantum keys (ML-DSA-65, their SHA-256) and where a post-quantum signature is required by now
  # (lib/common.sh pq_check): the manager sends the site one to the devices that report another or none
  line "SITE_KEY_PQ=$(pq_fingerprint "$OTR_PQ_SITE" 2>/dev/null || echo none)"
  line "PROJECT_KEY_PQ=$(pq_fingerprint "$OTR_PQ_PROJECT" 2>/dev/null || echo none)"
  line "PQ_REQUIRED=$(pq_required)"
  # the VPN: its state, and the WireGuard public key to add as a peer on the server (never the private one)
  line "VPN=$("$OTR/vpn.sh" status 2>/dev/null)"
  [ "$(cfg VPN)" = wireguard ] && line "VPN_PUBLIC_KEY=$("$OTR/vpn.sh" pubkey 2>/dev/null)"
  # 802.1X on the cable, adapter by adapter: authenticated, failed (why), no authenticator, incomplete, or off
  line "DOT1X=$("$OTR/dot1x.sh" status 2>/dev/null)"
  # the account of the management folder (never the password): the manager checks what it may write there
  MA=$(kv username "$CRED"); MD=$(kv domain "$CRED")
  case "$MA" in *\\*|*@*) MD="" ;; esac
  line "MGMT_ACCOUNT=${MD:+$MD\\}${MA:-none}"
  line "GROUP=$(cat "$OTR_LIB/central-group-name" 2>/dev/null)"
  # logo and background picture: image = the image's own, common = config\branding\, device = config\branding\<hostname>\
  BRS=$(tr '\n' ' ' < "$OTR_LIB/branding/source" 2>/dev/null); BRS=${BRS% }
  line "BRANDING=${BRS:-logo=image splash=image}"
  # status of the software updates, whatever the source (the name is kept for the manager)
  line "SHARE_UPDATE=$(cat "$OTR_LIB/update/status" 2>/dev/null || echo 'never checked')"
  # last real unattended-upgrade run (dry runs discarded) and last run that installed something
  UL=/var/log/unattended-upgrades/unattended-upgrades.log; UU=""
  [ -f $UL ] && UU=$(awk 'function close_run(){ if(t!=""&&v){c=t; if(n)a=t" ("n" packages)"} }
              /Starting unattended upgrades script/{close_run(); t=$1" "substr($2,1,8); v=1; n=0; next}
              /dry-run/{v=0}
              /Packages that will be upgraded:/{n=NF-8}
              END{close_run(); print (c?c:"never") "|" (a?a:"never")}' $UL)
  line "SECURITY_UPDATES=$(cfg SECURITY_UPDATES)"
  line "ANON_STATS=$(cfg ANON_STATS)"
  line "REPORT_INTERVAL=$(cfg_num REPORT_INTERVAL 5)"
  # where the folder password, the Wi-Fi key and the SSH host keys are kept: tpm, or file (no TPM)
  line "SECRETS=$(secret_mode)"
  line "LAST_UPDATE_CHECK=${UU%%|*}" | sed 's/=$/=never/'
  line "LAST_UPDATE=${UU#*|}" | sed 's/=$/=never/'
  line "REBOOT_REQUIRED=$([ -f /run/reboot-required ] && echo yes || echo no)"
  # Wi-Fi (the key never leaves the device: only network, signal, address)
  # (Enterprise: the method, and what is missing while it cannot connect)
  WLI=$(wifi_nics | head -1); WSEC=$(cfg WIFI_SECURITY); WE=""
  . "$OTR/lib/eap.sh"
  case "$WSEC" in peap|tls) WE=" (802.1X $(echo "$WSEC" | tr a-z A-Z)$(eap_warning | sed 's/^/, /'))" ;; esac
  if [ -z "$WLI" ]; then line "WIFI_STATUS=no adapter"
  elif iw dev "$WLI" link 2>/dev/null | grep -q Connected; then
    L=$(iw dev "$WLI" link)
    line "WIFI_STATUS=connected to $(echo "$L" | sed -n 's/^[[:space:]]*SSID: //p' | tr -d '\000-\037')$WE, signal $(echo "$L" | sed -n 's/^[[:space:]]*signal: //p'), IP $(ip -4 -o addr show dev "$WLI" | awk '{print $4}')"
  elif [ "$(cfg WIFI)" = on ]; then
    WM=""; [ -n "$WE" ] && WM=$(eap_missing "$WSEC")
    line "WIFI_STATUS=on but NOT connected ($(cfg WIFI_SSID))$WE${WM:+: 802.1X settings incomplete, $WM}"
  else line "WIFI_STATUS=off"; fi
  # the networks it knows, by name only (never a key): the main one, the other ones of the settings, its own
  WN=$(for n in 2 3 4; do cfg WIFI_SSID_$n; done | grep . | paste -sd '|' | sed 's/|/, /g')
  WK=$(wifi_known_names | grep . | paste -sd '|' | sed 's/|/, /g')
  WMN=$(cfg WIFI_SSID); WP=()
  [ -n "$WMN" ] && WP+=("main: $WMN"); [ -n "$WN" ] && WP+=("settings: $WN"); [ -n "$WK" ] && WP+=("device: $WK")
  line "WIFI_NETWORKS=$(printf '%s|' "${WP[@]}" | sed 's/|$//; s/|/; /g')"
  SVA=$(cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null)
  line "NEXT_POWER_ON=$([ -n "$SVA" ] && date -d "@$SVA" '+%a %d/%m %H:%M' || echo none)"
  # signing in with a PIN or a badge (signin-key.sh status): the TPM, its lockout, the fingerprint key (broken: the
  # manager enrols everybody again), the wrong ones in a row, blocked, and who is enrolled here as ID:KIND:USER (never a
  # secret, never a fingerprint)
  SST=$("$OTR/signin-key.sh" status 2>/dev/null)
  for k in tpm lockout fp fails blocked; do line "SIGNIN_${k^^}=$(sed -n "s/^$k=//p" <<< "$SST")"; done
  line "SIGNIN_PEOPLE=$(sed -n 's/^person=//p' <<< "$SST" | awk '{print $1":"$2":"$3}' | paste -sd' ')"
  # effective settings, for the management tool: CFG_<KEY>=value. Never the Wi-Fi key; the PIN only as
  # "(set)": the folder is readable by many and the hash of a short PIN is reversed in no time
  for k in $(cfg_keys); do
    case $k in
      HOSTNAME) ;;
      SETTINGS_PIN_SHA256) line "CFG_$k=$(otr_pin_isset && echo '(set)')" ;;
      *) line "CFG_$k=$(cfg "$k")" ;;
    esac
  done
  echo
  echo "--- last system errors (current boot)"
  journalctl -b -p err --no-pager -q -o short 2>/dev/null | tail -5
  echo
  echo "--- last events"
  tail -n 15 "$OTR_EVENTS" 2>/dev/null
} > "$OUT.new"
# whole, for whoever reads it meanwhile (the settings of the kiosk, the manager over SSH)
mv -f "$OUT.new" "$OUT"
