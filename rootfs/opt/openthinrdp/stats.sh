#!/bin/bash
# Anonymous data for the project (ANON_STATS, docs/privacy.md says the same, item by item):
#   full    (the default) once a week what the device is, how it is used and how well it runs; what went wrong at once
#   errors  only what went wrong, at once: what went wrong and on what (version, model)
#   off     nothing
# From report.sh, as said below (When). On by default (full): a new device says so at its first start, in a corner of
# the screen (a question would mostly get "no" from people who know nothing of it yet).
# Full, the week ("otr_week"): versions of OpenThinRDP and FreeRDP, maker and model, processor, memory in GB,
#   architecture, live or installed, language; the environment (domain or workgroup, broker or one PC, RD Gateway
#   yes/no, VPN kind, where updates come from, transport); what is used (password remembered, Wake-on-LAN, Bluetooth
#   device paired, cable or Wi-Fi, web button and browser, screen count, resolution class and scale, kinds of USB
#   devices plugged: camera, smart card, audio, storage, printer); installed alongside Windows, live with saved
#   settings; how it was used since the last send (sessions, days, hours in session, sessions over UDP or TCP) and how
#   fast (start to the sign-in screen, sign-in by step, latency), as numbers.
# Full and errors, what went wrong ("otr_errors"): counts per kind (sessions frozen or dropped, connections that
#   failed or timed out, failed updates, programs that crashed, graphics hangs, kernel errors, stops without a
#   shutdown, the checks of the hardware test that failed, firmware missing), with the exit code of FreeRDP, the name
#   of the program, of the check or of the firmware file; and whether the device is on a cable or on Wi-Fi and
#   connects to a broker or to one PC (never which).
# Never: the name of the device, its addresses (IP, MAC), users, domain, servers, settings or anything typed.
# Sent to PostHog in the EU (Frankfurt): no person profile; the country and city PostHog finds from the address are
# kept, the address is not (the project keeps no IP address).
# Every event carries the anonymous id of the device: a random number made on the device at its first send and kept in
# $OTR_LIB/anon-id, nothing derived from the hardware, a name or an address. It lets the project follow a device over
# time (does a fix help the device that had the problem?) and nothing more. Turning the data off deletes it, so turning
# them on again gives a new one; a live system that keeps nothing makes a new one at every start.
#   stats.sh          send when due
#   stats.sh --print  print what would be sent ("event key=value", one per line), send nothing
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/netif.sh"
. "$OTR/lib/apt.sh"
URL=${OTR_STATS_URL:-https://eu.i.posthog.com/batch/}
# the project key of PostHog: public, it can only send
KEY=phc_BEG5o8qxzJmJpuRfKbA9EZ6TvTy35NeDUFGWfbQx2cFx
STAMP=$OTR_LIB/stats-sent
ANONID=$OTR_LIB/anon-id

# printable, short, no line breaks: a value as it is sent
clean(){ printf '%s' "$1" | tr -c 'A-Za-z0-9 ._()+-' ' ' | tr -s ' ' | sed 's/^ //; s/ $//' | cut -c1-60; }
yn(){ if "$@" >/dev/null 2>&1; then echo yes; else echo no; fi; }
p(){ printf '%s\t%s\t%s\n' "$1" "$2" "$3"; }

# what the device is, in every event
base(){
  local e=$1 v m c f
  v=$(cat "$OTR/VERSION" 2>/dev/null); [ -n "$v" ] || v=unknown
  m=$(clean "$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null) $(cat /sys/class/dmi/id/product_name 2>/dev/null)")
  # the vendor names that say nothing more ("To be filled by O.E.M.", "System manufacturer")
  case "$m" in ""|*"O.E.M"*|*"System manufacturer"*|*"Default string"*) m=unknown ;; esac
  # the maker and model, as docs/privacy.md says, and nothing a person typed: both names are free text in the firmware
  # of a PC built by hand (a name, a site), so only a known maker keeps its model; any other is "other"
  case "${m,,}" in dell*|hp\ *|hp|hewlett*|lenovo*|asus*|acer*|fujitsu*|intel*|gigabyte*|msi*|micro-star*|supermicro*|apple*|microsoft*|samsung*|toshiba*|wyse*|igel*|raspberry*|vmware*|qemu*|innotek*|xen*|google*|zotac*|asrock*|shuttle*|advantech*|kontron*|medion*|beelink*|minisforum*|nec*|sony*|panasonic*|lg\ *|huawei*|futro*|hyper-v*|parallels*|kvm*|bochs*|unknown|"") ;; *) m=other ;; esac
  c=$(clean "$(sed -n 's/^model name[[:space:]]*: //p' /proc/cpuinfo | head -1)"); [ -n "$c" ] || c=$(clean "$(uname -m)")
  f=$(HOME=/root xfreerdp3 --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
  p "$e" version "$v"; p "$e" freerdp "${f:-unknown}"; p "$e" model "$m"; p "$e" cpu "$c"
  p "$e" ram_gb "$(awk '/^MemTotal:/ {printf "%d", ($2 / 1048576) + 0.5}' /proc/meminfo)"
  p "$e" arch "$(otr_arch)"
  if grep -qw 'boot=live' /proc/cmdline; then p "$e" mode live; else p "$e" mode installed; fi
  p "$e" language "$(cfg LANGUAGE)"
  # the random id of the site the manager wrote (privacy.md): which devices are of one site, never which site
  [[ $(cfg SITE_ID) =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] && p "$e" site "$(cfg SITE_ID)"
}

# what it connects to (a broker, one PC, not set) and how it is connected now: with the week and with what went wrong
place(){
  local x dev
  if [ -z "$(cfg BROKER)" ]; then x=none; elif [ -n "$(cfg LOAD_BALANCE_INFO)" ]; then x=broker; else x=pc; fi; p "$1" target "$x"
  dev=$(ip -4 route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") {print $(i + 1); exit}}')
  if [ -z "$dev" ]; then x=none; elif wifi_nics | grep -qx "$dev"; then x=wifi; else x=cable; fi; p "$1" network "$x"
}

# the environment and what is used (full)
environment(){
  local e=otr_week w mons=0 maxw=0 c x res
  p $e first "$(stamp_has "$STAMP" && echo no || echo yes)"
  p $e wifi_adapter "$(yn test -n "$(wifi_nics | head -1)")"
  # how many Wi-Fi networks it knows: a number, never a name
  p $e wifi_networks "$( ( . "$OTR/lib/secrets.sh"; . "$OTR/lib/eap.sh"; { cfg WIFI_SSID; for n in 2 3 4; do cfg WIFI_SSID_$n; done; wifi_known_names; } 2>/dev/null | grep -c . ) )"
  p $e tpm "$(yn test -e /dev/tpmrm0 -o -e /dev/tpm0)"
  p $e managed "$(yn test -n "$(cfg MGMT_SHARE)")"
  x=$(setup_kind); p $e setup "${x:-unset}"
  place $e
  p $e gateway "$(yn test -n "$(cfg RDP_GATEWAY)")"
  p $e vpn "$(cfg VPN)"; p $e update_from "$(cfg UPDATE_FROM)"; p $e transport "$(cfg TRANSPORT)"
  p $e remember_password "$(cfg REMEMBER_PASSWORD)"
  p $e wake_on_lan "$(yn test -n "$(cfg WAKE_MAC)" -o -n "$(ls "$OTR_LIB/wake" 2>/dev/null)")"
  p $e bluetooth_paired "$(yn test -n "$(ls -d /var/lib/bluetooth/*/??:??:??:??:??:?? 2>/dev/null)")"
  w=$(cfg WEB_BUTTON); [ -n "$(cfg KIOSK_URL)" ] && [ "${w:-none}" = none ] && w=kiosk; p $e web "${w:-none}"
  web_used && p $e browser "$(cfg BROWSER)"
  # the screens: how many, the class of the widest (its preferred mode), the resolution and the scale chosen
  for c in /sys/class/drm/card*-*; do
    [ "$(cat "$c/status" 2>/dev/null)" = connected ] || continue
    mons=$((mons + 1)); x=$(head -1 "$c/modes" 2>/dev/null | cut -dx -f1); [ "${x:-0}" -gt "$maxw" ] 2>/dev/null && maxw=$x
  done
  if [ "$maxw" -eq 0 ]; then res=unknown; elif [ "$maxw" -lt 1600 ]; then res=hd; elif [ "$maxw" -lt 2560 ]; then res=full-hd
  elif [ "$maxw" -lt 3840 ]; then res=qhd; else res=4k; fi
  p $e monitors "$mons"; p $e resolution_class "$res"
  if [ "$(cfg DISPLAY_RESOLUTION)" = native ]; then x=native; else x=fixed; fi; p $e resolution_setting "$x"
  p $e scale_setting "$(cfg DISPLAY_SCALE)"
  # the kinds of USB devices plugged now (the class of their interfaces), never which device
  for c in $(cat /sys/bus/usb/devices/*/bInterfaceClass 2>/dev/null | sort -u); do
    case $c in 0e) p $e usb camera ;; 0b) p $e usb smart-card ;; 01) p $e usb audio ;; 08) p $e usb storage ;; 07) p $e usb printer ;; esac
  done
  if grep -qw 'boot=live' /proc/cmdline; then p $e live_saved_settings "$(yn test -n "$(ls /run/live/persistence 2>/dev/null)")"
    # why a stick keeps nothing (persist.sh): on, made, off, no-room, not-a-live-stick (a stick of Ventoy, a DVD)
    p $e live_persistence "$(head -1 /run/openthinrdp-persist 2>/dev/null | tr -cd 'a-z ' | cut -c1-20 | tr ' ' -)"
  else p $e alongside_windows "$(yn grep -qs 'Windows Boot Manager' /boot/grub/grub.cfg)"; fi
}

# how the device was used since $1 and how fast it was, from its event log: numbers only (medians)
usage(){
  local from; from=$(date -d "@$1" '+%Y-%m-%d %H:%M:%S')
  awk -v f="$from" 'substr($0, 1, 19) > f' "$OTR_EVENTS" 2>/dev/null | awk '
    function med(a, n,   i, j, t) { for (i = 1; i < n; i++) for (j = i; j > 0 && a[j - 1] > a[j]; j--) { t = a[j]; a[j] = a[j - 1]; a[j - 1] = t }
      return n % 2 ? a[int(n / 2)] : (a[n / 2 - 1] + a[n / 2]) / 2 }
    BEGIN { ns = 0; nl = 0; nb = 0 }
    / session of .* opened \(/ { s++; day[substr($0, 1, 10)] = 1 }
    / session quality of / {
      if (match($0, /latency [0-9.]+ ms/)) lat[nl++] = substr($0, RSTART + 8, RLENGTH - 11) + 0
      if (match($0, /kbit\/s\), [0-9]+ (s|min)/)) { split(substr($0, RSTART + 9, RLENGTH - 9), d, " "); mins += (d[2] == "min") ? d[1] : d[1] / 60 }
      if ($0 ~ /, over UDP$/) udp++; else if ($0 ~ /, over TCP$/) tcp++ }
    / sign-in of .*: [0-9.]+ s \(broker [0-9.]+ s, VM [0-9.]+ s, Windows [0-9.]+ s\)/ {
      match($0, /: [0-9.]+ s \(broker [0-9.]+ s, VM [0-9.]+ s, Windows [0-9.]+ s\)/); x = substr($0, RSTART, RLENGTH)
      gsub(/[^0-9. ]/, " ", x); k = split(x, v, " +"); j = 0
      for (i = 1; i <= k; i++) if (v[i] != "" && v[i] != ".") w[j++] = v[i] + 0
      si[ns] = w[0]; sb[ns] = w[1]; sv[ns] = w[2]; sw[ns++] = w[3] }
    / sign-in screen ready [0-9]+ s after power on/ { match($0, /ready [0-9]+ s/); bt[nb++] = substr($0, RSTART + 6, RLENGTH - 8) + 0 }
    END {
      nd = 0; for (i in day) nd++
      printf "otr_week\tsessions\t%d\notr_week\tdays_used\t%d\n", s, nd
      printf "otr_week\tsession_hours\t%.1f\n", mins / 60
      if (udp + tcp) printf "otr_week\tsessions_udp\t%d\notr_week\tsessions_tcp\t%d\n", udp, tcp
      if (nl) printf "otr_week\tlatency_ms\t%.1f\n", med(lat, nl)
      if (ns) printf "otr_week\tsignin_s\t%.1f\notr_week\tsignin_broker_s\t%.1f\notr_week\tsignin_vm_s\t%.1f\notr_week\tsignin_windows_s\t%.1f\n", med(si, ns), med(sb, ns), med(sv, ns), med(sw, ns)
      if (nb) printf "otr_week\tstart_to_signin_s\t%d\n", med(bt, nb)
    }'
}

# what went wrong since $1, one line per occurrence: a fixed kind, for FreeRDP the number of its exit code, for a crash
# the name of the program. Never the text of a message (it holds users and servers). The check after saving the
# settings that finds the computer answering (rdp-answers) is the good outcome, not a problem.
problems(){
  local from i last
  from=$(date -d "@$1" '+%Y-%m-%d %H:%M:%S')
  # the events of the device
  awk -v f="$from" 'substr($0, 1, 19) > f' "$OTR_EVENTS" 2>/dev/null | sed -nE \
    -e 's/.*watchdog: FreeRDP received nothing over UDP.*/udp-stalled/p' \
    -e 's/.*power off with a session still open.*/switched-off-in-session/p' \
    -e 's/.*watchdog: FreeRDP .*/session-frozen/p' \
    -e 's/.*no desktop after [0-9]+ s, stopped.*/connect-timeout/p' \
    -e 's/.*attempt [0-9]+ for .* failed after .*\(code ([0-9]+), .*/connect-failed \1/p' \
    -e 's/.*session of .* DROPPED after .*\(VM restarting, code [0-9]+\): .*/session-dropped vm-restart/p' \
    -e 's/.*session of .* DROPPED after .*, code ([0-9]+)\): .*/session-dropped \1/p' \
    -e 's/.*session of .* dropped after .* before the desktop was ready \(code ([0-9]+)\).*/dropped-before-desktop \1/p' \
    -e 's/.*connection check of .*: (name|off|rdp-off|far|rdp-answers)$/cannot-connect \1/p' \
    -e 's/.*connection check after saving: (name|off|rdp-off|far)$/setup-check \1/p' \
    -e 's/.*connected after the connection help \(([a-z-]+)\).*/connected-after-help \1/p' \
    -e 's/.*sign-in refused for .* \(code ([0-9]+)\).*/sign-in-refused \1/p' \
    -e 's/.*software update .* FAILED.*/update-failed/p' \
    -e 's/.*the settings screen failed.*/screen-failed/p' \
    -e 's/.*hardware test: .*, [1-9][0-9]* problems$/hardware-test-problems/p'
  # the hardware test run since (selftest.sh --save, by itself at the first start of a live system): which of its
  # checks failed and, among its warnings, the graphics driver and the sound card missing, by the fixed name of the
  # check; the missing firmware by the name of its file (what the image lacks). Never the details of a check
  if awk -v f="$from" 'substr($0, 1, 19) > f' "$OTR_EVENTS" 2>/dev/null | grep -q 'hardware test: '; then
    sed -nE -e 's/^- `FAIL` \*\*([^*]+)\*\*.*/hardware-test-fail \1/p' \
      -e 's/^- `WARN` \*\*(Graphics driver|Sound)\*\*.*/hardware-test-warn \1/p' "$OTR_LOG/selftest.md" 2>/dev/null |
      awk '{k = $1; $1 = ""; sub(/^ /, ""); gsub(/ /, "-"); print k, tolower($0)}'
    # "firmware: failed to load X (-2)" and "firmware load for X failed with error -2", as the kernel writes them
    sed -n 's/^- `WARN` \*\*Missing firmware\*\*: //p' "$OTR_LOG/selftest.md" 2>/dev/null | tr ';' '\n' |
      sed -nE -e 's/.*failed to load ([^ ]+).*/\1/p' -e 's/.*load for ([^ ]+).*/\1/p' | tr '/' '_' |
      tr -c 'A-Za-z0-9._+\n-' '_' | cut -c1-60 | awk 'NF {print "missing-firmware", $1}'
  fi
  # the kernel: a program that crashed, the graphics stuck, errors of the kernel itself
  journalctl -k -q --no-pager -o cat --since "@$1" 2>/dev/null | sed -nE \
    -e 's/^([A-Za-z0-9_.-]+)\[[0-9]+\]: segfault at .*/crash \1/p' \
    -e 's/.*(GPU HANG|gpu hang|ring [a-z0-9]+ timeout).*/graphics-hang/p' \
    -e 's/.*(Oops|BUG: |Kernel panic|general protection fault).*/kernel-error/p'
  # a start after a stop that was no shutdown: a power cut, or frozen and switched off by hand
  # (only the boots that ended after $1, from one list of the boots; the older way when this journalctl has no JSON list)
  boots=$(journalctl --list-boots -q --no-pager -o json 2>/dev/null | python3 -c 'import sys, json
since = float(sys.argv[1])
try: b = json.load(sys.stdin)
except Exception: sys.exit(1)
for x in b[-31:]:
    if x.get("index", 0) < 0 and x.get("last_entry", 0) / 1e6 >= since: print(x["index"])' "$1" 2>/dev/null) ||
    boots=$(journalctl --list-boots -q --no-pager 2>/dev/null | awk '$1 < 0 {print $1}' | tail -n 30)
  for i in $boots; do
    last=$(journalctl -b "$i" -n 1 -q --no-pager -o short-unix 2>/dev/null)
    [ "${last%%.*}" -ge "$1" ] 2>/dev/null && [[ $last != *"Journal stopped"* ]] && echo "stopped-without-shutdown"
  done
}

# what went wrong since $1: counts per kind, and each kind with its code or name (nothing when nothing went wrong)
errors(){
  local t a b
  { problems "$1" | awk '{k[$1]++; if ($2 != "") c[$1 " " $2] = 1} END {for (i in k) print "K", k[i], i; for (i in c) print "C", i}' |
    while read -r t a b; do
      if [ "$t" = K ]; then p otr_errors "e_${b//-/_}" "$a"; else p otr_errors detail "$a $b"; fi
    done | sort
    # the disk is full (lib/apt.sh): nothing can be written, which is why a device may repeat itself; once a day at most
    disk_room 0 || [ $(( NOW - $(mt "$ESTAMP") )) -lt 86400 ] || p otr_errors disk_full yes; }
}

# When: what went wrong at once (the first error sent at the next report, which starts at every new event; more
# errors grouped, at most one send every 10 minutes); the week every 7 days, and at once after an update (a version not
# sent yet). Once a week only, an error would wait up to 7 days.
ESTAMP=$OTR_LIB/stats-errors-sent    # what went wrong is sent up to here
VSTAMP=$OTR_LIB/stats-version        # the version of the last week sent
CHECKED=$OTR_LIB/stats-errors-checked
FSTAMP=$OTR_LIB/stats-first-connection
NOW=$(date +%s); VER=$(cat "$OTR/VERSION" 2>/dev/null)
# The stamps are files whose time is the information (what was sent, up to when). On a full disk touch cannot create one
# that is missing, and a short text cannot be written: the same counts would be sent again at every report. stamp_set
# checks that the stamp really moved and keeps it in memory ($RUNST) when it did not; whatever reads a stamp takes the
# newer of the two, and the copy in memory goes as soon as the disk takes the stamp again.
RUNST=/run/openthinrdp/stats
mt(){ local a b; a=$(stat -L -c %Y "$1" 2>/dev/null || echo 0); b=$(stat -L -c %Y "$RUNST/${1##*/}" 2>/dev/null || echo 0); echo $(( a > b ? a : b )); }
stamp_has(){ [ -f "$1" ] || [ -f "$RUNST/${1##*/}" ]; }
# stamp_text FILE: the text of the newer of the two copies
stamp_text(){ local r=$RUNST/${1##*/}
  if [ -f "$r" ] && [ "$(stat -L -c %Y "$r")" -gt "$(stat -L -c %Y "$1" 2>/dev/null || echo 0)" ]; then cat "$r"; else cat "$1" 2>/dev/null; fi; }
# stamp_set FILE [TEXT]: FILE (with TEXT in it) dated now
stamp_set(){ local f=$1 r=$RUNST/${1##*/}
  { [ $# -lt 2 ] || printf '%s\n' "$2" > "$f"; } 2>/dev/null && touch -d "@$NOW" "$f" 2>/dev/null &&
    [ "$(stat -L -c %Y "$f" 2>/dev/null)" = "$NOW" ] && { rm -f "$r"; return 0; }
  mkdir -p "$RUNST" && { [ $# -lt 2 ] || printf '%s\n' "$2" > "$r"; } && touch -d "@$NOW" "$r"; }

# The first desktop of this device ("otr_first", full and errors): once, with how it got there: the minutes from
# the start of its event log (its first start) to that desktop, the attempts that failed before it, the help to connect
# it saw last (none, name, off, rdp-off, far, rdp-answers, password). With the new devices of the week (first=yes) it
# gives the share of devices that get to a desktop. A device that had a desktop before this version (its VERSION file
# is newer than that session) is only marked, nothing is sent. The live system without saved settings starts anew at
# every start, both counts with it.
first_connection(){ local r a t0 t1 n h
  stamp_has "$FSTAMP" && return 0
  r=$(awk -v inst="$(date -d "@$(mt "$OTR/VERSION")" '+%Y-%m-%d %H:%M:%S')" '
    NR == 1 { t0 = substr($0, 1, 19) }
    / attempt [0-9]+ for .* failed after / { n++ }
    / connection help shown \([a-z]+\): [a-z-]+$/ { h = $NF }
    / session of .* opened \(/ { t1 = substr($0, 1, 19); exit }
    END { if (t1 != "") print (t1 < inst ? "old" : "new") "|" t0 "|" t1 "|" n + 0 "|" (h == "" ? "none" : h) }' "$OTR_EVENTS" 2>/dev/null)
  [ -n "$r" ] || return 0
  IFS='|' read -r a t0 t1 n h <<< "$r"
  [ "$a" = old ] && { [ -n "$PRINTING" ] || stamp_set "$FSTAMP"; return 0; }
  p otr_first minutes "$(( ( $(date -d "$t1" +%s) - $(date -d "$t0" +%s) ) / 60 ))"
  p otr_first failed_attempts "$n"; p otr_first help "$h"
  p otr_first setup "$(setup_kind)"
}
# The hardware test ("otr_hardware", full and errors): what the device is made of and how its test went, once
# for each run of the test (selftest.sh --save, by itself in the background at the first start), sent as soon as there
# is a network: every check by its fixed name with OK, WARN or FAIL, and the controllers of the network, the Wi-Fi,
# the graphics and the sound by their PCI id with the driver that took them ("none": the card is there and nothing
# drives it, as the Wi-Fi of a laptop newer than the kernel). Never the details of a check.
HSTAMP=$OTR_LIB/stats-hardware-sent
hardware(){ local d c cl v dv drv k r n=0
  [ -s "$OTR_LOG/selftest.md" ] && [ "$(mt "$OTR_LOG/selftest.md")" -gt "$(mt "$HSTAMP")" ] || return 0
  sed -nE 's/^- `(OK|WARN|FAIL)` \*\*([^*]+)\*\*.*/\2\t\1/p' "$OTR_LOG/selftest.md" | while IFS=$'\t' read -r k r; do
    k=$(printf '%s' "$k" | tr 'A-Z ' 'a-z_' | tr -cd 'a-z0-9_' | cut -c1-40); [ -n "$k" ] && p otr_hardware "t_$k" "$r"
  done
  for d in /sys/bus/pci/devices/*; do
    { read -r c < "$d/class"; read -r v < "$d/vendor"; read -r dv < "$d/device"; } 2>/dev/null || continue
    case ${c:2:4} in 0280) cl=wifi ;; 02*) cl=net ;; 03*) cl=gpu ;; 0401|0403) cl=audio ;; *) continue ;; esac
    drv=$(readlink "$d/driver" 2>/dev/null); drv=${drv##*/}
    n=$((n + 1)); p otr_hardware "pci_${cl}_$n" "${v#0x}:${dv#0x} ${drv:-none}"
  done
  p otr_hardware kernel "$(uname -r | cut -d- -f1)"
}
# since the week sent last; the first time, the week before
week_since(){ if stamp_has "$STAMP"; then mt "$STAMP"; else echo $(( NOW - 604800 )); fi; }
week_due(){ ! stamp_has "$STAMP" || [ $(( NOW - $(mt "$STAMP") )) -ge 604800 ] || [ "$(stamp_text "$VSTAMP")" != "$VER" ]; }

# everything due at level $1: the week (full, when $2 is 1), and what went wrong since $3 (full and errors, only when
# something did). The count of problems of the week covers the whole week, the errors only what was not sent yet.
all(){
  local e w ws f
  e=$(errors "$3")
  f=$(first_connection)
  if [ -n "$f" ] && [ "$1" != off ]; then base otr_first; printf '%s\n' "$f"; fi
  f=$(hardware)
  if [ -n "$f" ] && [ "$1" != off ]; then base otr_hardware; printf '%s\n' "$f"; fi
  if [ "$1" = full ] && [ "$2" = 1 ]; then
    ws=$(week_since); if [ "$ws" = "$3" ]; then w=$e; else w=$(errors "$ws"); fi
    base otr_week; environment; usage "$(week_since)"; p otr_week problems "$(printf '%s\n' "$w" | grep -c "$(printf '\te_')")"
  fi
  if [ -n "$e" ] && [ "$1" != off ]; then base otr_errors; place otr_errors; printf '%s\n' "$e"; fi
}

# the anonymous id of the device (see the top): made at the first send. Kept in memory ($RUNST) when the disk does not
# take it, so the device keeps one id while it runs
anon_id(){ local i f r=$RUNST/anon-id
  for f in "$ANONID" "$r"; do i=$(cat "$f" 2>/dev/null); [[ $i =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ ]] && { echo "$i"; return; }; done
  i=$(cat /proc/sys/kernel/random/uuid)
  if ! { printf '%s\n' "$i" > "$ANONID.new" && mv -f "$ANONID.new" "$ANONID"; } 2>/dev/null; then
    rm -f "$ANONID.new"; mkdir -p "$RUNST" && printf '%s\n' "$i" > "$r"
  fi
  echo "$i"; }

# a feature in beta (the sign-in with a PIN, a badge or a QR card) makes it full, whatever ANON_STATS says (anon_effective)
LEVEL=$(anon_effective "${OTR_STATS_ANON:-}")
if [ "${1:-}" = --print ]; then PRINTING=1; all "$LEVEL" 1 "$(week_since)" | awk -F'\t' '{print $1 " " $2 "=" $3}'; exit 0; fi
# data off: the anonymous id goes, so turning them on again starts from a new one
[ "$LEVEL" = off ] && { anon_forget; exit 0; }
# one send at a time (report.sh starts this every 5 minutes and at every new event)
exec 9> "$OTR_LIB/stats.lock"; flock -n 9 || exit 0
WEEK=""; week_due && WEEK=1
# what went wrong since the last send of it (never before the week sent last: that one had it)
ES=$(week_since); [ "$(mt "$ESTAMP")" -gt "$ES" ] && ES=$(mt "$ESTAMP")
# looking costs a read of the journal: only when something new was written, or every hour (the kernel's own errors)
if [ -z "$WEEK" ]; then
  [ "$(mt "$OTR_EVENTS")" -gt "$(mt "$CHECKED")" ] || [ $(( NOW - $(mt "$CHECKED") )) -ge 3600 ] || exit 0
  touch "$CHECKED"
  # errors already sent less than 10 minutes ago: the next ones together, at a later report
  [ $(( NOW - $(mt "$ESTAMP") )) -ge 600 ] || { touch -d "@$(( $(mt "$ESTAMP") ))" "$CHECKED"; exit 0; }
fi
D=$(all "$LEVEL" "$WEEK" "$ES")
# nothing to send (errors only, or nothing went wrong): the week is checked
if [ -z "$D" ]; then [ -n "$WEEK" ] && { stamp_set "$STAMP"; stamp_set "$VSTAMP" "$VER"; }; exit 0; fi
SENT_E=""; printf '%s\n' "$D" | grep -q "^otr_errors" && SENT_E=1
SENT_F=""; printf '%s\n' "$D" | grep -q "^otr_first" && SENT_F=1
SENT_H=""; printf '%s\n' "$D" | grep -q "^otr_hardware" && SENT_H=1
AID=$(anon_id)
# python3 is in the image, curl is not. One request with every event: sent when PostHog answers 200, else tried again
# at the next report
if printf '%s\n' "$D" | python3 -c '
import json, sys, datetime, urllib.request
url, key = sys.argv[1], sys.argv[2]
sid = sys.argv[3]   # the anonymous id of the device, a random number made on it
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
ev = {}
for line in sys.stdin.read().splitlines():
    e, k, v = (line.split("\t") + ["", ""])[:3]
    props = ev.setdefault(e, {"$process_person_profile": False, "$lib": "openthinrdp"})
    if v.lstrip("-").isdigit():
        v = int(v)
    elif v.replace(".", "", 1).lstrip("-").isdigit():
        v = float(v)
    if k in ("usb", "detail"):
        props.setdefault(k, []).append(v)
    else:
        props[k] = v
batch = [{"event": e, "distinct_id": sid, "timestamp": now, "properties": pr} for e, pr in ev.items()]
req = urllib.request.Request(url, data=json.dumps({"api_key": key, "batch": batch}).encode(),
                             headers={"Content-Type": "application/json", "User-Agent": "OpenThinRDP"})
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception:
    sys.exit(1)' "$URL" "$KEY" "$AID" 2>/dev/null; then
  [ -n "$WEEK" ] && { stamp_set "$STAMP"; stamp_set "$VSTAMP" "$VER"; }
  [ -n "$SENT_E" ] && stamp_set "$ESTAMP"
  [ -n "$SENT_F" ] && stamp_set "$FSTAMP"
  [ -n "$SENT_H" ] && stamp_set "$HSTAMP"
else
  rm -f "$CHECKED"     # not sent (no internet): tried again at the next report
fi
exit 0
