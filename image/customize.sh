#!/bin/bash
# mmdebstrap customize hook of both images (common.sh otr_rootfs): OpenThinRDP into the new system in $1 (rootfs,
# site, branding, FreeRDP and the other packages built here), then chroot.sh inside it.
#   customize.sh DIR ARCH
set -euo pipefail
T=$1; ARCH=$2; B=/build; S=$B/site
. "$S/build.conf"
. $B/image/common.sh   # get, rgb, site_copy, freerdp_copy
V=$(cat $B/VERSION)
site_colors
inch(){ chroot "$T" "$@"; }   # a command inside the new system

# owned by root and with the modes of the system whatever the checkout (as install.sh does on a device): a checkout
# owned by uid 1000 would give /etc to the kiosk account
R=$(mktemp -d); cp -a $B/rootfs/. "$R/"; mkdir -p "$R/opt/openthinrdp/lang"; cp $B/translations/*.txt "$R/opt/openthinrdp/lang/"; chmod -R u=rwX,go=rX "$R"
cp -a --no-preserve=ownership "$R/." "$T/"; rm -rf "$R"
echo "$V" > "$T/opt/openthinrdp/VERSION"
mkdir -p "$T/etc/openthinrdp/ca" "$T/opt/openthinrdp/branding" "$T/usr/share/plymouth/themes/openthinrdp"
[ -f $S/site.conf ] && cp $S/site.conf "$T/etc/openthinrdp/site.conf"
for f in logo splash; do if [ -f $S/$f.png ]; then cp $S/$f.png "$T/opt/openthinrdp/branding/"; else cp $B/image/branding/$f.png "$T/opt/openthinrdp/branding/"; fi; done
# the project's logo on its dark card for light site colours (lib/common.sh otr_image_splash); not with a site picture
[ -f $S/splash.png ] || cp $B/image/branding/splash-card.png "$T/opt/openthinrdp/branding/"
cp "$( . "$T/opt/openthinrdp/lib/common.sh"; OTR=$T/opt/openthinrdp; otr_image_splash "$(get BG_TOP)" "$(get BG_BOTTOM)" )" "$T/usr/share/plymouth/themes/openthinrdp/logo.png"
cp $B/image/plymouth/openthinrdp.plymouth "$T/usr/share/plymouth/themes/openthinrdp/"
sed -e "s/@TOP@/$(rgb "$(get BG_TOP)")/" -e "s/@BOTTOM@/$(rgb "$(get BG_BOTTOM)")/" $B/image/plymouth/openthinrdp.script > "$T/usr/share/plymouth/themes/openthinrdp/openthinrdp.script"
site_copy $S/ca "*.crt" "$T/etc/openthinrdp/ca"
for f in smb.cred update-key.asc update-key-mldsa.pem authorized_keys; do [ -f $S/$f ] && cp $S/$f "$T/etc/openthinrdp/"; done

# updates of a device install no recommended package either
printf 'APT::Install-Recommends "false";\nAptitude::Recommends-Important "false";\n' > "$T/etc/apt/apt.conf.d/00recommends"
rm -f "$T/etc/apt/apt.conf.d/99mmdebstrap"
echo thinclient > "$T/etc/hostname"
printf '127.0.0.1\tlocalhost\n127.0.1.1\tthinclient\n::1\t\tlocalhost ip6-localhost ip6-loopback\n' > "$T/etc/hosts"
# network: apply.sh writes the adapters at the first start
printf 'source /etc/network/interfaces.d/*\n\nauto lo\niface lo inet loopback\n' > "$T/etc/network/interfaces"

# the live system copied into memory at start, when the PC has enough (in the initramfs: chroot.sh checks it)
[ $ARCH = arm64 ] || install -D -m 0644 $B/image/live-toram.sh "$T/usr/lib/live/boot/9991-openthinrdp-toram.sh"

# --- the packages built here or brought by the site, and only those of this architecture
mkdir -p "$T/tmp/otr-debs"
for d in $S/debs/*.deb; do
  [ -f "$d" ] || continue
  case "$(dpkg-deb -f "$d" Architecture)" in "$ARCH"|all) cp "$d" "$T/tmp/otr-debs/" ;; *) echo "skipped (not $ARCH): ${d##*/}" ;; esac
done
A=; [ $ARCH = amd64 ] || A=-$ARCH
if [ "$FREERDP_FROM" = openthinrdp ]; then
  . $B/image/freerdp/freerdp.conf
  freerdp_copy /out/freerdp/$FREERDP_COMMIT$A "$T/tmp/otr-debs" >/dev/null
fi
# xrandr, xset and xhost (image/x11-tools)
X11T=$(sed -n 's/^VER=//p' $B/image/x11-tools/inside-deb.sh)
cp /out/x11-tools/$X11T$A/*.deb "$T/tmp/otr-debs/"
mapfile -t DEBS < <(cd "$T" && ls tmp/otr-debs/*.deb | sed 's|^|/|')
inch apt-get install -y -q "${DEBS[@]}"
rm -rf "$T/tmp/otr-debs"

# --- the settings of the build for chroot.sh, then chroot.sh (accounts, services, language, splash, initramfs)
[ $ARCH != arm64 ] || . $B/image/rpi/customize.sh
# (%q: the password hash is full of "$", and chroot.sh sources this file)
printf 'LOCALE=%q\nTIMEZONE=%q\nKEYBOARD=%q\nFREERDP_FROM=%q\nADMIN_PASSWORD_HASH=%q\n' "$LOCALE" "$TIMEZONE" "$KEYBOARD" "$FREERDP_FROM" "${ADMIN_PASSWORD_HASH:-}" > "$T/etc/openthinrdp/build.env"
# what the installer asks of build.conf (otr/install)
printf 'AUTO_INSTALL=%s\nINSTALL_DISK=%s\nLOCALE=%s\n' "${AUTO_INSTALL:-yes}" "${INSTALL_DISK:-}" "$LOCALE" > "$T/etc/openthinrdp/install.conf"
cp $B/image/chroot.sh "$T/tmp/openthinrdp.chroot"
inch bash /tmp/openthinrdp.chroot
rm -f "$T/tmp/openthinrdp.chroot" "$T/etc/openthinrdp/build.env"
[ $ARCH != arm64 ] || rpi_boot_files
