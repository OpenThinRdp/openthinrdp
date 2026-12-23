#!/bin/bash
# Broadcom's own Wi-Fi driver (wl, broadcom-sta-dkms of Debian, non-free) built for a kernel. Only the module stays, in
# /usr/lib/modules/<kernel>/extra: the kernel headers, DKMS and the compiler the build installs go away again (the
# packages it added, and only those).
#   wl-build.sh KERNEL   for that kernel: the image (image/chroot.sh)
#   wl-build.sh new      on a device whose Broadcom card runs with wl (wifi-broadcom.sh, $OTR_LIB/wl-card, or wl
#                        loaded now): for every kernel installed that has no wl, after Debian's security updates
#                        (apt-daily-upgrade.service) and after an update of ours. A security update of the kernel is a
#                        new kernel, with a folder of modules of its own: a module left with the kernel
#                        of the image would give the first start on the new one no Wi-Fi. A kernel removed since leaves
#                        no wl behind. What the last build printed: $OTR_LIB/wl-build.log.
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/apt.sh"
WL_CARD=${WL_CARD:-$OTR_LIB/wl-card}
WL_LOG=$OTR_LIB/wl-build.log # what the last build on the device printed
shopt -s nullglob

wl_has() { compgen -G "/usr/lib/modules/$1/extra/wl.ko*" >/dev/null; }

# wl_build KERNEL: built and in place (0), or not (1, and why on the last line of the output)
wl_build() {
  local k=$1 v wl t before gone why=""
  t=$(mktemp -d) || return 1
  before=$(dpkg-query -W -f '${Package}\n' | sort)
  if apt_install "linux-headers-$k" broadcom-sta-dkms; then
    v=$(dpkg-query -W -f '${Version}' broadcom-sta-dkms | cut -d- -f1)
    dkms status -m broadcom-sta -k "$k" | grep -q installed || dkms install -m broadcom-sta -v "$v" -k "$k" ||
      tail -30 "/var/lib/dkms/broadcom-sta/$v/build/make.log" 2>/dev/null
    wl=$(find /var/lib/dkms/broadcom-sta "/usr/lib/modules/$k" -name 'wl.ko*' 2>/dev/null | grep -F "/$k/" | head -1)
    if [ -z "$wl" ]; then
      why="the module did not build for the kernel $k"
    else cp "$wl" "$t/" || why="the module could not be copied"; fi
  else why="the kernel headers or broadcom-sta-dkms could not be installed"; fi
  # what the build added goes away again (its module too, from where DKMS put it); the copy takes its place
  # (apt_purge_only: nothing else goes with them; when apt would take another package the added ones stay, and it
  # is said)
  # shellcheck disable=SC2046  # one package name per word
  gone=$(apt_purge_only "" $(comm -13 <(echo "$before") <(dpkg-query -W -f '${Package}\n' | sort))) || {
    echo "the packages the build added stayed: $gone" >&2
    ev "Wi-Fi: the packages of the build of wl stayed: $gone"
  }
  if [ -z "$why" ]; then
    wl=$(ls "$t"/wl.ko*)
    install -D -m 644 "$wl" "/usr/lib/modules/$k/extra/${wl##*/}" && depmod -a "$k" ||
      why="the module could not be put in place"
  fi
  rm -rf "$t"
  [ -z "$why" ] || {
    echo "$why"
    return 1
  }
}

case "${1:-}" in
  new)
    otr_installed || exit 0
    [ -s "$WL_CARD" ] || [ -d /sys/module/wl ] || exit 0
    for d in /usr/lib/modules/*/; do
      k=$(basename "$d")
      if [ ! -e "/boot/vmlinuz-$k" ] && [ ! -d "${d}kernel" ]; then
        # a kernel removed: dpkg took its files, not the module this script put there
        rm -f "$d"extra/wl.ko*
        rmdir "$d"extra "$d" 2>/dev/null
        continue
      fi
      wl_has "$k" && continue
      why=$(apt_update || echo "no Debian mirror")
      [ -n "$why" ] || why=$(apt_fits "linux-headers-$k" broadcom-sta-dkms)
      [ -n "$why" ] || { wl_build "$k" >"$WL_LOG" 2>&1 || why=$(tail -n 1 "$WL_LOG"); }
      if [ -z "$why" ]; then
        ev "Wi-Fi: Broadcom's driver (wl) built for the kernel $k, which came with Debian's updates"
      else
        after="tried again after the next Debian updates"
        ev "Wi-Fi: Broadcom's driver (wl) not built for the kernel $k: $why; $after"
      fi
    done
    ;;
  [0-9]*)
    # a kernel version only, as a name of one folder of /usr/lib/modules
    [[ $1 =~ ^[0-9][0-9A-Za-z._+-]*$ ]] || {
      echo "usage: wl-build.sh new | KERNEL"
      exit 2
    }
    [ -d "/usr/lib/modules/$1" ] || {
      echo "wl-build.sh: no kernel $1"
      exit 1
    }
    wl_build "$1"
    ;;
  *)
    echo "usage: wl-build.sh new | KERNEL"
    exit 2
    ;;
esac
