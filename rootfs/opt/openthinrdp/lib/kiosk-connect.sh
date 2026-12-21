# Around a session of the kiosk: why it ended (exit codes, the computer still on), what the user is shown (errors,
# help), the timing helpers, the broker picked, the computer woken and waited for, the sessions elsewhere.
# Part of kiosk.sh; sourced by kiosk.sh only, before kiosk-session.sh.
# --- session ------------------------------------------------------------------------------------
# xfreerdp3 exit codes (measured with FreeRDP 3.31-3.33): 12 = Disconnect or Sign out from the Start menu,
# 1 = VM shut down or restarted, disconnected by an administrator, or (Windows 11) session taken over from another
# device: vm_alive tells them apart, 147 = network lost, 5 = session taken
# over from another device (inside a session the exit code is the ERRINFO code).
# Only DELIBERATE endings lead to the shutdown page; everything else reconnects on its own. A VM that shuts down is
# one of them, as with code 1: 255 with the error info of vm_going (the broker would start it again). A VM that
# restarts comes back by itself: the kiosk reconnects and waits for it.
reason(){ case "$1" in
  0) echo "closed" ;; 1) echo "VM shut down or disconnected by an administrator" ;; 2) echo "disconnected by an administrator" ;;
  3) echo "idle timeout" ;; 5) echo "session opened from another device" ;;
  11|12) echo "user disconnect or sign out" ;; 137) echo "killed (watchdog or kill -9)" ;; 147) echo "network lost" ;;
  255) case "$(vm_going)" in shutdown) echo "VM shutting down" ;; restart) echo "VM restarting" ;; *) echo "error 255" ;; esac ;;
  *) echo "error $1" ;; esac; }
# Windows 11 ends a session with 255 when its VM shuts down or restarts: the server's error info 0x19 (shutting down)
# or 0x1A (rebooting), MS-RDPBCGR 2.2.5.1.1, which FreeRDP 3.34 does not name ("ERRINFO_UNKNOWN [0x00010019]",
# the same code for Shut down and Restart from the Start menu and for a shutdown
# by Windows itself; without telling them apart the kiosk reconnects and the broker starts the VM again). Prints
# shutdown or restart, or nothing.
vm_going(){
  if grep -a -q 'ERRINFO_UNKNOWN \[0x00010019\]' "$OTR_KRUN/kiosk.log" 2>/dev/null; then echo shutdown
  elif grep -a -q 'ERRINFO_UNKNOWN \[0x0001001A\]' "$OTR_KRUN/kiosk.log" 2>/dev/null; then echo restart; fi; }
deliberate(){ case "$1" in 0|1|2|3|11|12) return 0 ;; 255) [ "$(vm_going)" = shutdown ] ;; *) return 1 ;; esac; }
# Why FreeRDP ended this session, for the event of a drop (" - text", or nothing): its last connection error
# (ERRCONNECT_/ERRINFO_), else its last error that is not the noise of the channels closing behind it. Plain "last
# ERROR" would name a smart card channel failing after the UDP tunnel broke down.
last_error(){ local l
  l=$(grep -a '\[ERROR\]' "$OTR_KRUN/kiosk.log" 2>/dev/null | grep -a -E 'ERRCONNECT_|ERRINFO_' | tail -1)
  [ -n "$l" ] || l=$(grep -a '\[ERROR\]' "$OTR_KRUN/kiosk.log" 2>/dev/null | grep -a -v -E 'CHANNEL_RC_BAD|VirtualChannelWriteEx|LIBUSB_ERROR|QueryContextAttributes' | tail -1)
  l=${l##*\] - }; l=${l//$'\r'/}; l=${l:0:160}; [ -n "$l" ] && echo " - $l"; return 0; }
# The event of a failed attempt (uses the locals of session). Up to the closing parenthesis the manager reads it
# (user, broker, code, where): keep it as it is. After it, for vm, in words that the broker did answer, and the
# error last_error picks. The text is not the first error line (the Kerberos notice FreeRDP logs at every
# sign-in), and "attempt 1 on one broker failed, attempt 2 on the other one opened" must not read as a broker fault while
# the VM is still starting.
# shellcheck disable=SC2154  # att and ec are locals of session() (kiosk-session.sh), which calls this
attempt_failed(){ local a="" srv="" e; { read -r a srv < "$OTR_KRUN/kiosk.srv"; } 2>/dev/null
  [ "$srv" = "$B" ] && srv=""
  e=$(last_error); e=${e# - }; e=${e#\[*\]: }
  if [ "$LAST_ERR" = vm ]; then e="the broker${srv:+ $srv} answered, the virtual machine was not ready${e:+ - $e}"; fi
  echo "attempt $att for $U on $B failed after ${d}s (code $ec, $LAST_ERR): ${e:-no error logged}"; }
# The VM of the session (the watchdog writes its address:port while connected: a PC behind port forwarding answers
# on another port than 3389) still accepts RDP, twice 5 s apart: it is not shutting down or restarting.
# Through an RD Gateway the connection is to the gateway, and the VM cannot be reached to ask: code 1 then counts
# as an ending, as with a VM that does not answer.
vm_alive(){ local a="" p v; cfgv v RDP_GATEWAY; [ -n "$v" ] && return 1
  { read -r a < "$OTR_KRUN/kiosk.vm"; } 2>/dev/null; [ -n "$a" ] || return 1
  read -r a p <<< "$(host_port "$a")"
  sleep 3; tcp_open "$a" "$p" 3 2>/dev/null || return 1
  sleep 5; tcp_open "$a" "$p" 3 2>/dev/null; }
# The desktop of the user really on the screen, not only the window: Windows opens its text input channel
# (TextInput_ServerToClientDVC) when the user's shell starts, 1-2 s after the desktop shows; at once when the
# session was already open. The window itself opens with the welcome screen, or the screen of an update that
# Windows finishes before the desktop. On Windows 11 this holds after a start, a sign-in, a sign-in
# cut by a restart (never opened) and a return into an open session.
# shell_check: the channel was opened in this session ($OTR_KRUN/kiosk.shell).
# shell_learn, when the session ends: its VM (address:port of kiosk.vm, written by the watchdog) goes to the
# list of the VMs that open it (SHELLSEEN, kept across restarts: the first session of the day matters most).
# shell_known: the VM of this session is on that list. Only there does a missing channel mean that the desktop
# was not ready; a server that never opens it keeps the rules without it. Not through an RD Gateway: the address
# is the gateway's, the same for every VM behind it.
shell_vm(){ local a="" v; cfgv v RDP_GATEWAY; [ -z "$v" ] || return 1
  { read -r a < "$OTR_KRUN/kiosk.vm"; } 2>/dev/null; [ -n "$a" ] && echo "$a"; }
shell_check(){
  [ -f "$OTR_KRUN/kiosk.shell" ] && return 0
  grep -a -q 'TextInput_ServerToClientDVC' "$OTR_KRUN/kiosk.log" 2>/dev/null || return 1
  : > "$OTR_KRUN/kiosk.shell"; }
shell_learn(){ local v; shell_check && v=$(shell_vm) || return 0
  grep -qxF -- "$v" "$SHELLSEEN" 2>/dev/null || echo "$v" >> "$SHELLSEEN"; }
shell_known(){ local v; v=$(shell_vm) && grep -qxF -- "$v" "$SHELLSEEN" 2>/dev/null; }
# Is the user already connected from ANOTHER thin client? Based on the thin clients' own reports
# (report.sh writes $OTR_LIB/sessions-elsewhere: user|hostname|IP, only reports sent in the last 10 minutes),
# NOT on the Windows sessions: a disconnected session stays on the VM and would warn at every return.
# A list older than 15 minutes (management folder unreachable) is ignored. Prints "hostname (IP)" or nothing.
session_elsewhere(){ local f=$OTR_LIB/sessions-elsewhere u t a h i
  [ -f "$f" ] && t=$(stat -c %Y "$f" 2>/dev/null) && [ $(( EPOCHSECONDS - t )) -le 900 ] || return 0
  u=${1,,}; u=${u##*\\}; u=${u%%@*}
  while IFS='|' read -r a h i _; do [ "$a" = "$u" ] && { echo "$h${i:+ ($i)}"; return 0; }; done < "$f"
  return 0; }
# Why an attempt failed, to tell the user. Broker down or port closed = 141, broker name not resolved = 140,
# and in both cases the log has NO authentication line; if it has one, the broker answered and the VM is missing.
#   net = no address or gateway   dns = broker name not found   broker = no broker answers   vm = broker ok, no desktop
err_class(){
  case "$1" in 139|140) echo dns; return ;; esac
  if grep -qiE 'credssp|nla|license|ntlm|messageChannel|activation|redirect' "$OTR_KRUN/kiosk.log" 2>/dev/null; then echo vm; return; fi
  case "$1" in 131|133|141|142|143|147|150) echo broker ;; *) echo other ;; esac; }
# the check on a screen that says what is being checked (connect_diag, lib/netif.sh, takes up to ~15 s): prints its word
diag_screen(){ local f=$OTR_KRUN/kiosk.diag w="" t
  rm -f "$f"
  printf -v t "$L_HX_CHECKING" "$1"
  { trap '' PIPE; echo 15; connect_diag "$1" > "$f"; echo 100; } 2>/dev/null | ui message --progress --icon=busy \
     --heading="$(plain "$L_HX_CHECK_T")" --text="$(plain "$t")" >/dev/null
  { read -r w < "$f"; } 2>/dev/null
  if [[ $w =~ ^[a-z-]+$ ]]; then echo "$w"; else echo rdp-answers; fi; }
# The help to connect, with one PC (no domain; the live USB stick too): what the check found, the steps
# for that case, and a QR code to the same help on the site, to read on a phone. help_screen WORD HOST MODE
#   connect   after a failed connection: 10 = try again, 11 = change the address, anything else = back
#   setup     right after the address was saved: 10 = check again, 11 = back to the settings, anything else = go on
#   password  the sign-in refused: OK only
help_screen(){ local d=$1 h=$2 m=$3 p t s; local -a b
  read -r _ p <<< "$(host_port "$h")"
  case "$d" in
    name)     printf -v t "$L_HX_NAME_T" "$h"; s=$L_HX_NAME ;;
    off)      printf -v t "$L_HX_OFF_T" "$h"; s=$L_HX_OFF ;;
    rdp-off)  printf -v t "$L_HX_RDPOFF_T" "$h"; printf -v s "$L_HX_RDPOFF" "$p" ;;
    far)      printf -v t "$L_HX_FAR_T" "$h"; printf -v s "$L_HX_FAR" "$p" ;;
    password) t=$L_C_INVALID; s=$L_HX_PASSWORD ;;
    *)        d=rdp-answers; printf -v t "$L_HX_OTHER_T" "$h"; printf -v s "$L_HX_OTHER" "${LAST_EC:-?}" ;;
  esac
  # the easiest way first: the program for the PC (Prepare the PC) checks and fixes it, and says what to type here
  s="$L_HX_TOOL\n\n$s"
  case "$m" in
    setup)    b=(--button="$L_HX_CONTINUE:0" --button="$L_HX_RECHECK:10" --button="$L_HX_CHANGE:11" --primary=11 --default=11) ;;
    password) b=(--button="$L_OK:0" --primary=0 --default=0) ;;
    *)        b=(--button="$L_BACK_LOGIN:0" --button="$L_HX_CHANGE:11" --button="$L_HX_RETRY:10" --primary=10 --default=10) ;;
  esac
  # a connection that works after this help is counted as such (the event at the next desktop)
  [ "$m" = setup ] || echo "$d" > "$OTR_KRUN/kiosk.helped"
  ev "connection help shown ($m): $d"
  host_read
  ui message --icon=error --heading="$(plain "$t")" --text="$(plain "$s")" --image="$OTR/help/qr-$d.png" \
     --note="$(plain "$L_HX_QR")" --small="$(printf "$L_HOST_IP" "$HOSTN" "$(ipv4)")" "${b[@]}"; }
err_title(){ case "$1" in net|noaddr) echo "$L_E_NET" ;; dns) echo "$L_E_DNS" ;; broker) echo "$L_E_BROKER" ;; vm) echo "$L_E_VM" ;; udp) echo "$L_E_UDP" ;; *) echo "$L_E_OTHER" ;; esac; }
# final message after the last attempt: what happened and what to do. Stays 60 s (or until OK).
show_err(){ local cl=$1 u=$2 before=${3-} t="" sup h p b bf
  # with one PC nobody else is there to call: the help on the site instead
  cfgv sup SUPPORT_TEXT; [ -z "$sup" ] && { [ "$SETUP_KIND" = domain ] && sup=$L_CALL_SUPPORT || sup=$L_HX_SITE; }
  cfgv b BROKER; cfgv bf BROKER_FALLBACK
  h=${CONN:-$b}; read -r _ p <<< "$(host_port "$h")"
  # what the check found (connect_diag), said precisely; with a domain: for its IT support
  case "$DIAG" in
    name)    cl=dns ;;
    off)     printf -v t "$L_DX_OFF" "$h"; t+="\n$sup" ;;
    rdp-off) printf -v t "$L_DX_RDPOFF" "$h" "$p"; t+="\n$sup" ;;
    far)     printf -v t "$L_DX_FAR" "$h" "$p"; t+="\n$sup" ;;
  esac
  if [ -z "$t" ]; then case "$cl" in
    net)    t="$L_T_NET" ;;
    noaddr) t="$L_T_NOADDR\n$sup" ;;
    # the computer of this connection: the one chosen on the sign-in screen (CONN), else the broker or remote computer
    # (the message names the computer of this connection, not always BROKER)
    dns)    printf -v t "$L_T_DNS" "${CONN:-$b}"; t+="\n$sup" ;;
    broker) printf -v t "$L_T_BROKER" "${CONN:-$b $bf}"; t+="\n$sup" ;;
    vm)     printf -v t "$L_T_VM" "$u"; t+="\n$sup" ;;
    udp)    t="$L_T_UDP\n$sup" ;;
    *)      printf -v t "$L_T_OTHER" "$LAST_EC"; t+="\n$sup" ;;
  esac; fi
  ui message --icon=error --heading="$(plain "${before:+$before - }$(err_title "$cl")")" --text="$(plain "$t")" \
     --small="$(footer)" --timeout=60 --button="$L_OK:0" --primary=0 --default=0; }
duration(){ [ "$1" -lt 120 ] && echo "$1 s" || echo "$(( $1 / 60 )) min"; }
# tenths of a second (or of a millisecond) written as 12.3
tenths(){ echo "$(( $1 / 10 )).$(( $1 % 10 ))"; }
# the time now in tenths of a second (as date +%s%1N), and in milliseconds, without starting date. EPOCHREALTIME has
# the decimal separator of the locale (a comma in it_IT): every non-digit taken out
t10(){ local _t10=${EPOCHREALTIME//[!0-9]/}; printf -v "$1" '%s' "$(( 10#$_t10 / 100000 ))"; }
tms(){ local _tms=${EPOCHREALTIME//[!0-9]/}; printf -v "$1" '%s' "$(( 10#$_tms / 1000 ))"; }
# ms10 VAR MS: a time in ms as ss writes it ("12.345") in tenths of a ms, rounded (as awk printf "%d", r * 10 + 0.5)
ms10(){ local _m10i=${2%%.*} _m10f=""; [[ $2 == *.* ]] && _m10f=${2#*.}; _m10f=${_m10f}00
  if [[ $_m10i =~ ^[0-9]+$ && ${_m10f:0:2} =~ ^[0-9]{2}$ ]]; then printf -v "$1" '%s' "$(( 10#$_m10i * 10 + 10#${_m10f:0:1} + (10#${_m10f:1:1} >= 5) ))"
  else printf -v "$1" 0; fi; }
# The quality of a session, sampled by the watchdog every ~5 s into $OTR_KRUN/kiosk.quality ("<samples> <latency sum>
# <latency max> <bytes in at the start> <bytes in now> <peak kbit/s> <seconds> <1: over UDP>", latency in tenths of a
# ms): one event at its end, read by the manager (Experience)
quality_event(){ local q; read -r -a q < "$OTR_KRUN/kiosk.quality" 2>/dev/null || return 0; rm -f "$OTR_KRUN/kiosk.quality"
  [ "${q[0]:-0}" -ge 6 ] || return 0
  ev "session quality of $1: latency $(tenths $(( q[1] / q[0] ))) ms (max $(tenths "${q[2]}") ms), $(( (q[4] - q[3]) * 8 / 1000 / (q[6] > 0 ? q[6] : 1) )) kbit/s average (peak ${q[5]} kbit/s), $(duration "${q[6]}"), over $([ "${q[7]:-0}" = 1 ] && echo UDP || echo TCP)"; }
# bytes received by the network adapters (not lo), into VAR
rx_bytesv(){ local _rxl _rxn=0 _rxs=0 _rxi; local -a _rxw
  while IFS= read -r _rxl; do
    _rxn=$((_rxn + 1)); [ $_rxn -gt 2 ] || continue
    _rxl=${_rxl#"${_rxl%%[! ]*}"}; _rxi=${_rxl%%:*}; [ "$_rxi" = lo ] && continue
    read -ra _rxw <<< "${_rxl#*:}"; [[ ${_rxw[0]-} =~ ^[0-9]+$ ]] && _rxs=$((_rxs + _rxw[0]))
  done < /proc/net/dev
  printf -v "$1" '%s' "$_rxs"; }
# Broker for attempt n: the first 2 on BROKER, then in turn on BROKER_FALLBACK, so one broken broker
# does not lock anybody out while DNS round robin keeps sending half of the devices to it
pick_broker(){ local n=$1 ha=$2 v k; local -a f; cfgv v BROKER_FALLBACK; read -ra f <<< "$v"
  if [ "$n" -le 2 ] || [ ${#f[@]} -eq 0 ]; then echo "$ha"; else k=$(( (n - 3) % ${#f[@]} )); echo "${f[k]}"; fi; }

# The broker answers but the virtual machine refuses the desktop: it is restarting or installing an update. One
# wait of 20 s on a screen with Cancel, then the caller tries again; the attempts do not count meanwhile. Uses the
# locals of session (U, vmwait, vmlog). Returns 1 when the user cancels or after 20 minutes of waiting in total.
# Without the screens of ui.py the 20 s are waited all the same.
vm_wait(){ local now=$EPOCHSECONDS m rc t
  if [ "$vmwait" -eq 0 ]; then vmwait=$now; vmlog=$now; txt=$L_P_VMWAIT_T
    ev "desktop of $U not ready: the broker answers, the virtual machine does not (restarting or updating): waiting up to 20 min"; fi
  m=$(( (now - vmwait) / 60 ))
  [ $(( now - vmwait )) -ge 1200 ] && { ev "desktop of $U still not ready after $m min: giving up"; return 1; }
  [ $(( now - vmlog )) -ge 300 ] && { vmlog=$now; ev "desktop of $U: still waiting for the virtual machine ($m min)"; }
  printf -v t "$L_P_VMWAIT" "$m"
  ui message --icon=busy --heading="$(plain "$L_P_VMWAIT_T")" --text="$(plain "$t")" \
     --timeout=20 --button="$L_CANCEL:1" --primary=1 --default=1
  rc=$?
  [ $rc = 1 ] && { ev "waiting for the desktop of $U cancelled by the user after $m min"; return 1; }
  [ $rc = "$UI_NONE" ] && sleep 20
  return 0; }

# The desktop opened: the password is remembered (REMEMBER_PASSWORD=on, the default user only: remember.sh decides;
# nothing asked of sudo when the setting is off), and in a workgroup the MAC address of the PC is learnt for
# Wake-on-LAN, when it is on this network (no gateway)
remember_ok(){ ( local r w b m
  cfgv r REMEMBER_PASSWORD; [ "$r" = on ] && printf '%s' "$2" | sudo -n "$OTR/remember.sh" store "$1"
  [ "$SETUP_KIND" = workgroup ] && [ -n "$3" ] || exit 0
  cfgv w WAKE_MAC; [ -z "$CONN" ] && [ -n "$w" ] && exit 0
  ip route get "$3" 2>/dev/null | grep -q ' via ' && exit 0
  m=$(ip neigh show "$3" 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="lladdr") print $(i+1)}' | head -1)
  cfgv b BROKER
  [ -n "$m" ] && sudo -n "$OTR/remember.sh" mac "${CONN:-$b}" "$m" ) >/dev/null 2>&1 & }
# MAC address to wake HOST: WAKE_MAC for the main computer, else the one learnt for it
wake_mac(){ local m="" b; cfgv b BROKER; [ "$1" = "$b" ] && cfgv m WAKE_MAC
  # the same name rule as remember.sh mac, which writes the file: a name with a "/" never has one
  [ -n "$m" ] || { [[ $1 == */* ]] || read -r m < "$OTR_LIB/wake/$1"; } 2>/dev/null
  # only a real MAC address goes on (a typo in WAKE_MAC would send nothing and say it waits)
  [[ $m =~ ^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$ ]] || { [ -n "$m" ] && ev "Wake-on-LAN: '$m' is not a MAC address, nothing sent"; m=""; }
  echo "$m"; }
# the computers of the sign-in screen, in a workgroup: the main one and the others (CONNECTIONS), "a|b|c"
conn_hosts(){ local b c h o=""; local -a a; local -A s=()
  [ "$SETUP_KIND" = workgroup ] || return 0; cfgv c CONNECTIONS; [ -n "$c" ] || return 0; cfgv b BROKER
  read -ra a <<< "$b $c"
  for h in "${a[@]}"; do [ -n "${s[$h]+x}" ] && continue; s[$h]=1; o+="${o:+|}$h"; done
  echo "$o"; }
# Wake-on-LAN, in a workgroup: the PC does not answer on its RDP port -> magic packet, then a wait (WAKE_WAIT, with
# Cancel) until it answers. 1 = cancelled by the user. No MAC, or a domain: nothing to do.
wake_pc(){ local h port mac w t0 rc b t wolx=
  [ "$SETUP_KIND" = workgroup ] || return 0
  cfgv b BROKER; h=${CONN:-$b}; mac=$(wake_mac "$h"); [ -n "$mac" ] || return 0
  read -r h port <<< "$(host_port "$h")"
  tcp_open "$h" "$port" 2 2>/dev/null && return 0
  w=$(cfg_num WAKE_WAIT 120); t0=$EPOCHSECONDS
  ev "$h does not answer on port $port: Wake-on-LAN to $mac, waiting up to $w s"
  while [ $(( EPOCHSECONDS - t0 )) -lt "$w" ]; do
    python3 - "$mac" <<'WOL' 2>/dev/null || { [ -n "$wolx" ] || ev "Wake-on-LAN: the packet could not be sent to $mac"; wolx=1; }
import socket, sys
m = bytes.fromhex(sys.argv[1].replace(':', ''))
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for p in (9, 7): s.sendto(b'\xff' * 6 + m * 16, ('255.255.255.255', p))
WOL
    printf -v t "$L_P_WAKE" "$h"
    ui message --icon=busy --heading="$(plain "$L_P_WAKE_T")" --text="$(plain "$t")" \
       --timeout=10 --button="$L_CANCEL:1" --primary=1 --default=1
    rc=$?
    [ $rc = 1 ] && { ev "Wake-on-LAN wait cancelled by the user"; return 1; }
    [ $rc = "$UI_NONE" ] && sleep 10
    tcp_open "$h" "$port" 2 2>/dev/null && { ev "$h woke up after $(( EPOCHSECONDS - t0 )) s"; sleep 5; return 0; }
  done
  ev "$h still not answering after $w s: connecting anyway"; return 0; }

# What ss sees of FreeRDP ($fp), for the watch of the session. Read by the shell from one ss each time (not up to
# six ss, each through grep, awk and sed, every 5 s of every session).
#   ss_peers: SSPEERS = the address:port of its established TCP connections
#   ss_scan:  SSE = 1 it has an established TCP connection; SSP = the peer of the last one; SSR = its round trip time
#             (ms, the " rtt:" of ss -i, not the last "rtt:" on the line, which is minrtt or rcv_rtt);
#             SSQ = the bytes waiting unread in its sockets, TCP and UDP; SSU = 1 it has a UDP socket
# shellcheck disable=SC2154  # fp is a local of the function that calls this (kiosk-session.sh)
ss_peers(){ local l a; SSPEERS=()
  while read -r _ _ _ a l; do [[ $l == *"pid=$fp,"* ]] && SSPEERS+=("$a"); done < <(ss -tnpH state established 2>/dev/null); }
ss_scan(){ local l cur=""; local -a w
  SSE=0 SSQ=0 SSU=0 SSR="" SSP=""
  while IFS= read -r l; do
    if [[ $l != [[:space:]]* ]]; then
      cur=""
      [[ $l == *"pid=$fp,"* ]] || continue
      read -ra w <<< "$l"
      [[ ${w[2]-} =~ ^[0-9]+$ ]] && SSQ=$((SSQ + w[2]))
      case "${w[0]-}" in
        udp) SSU=1 ;;
        tcp) [ "${w[1]-}" = ESTAB ] && { SSE=1; SSP=${w[5]-}; cur=1; } ;;
      esac
    elif [ -n "$cur" ] && [[ $l =~ [[:space:]]rtt:([0-9.]+) ]]; then SSR=${BASH_REMATCH[1]}
    fi
  done < <(ss -tuainpH 2>/dev/null); }
