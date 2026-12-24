# Network adapters of the thin client. Source it: . /opt/openthinrdp/lib/netif.sh
# Wired: built-in (enp...) and USB adapters (enx...). Wi-Fi: wl... (used only with WIFI=on).
# Main adapter = the first wired one with the cable connected; without cable the Wi-Fi if connected;
# otherwise the first wired one. So a PC with a broken built-in port works with a USB adapter or Wi-Fi.
wired_nics() { ls /sys/class/net 2>/dev/null | awk '/^(en|eth)/'; }
wifi_nics() { ls /sys/class/net 2>/dev/null | awk '/^wl/'; }
# has_netdev DEVICE: the PCI device in /sys has a network interface, its own or of the bus core under it (b43 on bcma)
has_netdev() {
  compgen -G "$1/net/*" >/dev/null || compgen -G "$1/*/net/*" >/dev/null
}
# the Wi-Fi cards (PCI class 0280) without a network interface: no driver took them (a card newer than the kernel), or
# the one that did cannot run them (its firmware missing: b43 on a Broadcom card holds it on its bus core and makes no
# interface). One line each, as lspci names it. PCI only: a USB Wi-Fi stick without a driver has no class that tells
# it. PCISYS: another /sys/bus/pci/devices, for the tests.
wifi_unbound() {
  local d n
  for d in "${PCISYS:-/sys/bus/pci/devices}"/*; do
    case "$(cat "$d/class" 2>/dev/null)" in 0x0280*) ;; *) continue ;; esac
    has_netdev "$d" && continue
    n=$(lspci -s "${d##*/}" 2>/dev/null | sed 's/^[^ ]* [^:]*: //')
    echo "${n:-$(cat "$d/vendor" 2>/dev/null):$(cat "$d/device" 2>/dev/null)}"
  done
}
main_nic() {
  local i
  for i in $(wired_nics); do [ "$(cat "/sys/class/net/$i/carrier" 2>/dev/null)" = 1 ] && {
    echo "$i"
    return
  }; done
  for i in $(wifi_nics); do ip -4 -o addr show dev "$i" scope global 2>/dev/null | grep -q inet && {
    echo "$i"
    return
  }; done
  {
    wired_nics
    wifi_nics
  } | head -1
}

# --- addresses, routes and ports (read by the shell itself where it can) ---------------
# the IPv4 address of the device (the first global one) without its prefix. IPv4 only: "hostname -I" may list an IPv6
# one first, which is not what users or support look for
ipv4() {
  local a
  while read -r _ _ _ a _; do
    echo "${a%/*}"
    return 0
  done < <(ip -4 -o addr show scope global 2>/dev/null)
}
# the computers with Remote Desktop on this network, "name|address|...", for the computer field of the settings
rdp_scan() {
  local me
  me=$(ipv4)
  [ -z "$me" ] || "$OTR/run" net.ports scan "$me"
}
