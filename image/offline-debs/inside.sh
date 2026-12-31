#!/bin/bash
# In a trixie container (image/offline-debs/build.sh): into /out the .deb files of Debian that apt would download on a
# device of an earlier release (/baseline) to install the packages of the image (/list) and ours (/ours), and their
# Packages index.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
. /common.sh
apt-get -q update >/dev/null
apt-get -q install -y --no-install-recommends apt-utils >/dev/null
# from here on apt sees the archives of a device of ARCH, and nothing of this container
printf 'APT::Architecture "%s";\nAPT::Architectures { "%s"; };\n' "$ARCH" "$ARCH" >/etc/apt/apt.conf.d/99arch
rm -f /etc/apt/sources.list.d/* /etc/apt/sources.list
mirror=${MIRROR:-http://deb.debian.org/debian} parts="main contrib non-free non-free-firmware"
printf 'deb %s %s %s\n' "$mirror" trixie "$parts" "$mirror" trixie-updates "$parts" \
  "${MIRROR_SECURITY:-http://security.debian.org/debian-security}" trixie-security "$parts" \
  "$mirror" trixie-backports "$parts" >/etc/apt/sources.list
apt-get -q update >/dev/null
: >/tmp/needed
for status in /baseline/*."$ARCH".status.gz; do
  zcat "$status" >/tmp/status
  wanted=()
  for name in $(pkg_list "$ARCH" /list | grep -Ev '^(firmware-|linux-image-rpi|raspi-firmware)'); do
    grep -qx "Package: $name" /tmp/status || wanted+=("$name")
  done
  apt-get -s -o Dir::State::status=/tmp/status install --no-install-recommends "${wanted[@]}" /ours/*.deb >/tmp/plan ||
    { grep -E '^(E:| )' /tmp/plan; echo "ERROR: no plan for ${status##*/}"; exit 1; }
  sed -n 's/^Inst \([^ ]*\) \(\[[^]]*\] \)\?(\([^ ]*\) .*/\1=\3/p' /tmp/plan >/tmp/these
  echo "${status##*/}: $(wc -l </tmp/these) packages to install"
  cat /tmp/these >>/tmp/needed
done
# ours travel apart (debs/)
for deb in /ours/*.deb; do
  name=$(dpkg-deb -f "$deb" Package)
  sed -i "/^$name=/d" /tmp/needed
done
rm -f /out/*.deb /out/Packages
chmod 777 /out
cd /out
sort -u /tmp/needed | xargs -r apt-get -q download >/dev/null
apt-ftparchive packages . >Packages # empty when a device lacks nothing of Debian
chmod 644 ./*
chmod 755 /out
echo "$(find . -name '*.deb' | wc -l) .deb files, $(du -sh . | cut -f1)"
