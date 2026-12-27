#!/bin/bash
# The check of a build of FreeRDP, inside a plain Debian 13 container (started by build-debs.sh, the packages in /out):
# each package is of the architecture ARCH, they install together, xfreerdp3 answers and has the UDP transport.
set -e
for d in /out/*.deb; do
  a=$(dpkg-deb -f "$d" Architecture)
  [ "$a" = "$ARCH" ] || [ "$a" = all ] || {
    echo "${d##*/} is for $a, not $ARCH"
    exit 1
  }
done
echo "deb http://deb.debian.org/debian trixie-backports main" >/etc/apt/sources.list.d/backports.list
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends /out/*.deb >/dev/null
echo "$(uname -m): $(xfreerdp3 --version | head -1)"
xfreerdp3 --buildconfig | grep -o "WITH_RDPEUDP=ON" || {
  echo "no UDP transport in this build"
  exit 1
}
