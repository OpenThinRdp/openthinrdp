#!/bin/bash
# Runs inside a debian:trixie container of the architecture to build (build-deb.sh): xrandr, xset and xhost of Debian's
# x11-xserver-utils, one source at one version checked by its SHA-256, in the package openthinrdp-x11-tools. The only
# three programs of x11-xserver-utils the devices run (the screens, the energy saving, the access to the display):
# the Debian package brings eleven more and, for xrdb, the C preprocessor (cpp, ~35 MB installed).
set -euo pipefail
. /x11-tools.conf
export DEBIAN_FRONTEND=noninteractive
source_tree() {
  # what Debian builds the package with (its build dependencies)
  echo 'deb-src http://deb.debian.org/debian trixie main' >/etc/apt/sources.list.d/src.list
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends ca-certificates curl build-essential dpkg-dev >/dev/null
  apt-get build-dep -y -qq x11-xserver-utils >/dev/null
  mkdir -p /b && cd /b
  for u in "${MIRROR:-https://deb.debian.org/debian}" https://snapshot.debian.org/archive/debian/20250823T024047Z; do
    curl -fsSL --retry 3 -o $X11T_SOURCE "$u/pool/main/x/x11-xserver-utils/$X11T_SOURCE" &&
      echo "$X11T_SHA256  $X11T_SOURCE" | sha256sum -c --quiet - && break
    rm -f $X11T_SOURCE
  done
  [ -f $X11T_SOURCE ] || {
    echo "$X11T_SOURCE not found with its SHA-256"
    exit 1
  }
  tar -xf $X11T_SOURCE && cd x11-xserver-utils*/
  # Debian's own changes to the programs, as its package has them
  [ ! -f debian/patches/series ] || for x in $(grep -v '^#' debian/patches/series); do
    patch -s -p1 <debian/patches/$x
    echo "Debian patch: $x"
  done
}

build() {
  P=/b/d/debian/openthinrdp-x11-tools # where Debian's tools look for the files of a package
  for t in xrandr xset xhost; do
    (cd $t && ./configure -q --prefix=/usr >/dev/null && make -s -j"$(nproc)" >/dev/null &&
      install -D -s -m755 $t $P/usr/bin/$t)
  done
  install -D -m644 debian/copyright $P/usr/share/doc/openthinrdp-x11-tools/copyright
}

package() {
  # the libraries the three programs use, as Debian's tools find them
  printf 'Source: openthinrdp-x11-tools\n\nPackage: openthinrdp-x11-tools\nArchitecture: any\n' >/b/d/debian/control
  DEP=$(cd /b/d && dpkg-shlibdeps -O $P/usr/bin/* | sed -n 's/^shlibs:Depends=//p')
  ARCH=$(dpkg --print-architecture)
  mkdir -p $P/DEBIAN
  cat >$P/DEBIAN/control <<CTL
Package: openthinrdp-x11-tools
Version: $X11T_VERSION
Architecture: $ARCH
Maintainer: OpenThinRDP <noreply@openthinrdp.invalid>
Installed-Size: $(du -sk --exclude=DEBIAN $P | cut -f1)
Depends: $DEP
Conflicts: x11-xserver-utils
Replaces: x11-xserver-utils
Section: x11
Priority: optional
Description: xrandr, xset and xhost of x11-xserver-utils, for OpenThinRDP
 The three programs of x11-xserver-utils an OpenThinRDP thin client runs, built from Debian's source of
 x11-xserver-utils $X11T_VERSION, without the other programs of that package and without the C preprocessor xrdb needs.
CTL
  mkdir -p /out
  dpkg-deb --root-owner-group -Zxz -b $P /out/openthinrdp-x11-tools_${X11T_VERSION}_$ARCH.deb >/dev/null
  cd /out && sha256sum *.deb >SHA256SUMS && cat SHA256SUMS
  dpkg-deb -I openthinrdp-x11-tools_${X11T_VERSION}_$ARCH.deb | grep -E 'Installed-Size|Depends'
}

source_tree
build
package
