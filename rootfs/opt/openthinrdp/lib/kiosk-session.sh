# A session of the kiosk: the computer woken and waited for, the connection, its watch (window, desktop, quality,
# latency), the reconnections and how it ends.
# Part of kiosk.sh (0.4.3: the one file of 2100 lines split by what each part does, the code moved as it was);
# sourced by kiosk.sh only, after its state (the variables at its top) and the other libraries.
# --- session ------------------------------------------------------------------------------------
# xfreerdp3 exit codes (measured with FreeRDP 3.31-3.33): 12 = Disconnect or Sign out from the Start menu,
# 1 = VM shut down or restarted, disconnected by an administrator, or (Windows 11) session taken over from another
# device: vm_alive tells them apart, 147 = network lost, 5 = session taken
# over from another device (inside a session the exit code is the ERRINFO code).
# Only DELIBERATE endings lead to the shutdown page; everything else reconnects on its own.
reason(){ case "$1" in
  0) echo "closed" ;; 1) echo "VM shut down or disconnected by an administrator" ;; 2) echo "disconnected by an administrator" ;;
  3) echo "idle timeout" ;; 5) echo "session opened from another device" ;;
  11|12) echo "user disconnect or sign out" ;; 137) echo "killed (watchdog or kill -9)" ;; 147) echo "network lost" ;; *) echo "error $1" ;; esac; }
deliberate(){ case "$1" in 0|1|2|3|11|12) return 0 ;; *) return 1 ;; esac; }
# Why FreeRDP ended this session, for the event of a drop (" - text", or nothing): its last connection error
# (ERRCONNECT_/ERRINFO_), else its last error that is not the noise of the channels closing behind it. Plain "last
# ERROR" named a smart card channel failing after the UDP tunnel broke down (measured 13/10/2026).
last_error(){ local l
  l=$(grep -a '\[ERROR\]' "$OTR_KRUN/kiosk.log" 2>/dev/null | grep -a -E 'ERRCONNECT_|ERRINFO_' | tail -1)
  [ -n "$l" ] || l=$(grep -a '\[ERROR\]' "$OTR_KRUN/kiosk.log" 2>/dev/null | grep -a -v -E 'CHANNEL_RC_BAD|VirtualChannelWriteEx|LIBUSB_ERROR|QueryContextAttributes' | tail -1)
  l=${l##*\] - }; l=${l//$'\r'/}; l=${l:0:160}; [ -n "$l" ] && echo " - $l"; return 0; }
# The event of a failed attempt (uses the locals of session). Up to the closing parenthesis the manager reads it
# (user, broker, code, where): keep it as it is. After it, for vm, in words that the broker did answer, and the
# error last_error picks. Before, the text was the first error line, the Kerberos notice FreeRDP logs at every
# sign-in, and "attempt 1 on one broker failed, attempt 2 on the other one opened" read as a broker fault while
# the VM was still starting (09/12/2026).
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
# Windows finishes before the desktop. Measured 09/12/2026 on Windows 11: after a start, a sign-in, a sign-in
# cut by a restart (never opened) and a return into an open session.
# shell_check: the channel was opened in this session ($OTR_KRUN/kiosk.shell).
# shell_learn, when the session ends: its VM (address:port of kiosk.vm, written by the watchdog) goes to the
# list of the VMs that open it (SHELLSEEN, kept across restarts: the first session of the day matters most).
# shell_known: the VM of this session is on that list. Only there does a missing channel mean that the desktop
# was not ready; a server that never opens it keeps the earlier rules. Not through an RD Gateway: the address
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
# The help to connect (0.3.7, #222), with one PC (no domain; the live USB stick too): what the check found, the steps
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
     --note="$(plain "$L_HX_QR")" --small="$HOSTN  ·  IP $(ipv4)" "${b[@]}"; }
err_title(){ case "$1" in net|noaddr) echo "$L_E_NET" ;; dns) echo "$L_E_DNS" ;; broker) echo "$L_E_BROKER" ;; vm) echo "$L_E_VM" ;; udp) echo "$L_E_UDP" ;; *) echo "$L_E_OTHER" ;; esac; }
# final message after the last attempt: what happened and what to do. Stays 60 s (or until OK).
show_err(){ local cl=$1 u=$2 before=${3-} t="" sup h p b bf
  # with one PC nobody else is there to call: the help on the site instead (0.3.7)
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
    # (the message named BROKER also when another computer of the list was the one not found, 0.3.6)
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
# <latency max> <bytes in at the start> <bytes in now> <peak kbit/s> <seconds>", latency in tenths of a ms): one
# event at its end, read by the manager (Experience)
quality_event(){ local q; read -r -a q < "$OTR_KRUN/kiosk.quality" 2>/dev/null || return 0; rm -f "$OTR_KRUN/kiosk.quality"
  [ "${q[0]:-0}" -ge 6 ] || return 0
  ev "session quality of $1: latency $(tenths $(( q[1] / q[0] ))) ms (max $(tenths "${q[2]}") ms), $(( (q[4] - q[3]) * 8 / 1000 / (q[6] > 0 ? q[6] : 1) )) kbit/s average (peak ${q[5]} kbit/s), $(duration "${q[6]}"), over $([ "${q[7]:-0}" = 1 ] && echo UDP || echo TCP)"; }
# bytes received by the network adapters (not lo), into VAR; rx_bytes prints them
rx_bytesv(){ local _rxl _rxn=0 _rxs=0 _rxi; local -a _rxw
  while IFS= read -r _rxl; do
    _rxn=$((_rxn + 1)); [ $_rxn -gt 2 ] || continue
    _rxl=${_rxl#"${_rxl%%[! ]*}"}; _rxi=${_rxl%%:*}; [ "$_rxi" = lo ] && continue
    read -ra _rxw <<< "${_rxl#*:}"; [[ ${_rxw[0]-} =~ ^[0-9]+$ ]] && _rxs=$((_rxs + _rxw[0]))
  done < /proc/net/dev
  printf -v "$1" '%s' "$_rxs"; }
rx_bytes(){ local v; rx_bytesv v; echo "$v"; }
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
# nothing asked of sudo when the setting is off, 0.4.3), and in a workgroup the MAC address of the PC is learnt for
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
  [ -n "$m" ] || { read -r m < "$OTR_LIB/wake/${1//\//_}"; } 2>/dev/null; echo "$m"; }
# the computers of the sign-in screen, in a workgroup: the main one and the others (CONNECTIONS), "a|b|c"
conn_hosts(){ local b c h o=""; local -a a; local -A s=()
  [ "$SETUP_KIND" = workgroup ] || return 0; cfgv c CONNECTIONS; [ -n "$c" ] || return 0; cfgv b BROKER
  read -ra a <<< "$b $c"
  for h in "${a[@]}"; do [ -n "${s[$h]+x}" ] && continue; s[$h]=1; o+="${o:+|}$h"; done
  echo "$o"; }
# Wake-on-LAN, in a workgroup: the PC does not answer on its RDP port -> magic packet, then a wait (WAKE_WAIT, with
# Cancel) until it answers. 1 = cancelled by the user. No MAC, or a domain: nothing to do.
wake_pc(){ local h port=3389 mac w t0 rc b t
  [ "$SETUP_KIND" = workgroup ] || return 0
  cfgv b BROKER; h=${CONN:-$b}; mac=$(wake_mac "$h"); [ -n "$mac" ] || return 0
  [[ $h == *:* ]] && { port=${h##*:}; h=${h%:*}; }
  tcp_open "$h" "$port" 2 2>/dev/null && return 0
  w=$(cfg_num WAKE_WAIT 120); t0=$EPOCHSECONDS
  ev "$h does not answer on port $port: Wake-on-LAN to $mac, waiting up to $w s"
  while [ $(( EPOCHSECONDS - t0 )) -lt "$w" ]; do
    python3 - "$mac" <<'WOL' 2>/dev/null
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

# What ss sees of FreeRDP ($fp), for the watch of the session. Read by the shell from one ss each time (0.4.3: up to
# six ss, each through grep, awk and sed, every 5 s of every session).
#   ss_peers: SSPEERS = the address:port of its established TCP connections
#   ss_scan:  SSE = 1 it has an established TCP connection; SSP = the peer of the last one; SSR = its round trip time
#             (ms, the " rtt:" of ss -i: before, the last "rtt:" on the line was read, which is minrtt or rcv_rtt);
#             SSQ = the bytes waiting unread in its sockets, TCP and UDP; SSU = 1 it has a UDP socket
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

# The watch of one attempt and of the session it opens (session runs it beside connect): the progress on the screen
# from what really happens (FreeRDP logs almost nothing at its usual level): connected to the broker, redirected to the
# virtual machine (a connection to another address), the desktop window on screen. With the window the screen closes
# (100); a closed screen must not end this loop (the watchdog): writes ignore SIGPIPE. Uses the locals of session.
# Every 0.4 s until the window, then every second (0.4.3: every 0.4 s for the whole session, with a pgrep and an ss
# each time); the watchdog every 5 s at least, its counters in the seconds really passed.
session_watch(){
  trap '' PIPE
  local s1=0 s2=0 s3=0 s1w="" seen=0 lost=0 tcponly=0 fp="" first="" a lastq=0 stuck=0 stopped=0 w tk
  local lui="" luo=0 lut=0 t0 t1="" t2="" t3=0 now wd dt usbrel=0 tzo tzt k v
  local qn=0 qs=0 qm=0 qrx0=0 qrx=0 qpk=0 qt0=0 qlr=0 qlt=0 qu=0 r
  local SSE SSQ SSU SSR SSP UDP_IN UDP_OUT; local -a SSPEERS
  echo "8"; echo "# $txt  ($(printf "$L_P_ATTEMPT" "$att")$([ "$B" != "$BRHA" ] && echo ", $B"))"
  # the times of the sign-in (in tenths of a second): the broker, the VM made ready, Windows until the desktop
  t10 t0; wd=$t0
  # the UTC offset the session started with: Windows takes the time zone of the device only when a session
  # opens (time zone redirection), so a session open across a change of the clock (daylight saving time)
  # stayed one hour off until it was opened again (26/10/2026, two sessions open since Friday)
  tzo=$(date +%z); tzt=$EPOCHSECONDS
  while kill -0 "$xp" 2>/dev/null; do
    t10 now
    # FreeRDP of this attempt (connect's child), looked for until it is there
    if [ -z "$fp" ] || ! kill -0 "$fp" 2>/dev/null; then fp=$(pgrep -u "$UID" -P "$xp" -x xfreerdp3); fp=${fp%%$'\n'*}; fi
    # Cancel pressed before FreeRDP was there: it goes as soon as it is
    [ -f "$OTR_KRUN/kiosk.cancel" ] && [ -n "$fp" ] && kill -9 "$fp" 2>/dev/null
    if [ -n "$fp" ] && [ $s3 -eq 0 ]; then
      ss_peers
      if [ ${#SSPEERS[@]} -gt 0 ]; then
        [ -n "$first" ] || first=${SSPEERS[0]%:*}
        if [ $s1 -eq 0 ]; then echo "30"; echo "# $L_P_AUTH"; s1=1; t1=$now; fi
        if [ $s2 -eq 0 ]; then for a in "${SSPEERS[@]}"; do [ "${a%:*}" != "$first" ] && { echo "65"; echo "# $L_P_STARTING"; s2=1; t2=$now; break; }; done; fi
      fi
      # still on the broker after 5 s: it is preparing the virtual machine, usually starting it
      if [ $s1 -eq 1 ] && [ $s2 -eq 0 ] && [ -z "$s1w" ] && (( now - t1 >= 50 )); then echo "45"; echo "# $L_P_VMSTART"; s1w=1; fi
      if xdotool search --onlyvisible --pid "$fp" >/dev/null 2>&1; then pointer_show; echo "# $L_P_READY"; echo "100"; s3=1
        # the desktop on the screen: from now on this is an open session, whatever happens next (0.3.7: before,
        # anything still running after SESSION_THRESHOLD seconds was, and an attempt slow to fail was taken for a
        # session that dropped). The event makes report.sh send the status at once, so the other thin clients soon
        # know the user is connected here ("already active" warning)
        : > "$OTR_KRUN/kiosk.desktop"; ev "session of $U opened (broker $B)"
        if [ -f "$OTR_KRUN/kiosk.helped" ]; then a=""; { read -r a < "$OTR_KRUN/kiosk.helped"; } 2>/dev/null
          ev "connected after the connection help ($a)"; rm -f "$OTR_KRUN/kiosk.helped"; fi
        t3=$now; t1=${t1:-$t3}; t2=${t2:-$t1}
        ev "sign-in of $U: $(tenths $((t3 - t0))) s (broker $(tenths $((t1 - t0))) s, VM $(tenths $((t2 - t1))) s, Windows $(tenths $((t3 - t2))) s)$([ "$mode" = reconnect ] && echo ', reconnection')"
        # the USB devices held back for the desktop (connect): released 15 s after the window, below (0.4.3: by a job in
        # the background whose number was kept in a file, and killed by number later: a number the system may have
        # given to another process meanwhile)
        usbrel=$EPOCHSECONDS
        remember_ok "$U" "$P" "$first"
      fi 2>/dev/null
    fi
    # the user's desktop ready (shell_check), looked for in the first 5 minutes after the window and said once
    # with how long Windows took after it: the "Windows" time of the sign-in ends at the window, which may show
    # only the welcome screen
    if [ $s3 -eq 1 ] && [ ! -f "$OTR_KRUN/kiosk.shell" ] && (( now - t3 < 3000 )) && shell_check; then
      t10 a; ev "desktop of $U ready $(tenths $(( a - t3 ))) s after the window"
    fi
    if [ "$usbrel" -gt 0 ] && (( EPOCHSECONDS - usbrel >= 15 )); then
      usbrel=-1; [ -s /run/openthinrdp-usb-held ] && sudo -n "$OTR/usb-hold.sh" release >/dev/null 2>&1
    fi
    if [ $s3 -eq 0 ]; then tk=0.4; else tk=1; fi
    nap "$tk"
    # Watchdog, every 5 s at least: FreeRDP alive but without any TCP connection for 60 s = stuck. Seen with USB
    # redirection: a USB hotplug event during the disconnect deadlocks urbdrc against drdynvc and the
    # process never exits, so the screen stays frozen and nothing reconnects. Killed, it exits with 137
    # and the session is reopened like after any drop.
    t10 now; (( now - wd >= 50 )) || continue
    dt=$(( (now - wd + 5) / 10 )); wd=$now
    # No desktop yet after CONNECT_TIMEOUT seconds (a VM that starts takes one or two minutes): this attempt
    # ends, said on the screen. The Cancel button ends it earlier. Also before FreeRDP is there (connect still
    # preparing): its steps are stopped (0.4.3: only a FreeRDP running was)
    if [ $s3 -eq 0 ] && [ $(( EPOCHSECONDS - st )) -ge "$ctmo" ]; then
      ev "connection of $U: no desktop after $ctmo s, stopped"; : > "$OTR_KRUN/kiosk.timeout"
      if [ -n "$fp" ]; then kill -9 "$fp" 2>/dev/null; else pkill -TERM -u "$UID" -P "$xp" 2>/dev/null; fi
      continue
    fi
    [ -n "$fp" ] && kill -0 "$fp" 2>/dev/null || continue
    # a session minimized (the button of FreeRDP's bar, or of the title bar once out of full screen with
    # Ctrl+Alt+Enter): with no taskbar it would never come back
    if [ $s3 -eq 1 ]; then
      for w in $(xdotool search --pid "$fp" 2>/dev/null); do [[ $(xprop -id "$w" WM_STATE 2>/dev/null) == *Iconic* ]] && xdotool windowactivate "$w" 2>/dev/null; done
    fi
    # Watchdog 4: the clock changed (daylight saving time): the session is opened again at once, like after a
    # drop (code 137, a few seconds, the programs stay open on the server), so Windows shows the new time. Asked
    # once a minute (date: the zone of the device as it is now, which the shell itself does not read again)
    if [ $s3 -eq 1 ] && (( EPOCHSECONDS - tzt >= 60 )); then
      tzt=$EPOCHSECONDS; a=$(date +%z)
      if [ "$a" != "$tzo" ]; then ev "session of $U: the time changed ($tzo to $a, daylight saving time), opened again so Windows shows the new time"; tzo=$a; kill -9 "$fp"; continue; fi
    fi
    # Stopped by the kernel (state T: it tried the console, or anything else that stops it) for 10 s: it never
    # goes on by itself. What it was doing kept, killed, the attempt ends with an error (not a drop to retry).
    a=""; { while read -r k v _; do [ "$k" = State: ] && { a=$v; break; }; done < "/proc/$fp/status"; } 2>/dev/null
    if [ "$a" = T ]; then stopped=$((stopped + dt))
      if [ $stopped -ge 10 ]; then hang_report "$fp"; ev "watchdog: FreeRDP stopped (state T) for 10 s, killed"; : > "$OTR_KRUN/kiosk.stopped"; kill -9 "$fp"; continue; fi
    else stopped=0; fi
    ss_scan
    if [ "$SSE" = 1 ]; then seen=1; lost=0
      # Watchdog 2: connected, but FreeRDP no longer reads. Data waits in its sockets and the queue never shrinks
      # for 60 s (a working FreeRDP empties it all the time, even under load). Seen during a call with
      # microphone and camera: the server stopped sending at 09:46, the connection stayed up, the screen stayed
      # frozen for hours until the device was switched off. What it was doing goes to session-hang.log first.
      if [ "$SSQ" -gt 0 ] && [ "$SSQ" -ge "$lastq" ]; then stuck=$((stuck + dt)); else stuck=0; fi; lastq=$SSQ
      if [ $stuck -ge 60 ]; then
        hang_report "$fp"; ev "watchdog: FreeRDP connected but no longer reading for 60 s ($SSQ bytes waiting), killed (session-hang.log)"
        kill -9 "$fp"; stuck=0
      fi
      # Watchdog 3: the UDP transport stalled. FreeRDP keeps sending over UDP (input, acknowledgements, resends)
      # and for 60 s nothing comes back: the server no longer sends the screen. Seen twice during calls with
      # camera and microphone (21 and 23/10/2026, VM event 145 "no updates for 11038 s"): the pointer moved, the
      # picture and the sound were stuck, nothing waited unread (watchdog 2 saw nothing). An idle session sends
      # nothing and is never taken for one. Killed, it reconnects over TCP until the device restarts.
      if [ "$SSU" = 1 ]; then
        udp_countsv
        if [ "$UDP_IN" != "$lui" ]; then lui=$UDP_IN; luo=$UDP_OUT; lut=$EPOCHSECONDS
        elif [ $(( EPOCHSECONDS - lut )) -ge 60 ] && [ $(( UDP_OUT - luo )) -ge 20 ]; then
          hang_report "$fp"; ev "watchdog: FreeRDP received nothing over UDP for $(( EPOCHSECONDS - lut )) s while it sent $(( UDP_OUT - luo )) datagrams, killed: TCP until the device restarts (session-hang.log)"
          cfgv a TRANSPORT; [ "$a" = auto ] && : > "$OTR_KRUN/kiosk.udpstall"
          kill -9 "$fp"; lui=""
        fi
      else lui=""; fi
      # the quality of the session for the manager (Experience): the latency of the connection to the VM, what comes in
      if [ $s3 -eq 1 ]; then
        ms10 r "$SSR"; rx_bytesv qrx
        if [ $qn -eq 0 ] && [ $qt0 -eq 0 ]; then qrx0=$qrx; qt0=$EPOCHSECONDS; qlr=$qrx; qlt=$qt0; fi
        if [ "$r" -gt 0 ]; then qn=$((qn + 1)); qs=$((qs + r)); [ "$r" -gt $qm ] && qm=$r; fi
        if [ $(( EPOCHSECONDS - qlt )) -gt 0 ]; then r=$(( (qrx - qlr) * 8 / 1000 / (EPOCHSECONDS - qlt) )); [ $r -gt $qpk ] && qpk=$r; qlr=$qrx; qlt=$EPOCHSECONDS; fi
        # the session over UDP at least once (a UDP socket of FreeRDP), for the anonymous counts
        [ "$SSU" = 1 ] && qu=1
        [ $qn -gt 0 ] && echo "$qn $qs $qm $qrx0 $qrx $qpk $(( EPOCHSECONDS - qt0 )) $qu" > "$OTR_KRUN/kiosk.quality"
      fi
      # the server it is connected to now (address:port), after the broker's redirect the VM (vm_alive)
      a=$SSP; [[ $a =~ ^\[::ffff:([0-9.]+)\](:.*)$ ]] && a=${BASH_REMATCH[1]}${BASH_REMATCH[2]}
      echo "$a" > "$OTR_KRUN/kiosk.vm"
      # TRANSPORT=udp: connected for 30 s without a UDP socket = UDP blocked, or FreeRDP fell back to TCP
      # after a UDP failure. The connection ends and counts as a failed attempt: the next one tries UDP.
      if [ "$udponly" = 1 ]; then
        if [ "$SSU" = 1 ]; then tcponly=0; else tcponly=$((tcponly + dt)); fi
        [ $tcponly -ge 30 ] && { ev "UDP only: the session of $U runs without UDP, closed"; : > "$OTR_KRUN/kiosk.noudp"; kill -9 "$fp"; }
      fi
    elif [ $seen = 1 ]; then
      lost=$((lost + dt))
      [ $lost -ge 60 ] && { ev "watchdog: FreeRDP alive without any connection for 60 s, killed"; kill -9 "$fp"; }
    fi
  done
  echo "100"; echo "# $L_P_READY"
}
# The screen while it connects (ui.py --progress, fed by session_watch). Cancel while it connects: this attempt ends
# now, back to the sign-in screen (no retry, no error): FreeRDP killed, and the step connect is in (a reset, a question
# to DNS) stopped, connect then gives up (conn_stopped). Without the screens of ui.py the attempt runs without one.
session_screen(){ local r
  ui message --progress --icon=busy --heading="$(plain "$L_P_TITLE")" --text="$(plain "$txt")" --button="$L_CANCEL:30"; r=$?
  if [ $r -eq 30 ]; then
    : > "$OTR_KRUN/kiosk.cancel"
    pkill -KILL -u "$UID" -P "$xp" -x xfreerdp3 2>/dev/null; pkill -TERM -u "$UID" -P "$xp" 2>/dev/null
  fi
  return 0; }

# session USER PASSWORD [reconnect]. Returns 0 = ended deliberately, 1 = credentials refused,
# 2 = desktop not available after the attempts, 3 = session DROPPED (the caller reconnects without asking),
# 4 = session taken over from another device (warn, never reconnect: the two devices would fight),
# 5 = back to the sign-in without a word (Cancel, disconnected from the manager), 6 = stopped, said (STOP_MSG)
session(){
  local U="$1" P="$2" mode=${3-} att=0 max=8 txt="$L_P_CONNECTING" B BRHA st d ec xp udponly=0 noudp=0 vmfails=0 vmwait=0 vmlog=0
  local ctmo=150 ns n nw netw0=0 netok=0 msg noshell=0 v r t b
  cfgv b BROKER; BRHA=${CONN:-$b}; frdp_caps
  rm -f "$OTR_KRUN/kiosk.cancel" "$OTR_KRUN/kiosk.stopped" "$OTR_KRUN/kiosk.timeout" "$OTR_KRUN/kiosk.disconnect" "$OTR_KRUN/kiosk.userclose" "$OTR_KRUN/kiosk.brpin"
  [ "$mode" = reconnect ] && { max=40; txt="$L_P_RECONNECTING"; }
  LAST_ERR=""; LAST_EC=""; DIAG=""
  cfgv v TRANSPORT
  if [ "$v" = udp ]; then
    cfgv t RDP_GATEWAY
    if [ -n "$t" ]; then ev "TRANSPORT=udp with an RD Gateway: TCP used (FreeRDP carries no UDP through a gateway)"
    elif [ "$HASUDP" = 1 ]; then udponly=1; else ev "TRANSPORT=udp but this FreeRDP has no UDP transport: TCP used"; fi
  fi
  while [ $att -lt $max ]; do
    att=$((att+1))
    # the settings as they are now at every attempt (central settings may come during a long wait)
    settings_load
    rm -f "$OTR_KRUN/kiosk.noudp"
    # without a network calling the broker is pointless. Cable in or Wi-Fi on (#197): the address is on its way (DHCP,
    # a switch port that waits ~30 s after the link before it passes traffic): wait for it up to 2 minutes on a screen
    # with Cancel, the attempts do not count. No cable and no Wi-Fi: say so and retry in 5 s.
    if ! net_ok; then
      ns=$(net_state); LAST_EC=""
      if [ "$ns" != none ]; then
        [ $netw0 -eq 0 ] && { netw0=$EPOCHSECONDS; ev "attempt $att for $U: $([ "$ns" = wifi ] && echo "Wi-Fi on, not connected yet" || echo "cable connected, no address yet"): waiting for the network up to 2 min"; }
        nw=$(( EPOCHSECONDS - netw0 ))
        if [ $nw -lt 120 ]; then
          # one screen that counts the seconds and closes by itself when the address comes (or after 2 minutes)
          if [ "$ns" = wifi ]; then msg=$L_P_WIFIWAIT; else msg=$L_P_ADDRWAIT; fi
          printf -v t "$msg" "$nw"
          { trap '' PIPE
            while n=$(( EPOCHSECONDS - netw0 )); [ $n -lt 120 ] && ! net_ok; do
              { echo "$(( n * 100 / 120 ))"; printf "# $msg\n" "$n"; } 2>/dev/null || break; sleep 1
            done; echo 100; } 2>/dev/null | ui message --progress --icon=busy --heading="$(plain "$L_P_NETWAIT_T")" \
               --text="$(plain "$t")" --button="$L_CANCEL:1"
          r=${PIPESTATUS[1]}
          [ "$r" = 1 ] && { ev "waiting for the network cancelled by the user after $(( EPOCHSECONDS - netw0 )) s"; LAST_ERR=noaddr; break; }
          # no screen: the wait goes on without one
          [ "$r" = "$UI_NONE" ] && sleep 2
          att=$((att-1)); continue
        fi
        LAST_ERR=noaddr
      else LAST_ERR=net; fi
      ev "attempt $att for $U: no network ($([ "$LAST_ERR" = net ] && echo "no cable and no Wi-Fi" || echo "no address after 2 min"))"
      if [ "$LAST_ERR" = net ]; then printf -v t "$L_P_NONET" "$att" "$max"; else printf -v t "$L_P_NOADDR" "$att" "$max"; fi
      ui message --icon=warn --heading="$(plain "$L_E_NET")" --text="$(plain "$t")" --timeout=5
      [ $? = "$UI_NONE" ] && sleep 5
      continue
    fi
    [ $netw0 -gt 0 ] && [ $netok = 0 ] && { netok=1; ev "network ready after $(( EPOCHSECONDS - netw0 )) s of waiting"; }
    # the log of the previous attempt or session stays as kiosk.log.prev: after a drop the next attempt starts at once
    [ -s "$OTR_KRUN/kiosk.log" ] && mv -f "$OTR_KRUN/kiosk.log" "$OTR_KRUN/kiosk.log.prev"; : > "$OTR_KRUN/kiosk.log"
    rm -f "$OTR_KRUN/kiosk.vm" "$OTR_KRUN/kiosk.quality" "$OTR_KRUN/kiosk.desktop" "$OTR_KRUN/kiosk.shell"
    [ $att -eq 1 ] && [ "$mode" != reconnect ] && { wake_pc || return 5; }
    st=$EPOCHSECONDS
    B=$(pick_broker $att "$BRHA")
    connect "$U" "$P" "$B" &
    xp=$!
    session_watch 2>/dev/null | session_screen
    # the exit code of connect: FreeRDP's (0.4.3: through a file in /tmp)
    wait "$xp"; ec=$?
    # ended before the USB devices came back: back now (a pending release must not hit the next connection)
    [ -s /run/openthinrdp-usb-held ] && sudo -n "$OTR/usb-hold.sh" release >/dev/null 2>&1
    pointer_idle_hide
    d=$(( EPOCHSECONDS - st ))
    SESS_SECS=$d
    quality_event "$U"
    shell_learn
    # Ended by the Cancel button (5: back to the sign-in, no message), or killed stuck or without a desktop in
    # time (6: said on the screen, never retried by itself)
    if [ -f "$OTR_KRUN/kiosk.cancel" ]; then rm -f "$OTR_KRUN/kiosk.cancel" "$OTR_KRUN/kiosk.stopped" "$OTR_KRUN/kiosk.timeout"; ev "connection of $U cancelled with the button after ${d}s"; return 5; fi
    # disconnected by an administrator from the manager (the flag, then FreeRDP ended): the session stays open on its
    # desktop, this device goes back to the sign-in and does not reconnect
    if [ -f "$OTR_KRUN/kiosk.disconnect" ]; then rm -f "$OTR_KRUN/kiosk.disconnect"; ev "session of $U disconnected from the manager after $(duration $d)"; return 5; fi
    # closed on purpose on this device (0.3.6): the key combination of SESSION_CLOSE_KEY (rdp-action.sh leaves the
    # flag) or the close button of FreeRDP's bar (SESSION_BAR; it aborts the connection: 145, CONNECT_CANCELLED). As a
    # disconnect from Windows: the session stays open on its desktop, the end page here, no reconnection
    cfgv v SESSION_BAR
    if [ -f "$OTR_KRUN/kiosk.userclose" ] || { [ "$v" = on ] && [ "$ec" = 145 ] && grep -q CONNECT_CANCELLED "$OTR_KRUN/kiosk.log"; }; then
      ev "session of $U ended after $(duration $d) (closed on the device with $([ -f "$OTR_KRUN/kiosk.userclose" ] && echo 'the key' || echo 'the bar'))"
      rm -f "$OTR_KRUN/kiosk.userclose"; return 0
    fi
    if [ -f "$OTR_KRUN/kiosk.stopped" ] || [ -f "$OTR_KRUN/kiosk.timeout" ]; then
      if [ -f "$OTR_KRUN/kiosk.stopped" ]; then STOP_MSG=$L_E_STOPPED; else printf -v STOP_MSG "$L_E_TIMEOUT" "$ctmo"; fi
      rm -f "$OTR_KRUN/kiosk.stopped" "$OTR_KRUN/kiosk.timeout"; return 6
    fi
    # credentials: from the EXIT CODE and first, at any duration. Never retry a wrong password (the attempts
    # would lock the account). 134 = wrong password (measured), 132 authentication, 154 wrong password,
    # 135 locked, 148/149/152 expired or must change, 151 disabled, 155-159 access denied or restricted
    CRED_MSG=""
    case "$ec" in
      132|134|154) CRED_MSG=$L_C_INVALID ;;
      135)         CRED_MSG=$L_C_LOCKED ;;
      148|149|152) CRED_MSG=$L_C_EXPIRED ;;
      151|157)     CRED_MSG=$L_C_DISABLED ;;
      155|156|158|159) CRED_MSG=$L_C_DENIED ;;
    esac
    if [ -n "$CRED_MSG" ]; then ev "sign-in refused for $U (code $ec)"; sudo -n "$OTR/remember.sh" forget >/dev/null 2>&1; return 1; fi
    # UDP only and closed for running without UDP: a failed attempt, also after a long session. Three in a
    # row = UDP does not get through: say so instead of cutting the user off every 30 s
    if [ -f "$OTR_KRUN/kiosk.noudp" ]; then
      rm -f "$OTR_KRUN/kiosk.noudp"; noudp=$((noudp + 1)); LAST_EC=$ec; LAST_ERR=udp
      [ $noudp -ge 3 ] && break
      txt="$L_E_UDP, $L_P_RETRY"; sleep 5; continue
    fi
    # 5 = ERRINFO_DISCONNECTED_BY_OTHER_CONNECTION: same user signed in from another device. Never retry,
    # also during a reconnection: taking the session back would drop the other device, which would do the same
    if [ "$ec" = 5 ]; then ev "session of $U taken over by another device after $(duration $d) (code 5): no reconnection"; return 4; fi
    # the user's desktop was ready in this attempt (shell_check): the VM is up, so a wait for it before (vm_wait, the
    # restart after the welcome screen below) is over, and a drop now is a drop to reconnect at once, not "VM not ready"
    shell_check && { vmwait=0; vmfails=0; }
    # Code 1 with the window open but the user's desktop never ready (shell_check), on a VM that shows when it is
    # (shell_known): the session never started for the user. Seen 09/12/2026: the broker started a VM switched off
    # with its updates half done, the window opened on the welcome screen and Windows restarted 75 s later to finish
    # them; the user saw nothing, then the end page and the password again. A shutdown or a disconnect by the
    # administrator comes after the desktop and keeps its rules below. Here it is an attempt: wait for the VM (it is
    # restarting) and sign in again with the same password. Within 5 minutes of the start, at most 3 times per
    # sign-in (an administrator who switches the VM off again and again is obeyed at the fourth). Below 20 s the
    # rule further down already makes it an attempt.
    if [ "$ec" = 1 ] && [ -f "$OTR_KRUN/kiosk.desktop" ] && ! shell_check && shell_known && [ "$d" -ge 20 ] && [ "$d" -lt 300 ] && [ $noshell -lt 3 ]; then
      noshell=$((noshell+1)); LAST_EC=$ec; LAST_ERR=vm
      ev "session of $U closed by the server (code 1) $(duration $d) after it started, before the desktop was ready: the VM is restarting, signing in again"
      vm_wait && { att=$((att-1)); continue; }
      break
    fi
    # a session whose desktop appeared was open: only the exit code counts. Without a desktop it is an attempt that
    # failed, however long FreeRDP took (0.3.7, #222: a PC with Remote Desktop off drops the packets, FreeRDP waited
    # for its timeout past SESSION_THRESHOLD, and the attempt was taken for a session that dropped: up to 20 silent
    # reconnections, then the sign-in screen without a word).
    # Exception: code 1 below 20 s stays an attempt (seen once while re-entering a session: with the shutdown
    # page the countdown would have switched the device off)
    if [ -f "$OTR_KRUN/kiosk.desktop" ] && ! { [ "$ec" = 1 ] && [ "$d" -lt 20 ]; }; then
      # A VM that is still booting or finishing an update accepts the session and drops it after ~22 s with the
      # desktop never activated (ERRCONNECT_ACTIVATION_TIMEOUT; seen 7 times in a row after a Windows feature update).
      # The first one is retried at once, from the second on it is the wait for Windows; during the wait
      # any early drop is part of it.
      if [ "$d" -lt 90 ] && ! deliberate "$ec" && { [ $vmwait -gt 0 ] || grep -q 'ERRCONNECT_ACTIVATION_TIMEOUT' "$OTR_KRUN/kiosk.log"; }; then
        vmfails=$((vmfails+1))
        if [ $vmwait -gt 0 ] || [ $vmfails -ge 2 ]; then vm_wait && { att=$((att-1)); continue; }; break; fi
        ev "session of $U dropped after $(duration $d) before the desktop was ready (code $ec): trying again$(last_error)"
        sleep 2; continue
      fi
      # Code 1 ("disconnection initiated by an administrative tool on the server") means: an administrator
      # disconnected the session, or the VM is shutting down or restarting. Both must end on the shutdown page,
      # never reconnect (the administrator would see the user come straight back, the VM would be started again).
      # The server also sends it when it closes a session the kiosk has just reopened after a drop: only then,
      # within 2 minutes of the automatic reconnection and once every 5 minutes, it counts as one more drop.
      # (A user disconnect or sign out from Windows ends with 12.)
      if [ "$ec" = 1 ] && [ "$mode" = reconnect ] && [ "$d" -lt 120 ] && [ $(( EPOCHSECONDS - ${LAST_EC1:-0} )) -gt 300 ]; then
        LAST_EC1=$EPOCHSECONDS; ev "session of $U closed by the server $(duration $d) after the automatic reconnection (code 1): reconnecting once more"; return 3
      fi
      # Windows 11 also sends 1, never 5, when another device takes the session over, directly on the VM or through
      # the broker (measured 13/10/2026). A VM that still answers did not shut down: the session was taken over or
      # disconnected on the server. Same page as code 5: no reconnection, Resume here on request.
      if [ "$ec" = 1 ] && vm_alive; then
        ev "session of $U disconnected after $(duration $d) while its VM still runs (code 1): taken over by another device or disconnected on the server, no reconnection"; return 4
      fi
      if deliberate "$ec"; then ev "session of $U ended after $(duration $d) ($(reason "$ec"), code $ec)"; return 0; fi
      ev "session of $U DROPPED after $(duration $d) ($(reason "$ec"), code $ec): reconnecting$(last_error)"; return 3
    fi
    LAST_EC=$ec; LAST_ERR=$(err_class "$ec")
    # the broker answered and only the VM was missing: the next attempts go to the same broker (connect, kiosk.brpin).
    # Any other failure lets the alias choose again
    if [ "$LAST_ERR" = vm ]; then cp -f "$OTR_KRUN/kiosk.srv" "$OTR_KRUN/kiosk.brpin" 2>/dev/null; else rm -f "$OTR_KRUN/kiosk.brpin"; fi
    # the broker answered and the VM refused twice in a row: it is restarting or updating, wait for it instead of
    # spending the attempts (16 attempts and "desktop not available" were seen during a Windows update)
    if [ "$LAST_ERR" = vm ]; then vmfails=$((vmfails+1)); else vmfails=0; fi
    if [ $vmwait -gt 0 ] || [ $vmfails -ge 2 ]; then
      [ $vmwait -eq 0 ] && ev "$(attempt_failed)"
      vm_wait && { att=$((att-1)); continue; }
      break
    fi
    ev "$(attempt_failed)"
    # why, checked once at the first failure (0.3.7, #222). With one PC (no domain) a clear cause ends the attempts at
    # once and the help says what to do; with a domain the brokers may come back: the attempts go on, the cause is
    # said at the end. Never while reconnecting a session that dropped (the network is coming back)
    if [ -z "$DIAG" ] && [ "$mode" != reconnect ] && case "$LAST_ERR" in dns|broker|other) true ;; *) false ;; esac; then
      DIAG=$(diag_screen "$B"); ev "connection check of $B: $DIAG"
      [ "$SETUP_KIND" != domain ] && [ "$DIAG" != rdp-answers ] && break
    fi
    txt="$(err_title $LAST_ERR), $L_P_RETRY"
    sleep 5
  done
  ev "desktop not available for $U after $att attempts: $LAST_ERR${DIAG:+ ($DIAG)}"
  return 2
}
