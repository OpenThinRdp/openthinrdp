#!/bin/bash
# Broadcom's own Wi-Fi driver (wl, broadcom-sta, built into the image by image/chroot.sh) for a Broadcom card that
# no free driver runs: the BCM4360/4352 and the BCM4311/4312/4321/4322/4331 of many laptops of the Windows 7 years
# (Dell Wireless 1397, 1510, 1520..., the same chips under the names of HP, Lenovo and Apple). Their free driver, b43,
# needs a firmware Debian may not ship, so those PCs had no Wi-Fi at all. At boot, before the network: once
# the free drivers had their turn (udev), a Broadcom Wi-Fi card (PCI 14e4, class 0280) without a network interface
# that wl knows is given to wl. wl never loads by itself (modprobe.d, blacklist): it would take the cards the free
# brcmsmac and brcmfmac drivers run well. The module is not signed: with Secure Boot on the kernel refuses it, said in
# the events and in /run/openthinrdp-wl-secureboot (the kiosk tells to switch Secure Boot off). The card given to wl is
# remembered ($OTR_LIB/wl-card): a kernel Debian's security updates bring gets the module too (wl-build.sh new), and a
# start on a kernel that has none yet is said in the events.
# PCISYS: another /sys/bus/pci/devices, WL_ALIASES: the aliases of wl, MODPROBE: another modprobe, WL_CARD: another
# mark (the tests).
. /opt/openthinrdp/lib/common.sh
WL_CARD=${WL_CARD:-$OTR_LIB/wl-card}
mp() { ${MODPROBE:-modprobe} "$@"; }
# the Broadcom Wi-Fi cards: most PCs have none, and nothing more is done (no wait for udev at every start)
cards=()
for d in "${PCISYS:-/sys/bus/pci/devices}"/*; do
  [ "$(cat "$d/vendor" 2>/dev/null)" = 0x14e4 ] || continue
  case "$(cat "$d/class" 2>/dev/null)" in 0x0280*) cards+=("$d") ;; esac
done
[ ${#cards[@]} -gt 0 ] || {
  rm -f "$WL_CARD"; exit 0
}
A=${WL_ALIASES-$(modinfo -F alias wl 2>/dev/null)}
if [ -z "$A" ]; then
  [ -s "$WL_CARD" ] && {
    card=$(head -c 64 "$WL_CARD")
    when="it is built after the next Debian updates, with a network (a cable)"
    ev "Wi-Fi: Broadcom card $card needs Broadcom's driver (wl), not built for the kernel $(uname -r) yet: $when"
  }
  exit 0
fi
# the free drivers have their turn first (udev)
[ -n "${PCISYS:-}" ] || udevadm settle -t 20 2>/dev/null
want=""
for d in "${cards[@]}"; do
  # a network interface of its own, or of the bus core under it (b43 on bcma): a free driver runs it
  { compgen -G "$d/net/*" >/dev/null || compgen -G "$d/*/net/*" >/dev/null; } && continue
  m=$(cat "$d/modalias" 2>/dev/null)
  [ -n "$m" ] || continue
  while IFS= read -r a; do
    # shellcheck disable=SC2053  # the alias is a pattern
    [ -n "$a" ] && [[ ${m,,} == ${a,,} ]] && {
      want="${d##*/}"; break 2
    }
  done <<<"$A"
done
# (wl already loaded: the card is its own now, with its interface)
[ -n "$want" ] || {
  [ -d /sys/module/wl ] || rm -f "$WL_CARD"; exit 0
}
echo "$want" >"$WL_CARD"
# the free drivers that took it without running it let go; wl takes it
mp -r b43 b43legacy brcmsmac bcma ssb >/dev/null 2>&1
if mp wl 2>/dev/null; then
  ev "Wi-Fi: Broadcom card $want given to Broadcom's driver (wl)"
else
  if secure_boot; then
    : >/run/openthinrdp-wl-secureboot
    ev "Wi-Fi: Broadcom card $want needs Broadcom's driver (wl), refused with Secure Boot on"
  else ev "Wi-Fi: Broadcom card $want, Broadcom's driver (wl) did not load"; fi
  mp b43 >/dev/null 2>&1
  mp bcma >/dev/null 2>&1
fi
exit 0
