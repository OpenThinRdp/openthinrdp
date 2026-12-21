# Network adapters of the thin client. Source it: . /opt/openthinrdp/lib/netif.sh
# Wired: built-in (enp...) and USB adapters (enx...). Wi-Fi: wl... (used only with WIFI=on).
# Main adapter = the first wired one with the cable connected; without cable the Wi-Fi if connected;
# otherwise the first wired one. So a PC with a broken built-in port works with a USB adapter or Wi-Fi.
wired_nics(){ local d; for d in /sys/class/net/en* /sys/class/net/eth*; do [ -e "$d" ] && echo "${d##*/}"; done; }
wifi_nics(){ local d; for d in /sys/class/net/wl*; do [ -e "$d" ] && echo "${d##*/}"; done; }
# the Wi-Fi cards (PCI class 0280) without a network interface: no driver took them (a card newer than the kernel), or
# the one that did cannot run them (its firmware missing: b43 on a Broadcom card holds it on its bus core and makes no
# interface). One line each, as lspci names it. PCI only: a USB Wi-Fi stick without a driver has no class that tells
# it. PCISYS: another /sys/bus/pci/devices, for the tests.
wifi_unbound(){ local d n
  for d in "${PCISYS:-/sys/bus/pci/devices}"/*; do
    case "$(cat "$d/class" 2>/dev/null)" in 0x0280*) ;; *) continue ;; esac
    { compgen -G "$d/net/*" >/dev/null || compgen -G "$d/*/net/*" >/dev/null; } && continue
    n=$(lspci -s "${d##*/}" 2>/dev/null | sed 's/^[^ ]* [^:]*: //')
    echo "${n:-$(cat "$d/vendor" 2>/dev/null):$(cat "$d/device" 2>/dev/null)}"
  done; }
main_nic(){
  local i
  for i in $(wired_nics); do [ "$(cat "/sys/class/net/$i/carrier" 2>/dev/null)" = 1 ] && { echo "$i"; return; }; done
  for i in $(wifi_nics); do ip -4 -o addr show dev "$i" 2>/dev/null | grep -q inet && { echo "$i"; return; }; done
  { wired_nics; wifi_nics; } | head -1
}
# The adapter the default route goes out of, and its IPv4 with the prefix: when the main adapter has no address
# (a name outside en*/eth*/wl*, a bridge, an adapter that came up after another one), this is where the device
# really is on the network
route_nic(){ ip -4 route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit }}'; }
nic_ipv4(){ [ -n "$1" ] && ip -4 -o addr show dev "$1" scope global 2>/dev/null | awk '{print $4}' | head -1; }
# What is below the address: cable = a wired adapter with its cable in, wifi = Wi-Fi on and an adapter for it
# (connected or still connecting), none = neither. With cable or wifi a missing address is on its way (DHCP, or a
# switch port that passes traffic only after its spanning tree wait, ~30 s): the sign-in waits for it instead of
# telling to check the cable. NETSYS: another /sys/class/net, for the tests.
net_state(){ local s=${NETSYS:-/sys/class/net} d
  for d in "$s"/en* "$s"/eth*; do [ -e "$d" ] && [ "$(cat "$d/carrier" 2>/dev/null)" = 1 ] && { echo cable; return; }; done
  [ "$(cfg WIFI)" = on ] && compgen -G "$s/wl*" >/dev/null && { echo wifi; return; }
  echo none; }

# --- addresses, routes and ports (read by the shell itself where it can) ---------------
# the IPv4 address of the device (the first global one) without its prefix. IPv4 only: "hostname -I" may list an IPv6
# one first, which is not what users or support look for
ipv4(){ local a; while read -r _ _ _ a _; do echo "${a%/*}"; return 0; done < <(ip -4 -o addr show scope global 2>/dev/null); }
# a network: a default route and an address. A default route on an adapter whose link is down (dhcpcd keeps it with
# "persistent", marked linkdown) is no network
net_ok(){ local l r=""
  while IFS= read -r l; do [[ $l == *linkdown* ]] || { r=1; break; }; done < <(ip -4 route show default 2>/dev/null)
  [ -n "$r" ] && [ -n "$(ipv4)" ]; }
# the gateway of the default route (the word after "via": the third word is not one on a route with a "proto" first)
default_gw(){ local -a w; local i
  while read -ra w; do for ((i = 0; i + 1 < ${#w[@]}; i++)); do [ "${w[i]}" = via ] && { echo "${w[i + 1]}"; return 0; }; done; done \
    < <(ip -4 route show default 2>/dev/null); }
# the first IPv4 address of an adapter with its prefix (any scope: a link-local one too, as the settings show it)
nic_addr(){ local a; [ -n "$1" ] || return 0
  while read -r _ _ _ a _; do echo "$a"; return 0; done < <(ip -4 -o addr show dev "$1" 2>/dev/null); }
# tcp_open HOST PORT SECS: a TCP connection to HOST:PORT opens within SECS seconds. HOST and PORT go to bash as
# arguments, never inside the code it runs (a name from the settings or from DNS pasted into "bash -c" would run
# a $( ) in it). The error of a failed one on stderr (connect_diag tells "refused" from silence).
tcp_open(){ [[ $2 =~ ^[0-9]{1,5}$ ]] || return 1
  timeout "${3:-3}" bash -c 'exec 3<>"/dev/tcp/$1/$2"' _ "$1" "$2"; }
# prefix /23 -> 255.255.254.0
pfx2mask(){ local p=$1 m="" i o
  [[ $p =~ ^[0-9]+$ ]] && [ "$p" -le 32 ] || return 1
  for ((i = 0; i < 4; i++)); do
    if [ "$p" -ge 8 ]; then o=255; p=$((p - 8)); else o=$(( (256 - (1 << (8 - p))) & 255 )); p=0; fi
    m+="${m:+.}$o"
  done; echo "$m"; }
# Why a computer cannot be reached, in a few seconds, from what this device sees itself. One word:
#   name         its name is not found (at home the names of Windows PCs often are not, their IP address is)
#   off          nothing answers at that address on this network: switched off, asleep, or a wrong address
#   rdp-off      something answers at that address, not on its Remote Desktop port: Remote Desktop off, Windows Home,
#                a firewall
#   far          on another network (through a router) and its port does not answer: off, or not reachable from here
#   rdp-answers  its Remote Desktop port answers: the cause is further on (security, the account, the VM)
# On this network the answer to ARP tells whether a device is there: Windows answers it whatever its firewall does,
# not ping. A connection refused at once (RST) comes from a device that is there too.
connect_diag(){ local h p a e i st end
  read -r h p <<< "$(host_port "$1")"
  if [[ $h =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then a=$h
  else a=$(timeout 5 getent ahostsv4 "$h" 2>/dev/null | awk '{print $1; exit}'); [ -n "$a" ] || { echo name; return; }; fi
  e=$(tcp_open "$a" "$p" 3 2>&1) && { echo rdp-answers; return; }
  case "$e" in *[Rr]efused*) echo rdp-off; return ;; esac
  if ip route get "$a" 2>/dev/null | grep -q ' via '; then
    command -v ping >/dev/null && ping -c1 -W2 "$a" >/dev/null 2>&1 && { echo rdp-off; return; }
    echo far; return
  fi
  # the connection above asked ARP for the address: its answer, within 8 s (an entry left from earlier is probed
  # again first). REACHABLE = it answered now; FAILED or no entry = nobody answered
  end=$((SECONDS + 8))
  for ((i = 1; i <= 16 && SECONDS < end; i++)); do
    st=$(ip neigh show "$a" 2>/dev/null | awk 'NF {print $NF; exit}')
    case "$st" in
      REACHABLE|PERMANENT) echo rdp-off; return ;;
      FAILED|"") [ "$i" -ge 3 ] && { echo off; return; } ;;
    esac
    tcp_open "$a" "$p" 1 2>/dev/null
    sleep 0.5
  done
  echo off; }
# The computers with Remote Desktop (port 3389) on this network (the /24 of the device's address), for the computer
# field of the settings: their names when the network's DNS knows them and leads back to them, else the address. 1-2 s.
rdp_scan(){ local me a n
  me=$(ipv4); [ -n "$me" ] || return 0
  for ((a = 1; a < 255; a++)); do [ "${me%.*}.$a" = "$me" ] || echo "${me%.*}.$a"; done |
    xargs -P 64 -n 1 timeout 1 bash -c 'exec 3<>"/dev/tcp/$0/3389" && echo "$0"' 2>/dev/null | sort -t. -k4 -n |
    while read -r a; do
      n=$(timeout 3 getent hosts "$a" 2>/dev/null | awk '{print $2}' | cut -d. -f1)
      [ -n "$n" ] && timeout 3 getent ahostsv4 "$n" 2>/dev/null | awk '{print $1}' | grep -qxF -- "$a" && echo "$n" || echo "$a"
    done | paste -sd'|'
}
