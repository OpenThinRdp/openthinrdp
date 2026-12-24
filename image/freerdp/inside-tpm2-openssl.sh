#!/bin/bash
# Runs inside a debian:trixie container of its own (build-debs.sh), before FreeRDP: the OpenSSL provider of the TPM
# (tpm2-openssl, Debian trixie source) with one change of ours, packaged as tpm2-openssl <version>+otr1, so it
# replaces Debian's package of the same version.
#
# Why: signing in with a PIN (otr/signin) keeps the user's private key in the TPM, and FreeRDP and Kerberos use it
# through this provider; the key never leaves the TPM. The key's parent is the endorsement hierarchy: its primary
# key is the same at every start and needs no password. The owner hierarchy, the only one the provider knew, often
# has a password set by the system the device came with (Windows, Dell ThinOS), and then no key can be made there.
# The change (tpm2-openssl-endorsement-parent.patch, for upstream too): a TSS2 key may name the endorsement
# hierarchy (0x4000000B) as its parent, like the owner hierarchy; anything else is a persistent key, as before.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
printf 'deb-src http://deb.debian.org/debian trixie main\n' >/etc/apt/sources.list.d/trixie-src.list
apt-get update -qq
apt-get install -y -qq --no-install-recommends dpkg-dev devscripts quilt >/dev/null
mkdir -p /t && cd /t
apt-get source -qq tpm2-openssl/trixie >/dev/null
apt-get build-dep -y -qq tpm2-openssl/trixie >/dev/null
cd /t/tpm2-openssl-*/
mkdir -p debian/patches
cp /tpm2-openssl-endorsement-parent.patch debian/patches/otr-endorsement-parent.patch
echo otr-endorsement-parent.patch >>debian/patches/series
QUILT_PATCHES=debian/patches quilt push -a -q >/dev/null
V=$(dpkg-parsechangelog -S Version)+otr1
DEBEMAIL=noreply@openthinrdp.invalid DEBFULLNAME=OpenThinRDP \
  dch -v "$V" "A TSS2 key may have the endorsement hierarchy as its parent (OpenThinRDP)." >/dev/null 2>&1
DEB_BUILD_OPTIONS=nocheck dpkg-buildpackage -b -uc -us >/t/build.log 2>&1 || {
  tail -40 /t/build.log
  exit 1
}
cp /t/tpm2-openssl_"$V"_*.deb /out/
echo "tpm2-openssl $V: $(ls /out/tpm2-openssl_*.deb)"
