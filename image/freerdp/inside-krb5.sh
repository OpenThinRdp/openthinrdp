#!/bin/bash
# Runs inside a debian:trixie container of its own (build-debs.sh), before FreeRDP: MIT Kerberos from MIT's release,
# built into a folder of its own and packaged as openthinrdp-krb5. Debian's own Kerberos (1.21) stays the system's.
#
# Why: signing in with a PIN (otr/signin) is a smart card sign-in, and the device asks the domain controller for its
# ticket with the certificate (PKINIT). Domain controllers on Windows Server 2025 refuse a PKINIT request without the
# paChecksum2 field of MS-PKCA (KDC_ERR_PA_CHECKSUM_MUST_BE_INCLUDED, "Checksum must be included"): MIT Kerberos sends
# it from 1.22, Debian 13 has 1.21 and its security updates do not add it. Only FreeRDP uses this copy, and only for a
# PIN sign-in (LD_LIBRARY_PATH): everything else on the device keeps the system's libraries.
# The PKINIT module comes with it: Debian 13 does not install krb5-pkinit, and this copy finds its own module in its
# own folder (the plugin folder is built in).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
P=/usr/lib/openthinrdp/krb5
KRB5=1.22.5
[ -z "${KEEP_APT:-}" ] || rm -f /etc/apt/apt.conf.d/docker-clean # what is downloaded stays (build-debs.sh)
apt-get update -qq
apt-get install -y -qq --no-install-recommends build-essential curl ca-certificates bison pkg-config libssl-dev \
  libkeyutils-dev comerr-dev ss-dev >/dev/null
mkdir -p /k && cd /k
# MIT's own release, always the same: its SHA-256, taken from the archive whose signature by MIT's release key
# (Greg Hudson, C4493CB739F4A89F9852CBC20CBA08575F8372DF) was checked. A newer one: its version and its SHA-256
curl -fsSL --retry 3 -o krb5.tar.gz "https://web.mit.edu/kerberos/dist/krb5/${KRB5%.*}/krb5-$KRB5.tar.gz"
echo "b46a99a5e56ea8f027e9315dd0a149f37b72257d56c61d415d6293d43674f43d  krb5.tar.gz" | sha256sum -c --quiet -
tar -xzf krb5.tar.gz && mv "krb5-$KRB5" krb5
cd krb5/src
# the client libraries and the PKINIT module only: no KDC, no LDAP, no admin tools are installed from this copy
# logged COMMAND: quiet; its failure shows the end of what was written
logged() {
  "$@" >>/k/build.log 2>&1 || {
    tail -40 /k/build.log
    exit 1
  }
}
logged ./configure -q "--prefix=$P" --sysconfdir=/etc --localstatedir=/var --disable-rpath --without-ldap \
  --without-system-verto --with-system-et --with-system-ss --enable-dns-for-realm CFLAGS="-O2 -g"
logged make -j"${JOBS:-$(nproc)}"
logged make install DESTDIR=/k/root
D=/k/pkg
mkdir -p "$D$P/lib/krb5/plugins/preauth" "$D/DEBIAN"
for l in libkrb5.so.3 libk5crypto.so.3 libkrb5support.so.0 libgssapi_krb5.so.2; do
  cp -a /k/root"$P"/lib/"$l"* "$D$P/lib/"
done
cp "/k/root$P/lib/krb5/plugins/preauth/pkinit.so" "$D$P/lib/krb5/plugins/preauth/"
strip --strip-unneeded "$D$P"/lib/*.so.* "$D$P/lib/krb5/plugins/preauth/pkinit.so"
cp /k/krb5/NOTICE "$D$P/NOTICE" 2>/dev/null || true
A=$(dpkg --print-architecture)
cat >$D/DEBIAN/control <<EOF
Package: openthinrdp-krb5
Version: $KRB5+otr1
Architecture: $A
Maintainer: OpenThinRDP <noreply@openthinrdp.invalid>
Depends: libc6, libcom-err2, libkeyutils1, libssl3t64
Section: libs
Priority: optional
Description: MIT Kerberos $KRB5 for the PIN sign-in of OpenThinRDP
 The client libraries and the PKINIT module of MIT Kerberos $KRB5 (MIT release), in $P.
 Only FreeRDP uses them, for a smart card sign-in with a PIN: Windows Server 2025 domain controllers
 need the paChecksum2 of PKINIT, which the Kerberos of Debian 13 does not send.
EOF
dpkg-deb --root-owner-group -b "$D" "/out/openthinrdp-krb5_$KRB5+otr1_$A.deb" >/dev/null
echo "Kerberos $KRB5: /out/openthinrdp-krb5_$KRB5+otr1_$A.deb"
