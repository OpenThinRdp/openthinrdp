#!/bin/bash
# Hardware and system test of this device, as root: what the project needs to know whether OpenThinRDP runs well on
# it. Runs by itself at the first start of every device (first_hardware_test, lib/kiosk-update.sh), and from
# Diagnostics on any device.
#   selftest.sh          the report on stdout (Markdown, one line per check: OK, WARN or FAIL)
#   selftest.sh --save   also in /run/openthinrdp-selftest.md (readable by the kiosk) and $OTR_LOG/selftest.md
# Nothing that identifies the device or the network goes into the report: no name, address, MAC, serial number or
# server name, so it can be published as a hardware report.
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/netif.sh"
OK=0; WARN=0; FAIL=0
# Takes the host name and the serial number of this computer out of a text (kernel messages can carry them)
own_words_out(){ local w x; x=$(cat)
  for w in "$(hostname 2>/dev/null)" "$(cat /sys/class/dmi/id/product_serial 2>/dev/null)"; do
    [ "${#w}" -ge 3 ] && x=${x//"$w"/<name>}
  done
  printf '%s\n' "$x"; }
r(){ case $1 in OK) OK=$((OK+1)); m='OK  ' ;; WARN) WARN=$((WARN+1)); m='WARN' ;; *) FAIL=$((FAIL+1)); m='FAIL' ;; esac
     printf -- '- `%s` **%s**: %s\n' "$m" "$2" "$3"; }
rd(){ tr -d '\0' < "$1" 2>/dev/null | head -1 | sed 's/[[:space:]]*$//'; }
# fw_optional FILE: a firmware file a driver only tries before the one it loads, so not missing when that one is on the
# disk (FW_DIR: another firmware folder, for the tests). iwlwifi asks for its newest API first (-92, -91... before the
# -89 it has) and for a debug file no device needs; a Cirrus amplifier (HP laptops) for its files per side and its
# tuning before the common ones Debian has (cs35l41-...-103c8973-l0.bin before cs35l41-...-103c8973.bin). The
# statistics showed them as missing on hardware that plays sound.
fw_optional(){ local f=${1%.zst} d=${FW_DIR:-/lib/firmware}; f=${f%.xz}
  [ "$f" = iwl-debug-yoyo.bin ] && return 0
  [[ $f =~ ^(iwlwifi-.*-)[0-9]+\.ucode$ ]] && compgen -G "$d/${BASH_REMATCH[1]}[0-9]*.ucode*" >/dev/null && return 0
  [[ $f =~ ^(cirrus/cs35l41-.*)-[lr][0-9]\.(bin|wmfw)$ ]] && compgen -G "$d/${BASH_REMATCH[1]}.${BASH_REMATCH[2]}*" >/dev/null && return 0
  [[ $f =~ ^(cirrus/cs35l41-.*)\.bincfg$ ]] && compgen -G "$d/${BASH_REMATCH[1]}.bin*" >/dev/null && return 0
  return 1; }
body(){
  echo "### System"
  r OK "OpenThinRDP" "$(cat "$OTR/VERSION" 2>/dev/null), $(otr_installed && echo installed || echo "live system, settings kept: $("$OTR/persist.sh" status)")"
  local frv; frv=$(dpkg-query -W -f '${Version}' libfreerdp-client3-3 2>/dev/null)
  if HOME=/root xfreerdp3 --buildconfig 2>/dev/null | grep -q 'WITH_RDPEUDP=ON'; then r OK "FreeRDP" "$frv, with the UDP transport"
  else r WARN "FreeRDP" "${frv:-not found}, without the UDP transport"; fi
  r OK "Kernel" "$(uname -r), $(otr_arch)"
  if [ -d /sys/firmware/efi ]; then
    r OK "Firmware" "UEFI, Secure Boot $(secure_boot && echo on || echo off)"
  else r OK "Firmware" "legacy BIOS"; fi
  echo; echo "### Hardware"
  r OK "Model" "$(rd /sys/class/dmi/id/sys_vendor) $(rd /sys/class/dmi/id/product_name) $(rd /sys/class/dmi/id/product_version)"
  r OK "BIOS" "$(rd /sys/class/dmi/id/bios_version) ($(rd /sys/class/dmi/id/bios_date))"
  r OK "Processor" "$(awk -F': ' '/^model name/{print $2; exit}' /proc/cpuinfo), $(nproc) threads"
  local mem; mem=$(awk '/^MemTotal/{printf "%.1f", $2/1048576}' /proc/meminfo)
  if awk -v m="$mem" 'BEGIN{exit !(m < 1.8)}'; then r FAIL "Memory" "$mem GB (2 GB needed)"; else r OK "Memory" "$mem GB"; fi
  local disk; disk=$(lsblk -dnbo NAME,SIZE,TRAN,TYPE 2>/dev/null | awk '$4=="disk" && $3!="usb" && $1!~/^(loop|sr|zram)/ && $1!~/(boot[0-9]|rpmb)$/ {printf "%s %.0f GB%s; ", $1, $2/1e9, ($3? " "$3 : "")}')
  if [ -z "$disk" ]; then r WARN "Internal disk" "none found (fine for the live system, 4 GB needed to install)"; else r OK "Internal disk" "${disk%; }"; fi
  if [ -e /dev/tpmrm0 ] || [ -e /dev/tpm0 ]; then r OK "TPM" "$(rd /sys/class/tpm/tpm0/tpm_version_major | sed 's/^2$/2.0/;s/^1$/1.2/') (secrets kept in it)"
  else r OK "TPM" "none (optional: the device works the same)"; fi
  echo; echo "### Graphics and screens"
  local c drv out=""
  for c in /sys/class/drm/card[0-9]; do drv=$(basename "$(readlink "$c/device/driver")" 2>/dev/null); [ -n "$drv" ] && out="$out$drv "; done
  if [ -n "$out" ]; then r OK "Graphics driver" "$out$(lspci -nn 2>/dev/null | grep -iE 'vga|display|3d' | sed 's/^[^ ]* //' | head -2 | tr '\n' ' ')"
  else r WARN "Graphics driver" "no DRM driver: generic framebuffer only"; fi
  out=""; for c in /sys/class/drm/card*-*; do [ "$(cat "$c/status" 2>/dev/null)" = connected ] && out="$out$(basename "$c" | cut -d- -f2-) $(head -1 "$c/modes") "; done
  [ -n "$out" ] && r OK "Screens" "$out" || r WARN "Screens" "none reported as connected"
  echo; echo "### Firmware and drivers"
  local fw; fw=$(journalctl -k -b --no-pager -q 2>/dev/null | grep -iE 'firmware: failed|direct firmware load .* failed' | sed -E 's/.*(firmware[^,]*)/\1/' | sort -u |
    while IFS= read -r l; do f=$(sed -nE -e 's/.*failed to load ([^ ]+).*/\1/p' -e 's/.*load for ([^ ]+) failed.*/\1/p' <<< "$l")
      [ -n "$f" ] && fw_optional "$f" && continue; echo "$l"; done | head -5)
  [ -z "$fw" ] && r OK "Missing firmware" "none" || r WARN "Missing firmware" "$(echo "$fw" | tr '\n' ';')"
  local nerr; nerr=$(journalctl -k -b -p err --no-pager -q 2>/dev/null | wc -l)
  [ "$nerr" -eq 0 ] && r OK "Kernel errors" "none since boot" || r WARN "Kernel errors" "$nerr since boot (journalctl -k -p err)"
  # which ones (a count alone says nothing to fix): the different messages, at most 8, shortened; MAC and IP
  # addresses taken out, as the report promises nothing that identifies the device or the network
  if [ "$nerr" -gt 0 ]; then
    journalctl -k -b -p err --no-pager -q -o cat 2>/dev/null \
      | sed -E 's/([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}/<mac>/g; s/\b([0-9]{1,3}\.){3}[0-9]{1,3}\b/<ip>/g; s/`//g' \
      | sed -E 's/\b[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b/<uuid>/g; s/\b([0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b/<ip>/g; s/\b([0-9a-fA-F]{1,4}:){1,6}:([0-9a-fA-F]{1,4}(:[0-9a-fA-F]{1,4}){0,5})?/<ip>/g' \
      | own_words_out \
      | cut -c1-140 | awk '!seen[$0]++' | head -8 | sed 's/^/    - `/; s/$/`/'
  fi
  echo; echo "### Network"
  local i sp
  for i in $(wired_nics); do
    sp=$(cat "/sys/class/net/$i/speed" 2>/dev/null); drv=$(basename "$(readlink "/sys/class/net/$i/device/driver")" 2>/dev/null)
    if [ "$(cat "/sys/class/net/$i/carrier" 2>/dev/null)" = 1 ]; then r OK "Wired ($drv)" "link up, ${sp:-?} Mbit/s"
    else r WARN "Wired ($drv)" "no link (cable?)"; fi
  done
  for i in $(wifi_nics); do drv=$(basename "$(readlink "/sys/class/net/$i/device/driver")" 2>/dev/null); r OK "Wi-Fi ($drv)" "adapter found"; done
  [ -z "$(wired_nics)$(wifi_nics)" ] && r FAIL "Network card" "none found: a driver or firmware is missing"
  i=$(main_nic)
  # without an address DNS, the Internet and the broker cannot answer: one problem, not four (the others are not checked)
  local ip=1
  if ip -4 -o addr show dev "$i" 2>/dev/null | grep -q inet; then r OK "IP address" "yes ($(cfg NETMODE))"; else r FAIL "IP address" "none on the main card"; ip=0; fi
  local gw; gw=$(ip -4 route show default 2>/dev/null | awk '{print $3}' | head -1)
  if [ -n "$gw" ] && ping -c1 -W2 "$gw" >/dev/null 2>&1; then r OK "Gateway" "answers"; elif [ -n "$gw" ]; then r WARN "Gateway" "does not answer to ping"; else r WARN "Gateway" "none"; fi
  if [ $ip = 0 ]; then r WARN "DNS" "not checked: no address"
  elif getent ahosts deb.debian.org >/dev/null 2>&1; then r OK "DNS" "names resolve"; else r FAIL "DNS" "names do not resolve"; fi
  if timeout 5 bash -c '</dev/tcp/github.com/443' 2>/dev/null; then r OK "Internet" "GitHub reachable (updates)"; else r WARN "Internet" "GitHub not reachable (fine with updates from your own folder)"; fi
  [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = yes ] && r OK "Clock" "synchronized" || r WARN "Clock" "not synchronized yet (Kerberos needs the right time)"
  systemctl is-active -q openthinrdp-firewall.service 2>/dev/null && r OK "Firewall" "on: SSH and ping come in, and the answers to what the device opened" || r WARN "Firewall" "off: every port of the device is open (journalctl -u openthinrdp-firewall)"
  echo; echo "### Sound and USB"
  local snd; snd=$(sed -n 's/^ *[0-9]* \[[^]]*\]: //p' /proc/asound/cards 2>/dev/null | cut -d' ' -f1 | sort -u | tr '\n' ' ')
  [ -n "$snd" ] && r OK "Sound" "$snd" || r WARN "Sound" "no sound card"
  r OK "USB controllers" "$(lspci 2>/dev/null | grep -ciE 'usb controller') ($(compgen -G '/sys/bus/usb/devices/usb*' | wc -l) root hubs)"
  out=$(for d in /sys/bus/usb/devices/[0-9]*-[0-9]*; do [ -f "$d/idVendor" ] && [ "$(cat "$d/bDeviceClass")" != 09 ] && printf '%s:%s %s; ' "$(cat "$d/idVendor")" "$(cat "$d/idProduct")" "$(rd "$d/product")"; done)
  r OK "USB devices" "${out:-none}"
  echo; echo "### Remote desktop"
  # empty = not set yet (host_port of nothing gave " 3389": a FAIL on every new device, before any setting)
  local b p=""; b=$(cfg BROKER); [ -z "$b" ] || read -r b p <<< "$(host_port "$b")"
  if [ -z "$b" ]; then r WARN "Broker or PC" "not set yet"
  elif [ $ip = 0 ]; then r WARN "Broker or PC" "set, not checked: no address"
  elif timeout 4 bash -c "</dev/tcp/$b/$p" 2>/dev/null; then r OK "Broker or PC" "set, answers on port $p"
  else r FAIL "Broker or PC" "set, does not answer on port $p"; fi
  if [ -n "$(cfg MGMT_SHARE)" ]; then
    tail -1 "$OTR_LOG/report.log" 2>/dev/null | grep -q ' sent to ' && r OK "Management folder" "set, the last report was sent" || r WARN "Management folder" "set, the last report was not sent (see Diagnostics)"
  else r OK "Management folder" "not set (optional)"; fi
}
TB=$(mktemp); body > "$TB"; B=$(cat "$TB"); rm -f "$TB"   # in this shell: the counters stay
R="## OpenThinRDP hardware report

$OK OK, $WARN warnings, $FAIL problems ($(date '+%Y-%m-%d'))

$B"
echo "$R"
if [ "${1:-}" = --save ]; then
  mkdir -p "$OTR_LOG"; echo "$R" > "$OTR_LOG/selftest.md"
  T=$(mktemp /run/.selftest.XXXXXX); echo "$R" > "$T"; chmod 644 "$T"; mv -f "$T" /run/openthinrdp-selftest.md
  ev "hardware test: $OK OK, $WARN warnings, $FAIL problems"
fi
exit 0
