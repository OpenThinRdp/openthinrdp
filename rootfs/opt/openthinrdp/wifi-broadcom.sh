#!/bin/bash
# Broadcom's own Wi-Fi driver (wl, broadcom-sta, built into the image by image/lb/hook.chroot) for a Broadcom card that
# no free driver runs: the BCM4360/4352 and the BCM4311/4312/4321/4322/4331 of many laptops of the Windows 7 years
# (Dell Wireless 1397, 1510, 1520..., the same chips under the names of HP, Lenovo and Apple). Their free driver, b43,
# needs a firmware Debian may not ship, so those PCs had no Wi-Fi at all (0.4.7). At boot, before the network: once
# the free drivers had their turn (udev), a Broadcom Wi-Fi card (PCI 14e4, class 0280) without a network interface
# that wl knows is given to wl. wl never loads by itself (modprobe.d, blacklist): it would take the cards the free
# brcmsmac and brcmfmac drivers run well. The module is not signed: with Secure Boot on the kernel refuses it, said in
# the events and in /run/openthinrdp-wl-secureboot (the kiosk tells to switch Secure Boot off).
# PCISYS: another /sys/bus/pci/devices, WL_ALIASES: the aliases of wl, MODPROBE: another modprobe (the tests).
. /opt/openthinrdp/lib/common.sh
A=${WL_ALIASES-$(modinfo -F alias wl 2>/dev/null)}
[ -n "$A" ] || exit 0
[ -n "${PCISYS:-}" ] || udevadm settle -t 20 2>/dev/null
mp(){ ${MODPROBE:-modprobe} "$@"; }
secure_boot(){ [ "$(od -An -t u1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | awk '{print $NF}')" = 1 ]; }
want=""
for d in "${PCISYS:-/sys/bus/pci/devices}"/*; do
  [ "$(cat "$d/vendor" 2>/dev/null)" = 0x14e4 ] || continue
  case "$(cat "$d/class" 2>/dev/null)" in 0x0280*) ;; *) continue ;; esac
  # a network interface of its own, or of the bus core under it (b43 on bcma): a free driver runs it
  compgen -G "$d/net/*" >/dev/null || compgen -G "$d/*/net/*" >/dev/null && continue
  m=$(cat "$d/modalias" 2>/dev/null); [ -n "$m" ] || continue
  while IFS= read -r a; do
    # shellcheck disable=SC2053  # the alias is a pattern
    [ -n "$a" ] && [[ ${m,,} == ${a,,} ]] && { want="${d##*/}"; break 2; }
  done <<< "$A"
done
[ -n "$want" ] || exit 0
# the free drivers that took it without running it let go; wl takes it
mp -r b43 b43legacy brcmsmac bcma ssb >/dev/null 2>&1
if mp wl 2>/dev/null; then
  ev "Wi-Fi: Broadcom card $want given to Broadcom's driver (wl)"
else
  if secure_boot; then : > /run/openthinrdp-wl-secureboot; ev "Wi-Fi: Broadcom card $want needs Broadcom's driver (wl), refused with Secure Boot on"
  else ev "Wi-Fi: Broadcom card $want, Broadcom's driver (wl) did not load"; fi
  mp b43 >/dev/null 2>&1; mp bcma >/dev/null 2>&1
fi
exit 0
