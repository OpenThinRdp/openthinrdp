#!/bin/bash
# Runs inside a debian:trixie container of its own (build-debs.sh), before FreeRDP: MIT Kerberos from Debian forky, built
# into a folder of its own and packaged as openthinrdp-krb5. Debian's own Kerberos (1.21) stays the system's.
#
# Why: signing in with a PIN (pin-key.sh) is a smart card sign-in, and the device asks the domain controller for its
# ticket with the certificate (PKINIT). Domain controllers on Windows Server 2025 refuse a PKINIT request without the
# paChecksum2 field of MS-PKCA (KDC_ERR_PA_CHECKSUM_MUST_BE_INCLUDED, "Checksum must be included"): MIT Kerberos sends
# it from 1.22, Debian 13 has 1.21 and its security updates do not add it. Only FreeRDP uses this copy, and only for a
# PIN sign-in (kiosk.sh connect: LD_LIBRARY_PATH): everything else on the device keeps the system's libraries.
# The PKINIT module comes with it: Debian 13 does not install krb5-pkinit, and this copy finds its own module in its
# own folder (the plugin folder is built in).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
P=/usr/lib/openthinrdp/krb5
# The source is pinned like the live-build and x11-xserver-utils sources: one Debian source version, the SHA-256 of its
# .dsc (which lists the SHA-256 of every other file, checked by dpkg-source), from Debian's archive while it has it,
# else from snapshot.debian.org. The same commit builds the same package. To move to a newer Kerberos: the version and
# the SHA-256 of krb5_<version>.dsc, here only.
KRB5_SRC=1.22.3-1
KRB5_DSC_SHA256=1991e7daa0dba4dbc556f02973efe06e0ed213e7b130e7942a440abf606e60a3
apt-get update -qq
apt-get install -y -qq --no-install-recommends build-essential curl ca-certificates bison pkg-config libssl-dev libkeyutils-dev comerr-dev ss-dev >/dev/null
mkdir -p /k && cd /k
got=
for u in https://deb.debian.org/debian https://snapshot.debian.org/archive/debian/20261201T000000Z; do
  U=$u/pool/main/k/krb5
  curl -fsSL --retry 3 -o krb5.dsc "$U/krb5_$KRB5_SRC.dsc" || continue
  echo "$KRB5_DSC_SHA256  krb5.dsc" | sha256sum -c --quiet - || continue
  ok=1
  for f in $(sed -n '/^Checksums-Sha256:/,/^Files:/p' krb5.dsc | awk 'NF==3 {print $3}'); do
    curl -fsSL --retry 3 -o "$f" "$U/$f" || ok=
  done
  [ -n "$ok" ] && { got=1; break; }
done
[ -n "$got" ] || { echo "ERROR: krb5 $KRB5_SRC not found with its SHA-256"; exit 1; }
mv krb5.dsc krb5_$KRB5_SRC.dsc
dpkg-source -x krb5_$KRB5_SRC.dsc >/dev/null
S=$(ls -d /k/krb5-*/ | head -1); V=$(basename "$S" | sed 's/^krb5-//')
cd "$S/src"
# the client libraries and the PKINIT module only: no KDC, no LDAP, no admin tools are installed from this copy
./configure -q --prefix=$P --sysconfdir=/etc --localstatedir=/var --disable-rpath --without-ldap --without-system-verto \
  --with-system-et --with-system-ss --enable-dns-for-realm CFLAGS="-O2 -g" >> /k/build.log 2>&1 || { tail -40 /k/build.log; exit 1; }
make -j"${JOBS:-$(nproc)}" >> /k/build.log 2>&1 || { tail -40 /k/build.log; exit 1; }
make install DESTDIR=/k/root >> /k/build.log 2>&1 || { tail -40 /k/build.log; exit 1; }
D=/k/pkg; mkdir -p $D$P/lib/krb5/plugins/preauth $D/DEBIAN
for l in libkrb5.so.3 libk5crypto.so.3 libkrb5support.so.0 libgssapi_krb5.so.2; do cp -a /k/root$P/lib/$l* $D$P/lib/; done
cp /k/root$P/lib/krb5/plugins/preauth/pkinit.so $D$P/lib/krb5/plugins/preauth/
strip --strip-unneeded $D$P/lib/*.so.* $D$P/lib/krb5/plugins/preauth/pkinit.so
cp "$S/NOTICE" $D$P/NOTICE 2>/dev/null || true
A=$(dpkg --print-architecture)
cat > $D/DEBIAN/control <<EOF
Package: openthinrdp-krb5
Version: ${V}+otr1
Architecture: $A
Maintainer: OpenThinRDP <noreply@openthinrdp.invalid>
Depends: libc6, libcom-err2, libkeyutils1, libssl3t64
Section: libs
Priority: optional
Description: MIT Kerberos $V for the PIN sign-in of OpenThinRDP
 The client libraries and the PKINIT module of MIT Kerberos $V (Debian forky source), in $P.
 Only FreeRDP uses them, for a smart card sign-in with a PIN: Windows Server 2025 domain controllers
 need the paChecksum2 of PKINIT, which the Kerberos of Debian 13 does not send.
EOF
dpkg-deb --root-owner-group -b $D /out/openthinrdp-krb5_${V}+otr1_$A.deb >/dev/null
echo "Kerberos $V: /out/openthinrdp-krb5_${V}+otr1_$A.deb"
