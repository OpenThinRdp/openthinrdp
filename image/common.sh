# What the PC image (image/iso/inside.sh) and the Raspberry Pi image (image/rpi/inside.sh) do the same way. Sourced
# with B (the source tree) and S (the site folder) set.

# get KEY: a setting of the site, else its default
get(){ sed -n "s/^$1=//p" "$S/site.conf" "$B/rootfs/opt/openthinrdp/defaults.conf" 2>/dev/null | grep -v '^$' | head -1; }

# rgb #rrggbb: "r, g, b" between 0 and 1, as Plymouth wants it
rgb(){ local h=${1#\#}
       awk -v h="$h" 'BEGIN{ for(i=0;i<3;i++){ x=substr(h,i*2+1,2); v=0; for(j=1;j<=2;j++){ c=index("0123456789abcdef", tolower(substr(x,j,1)))-1; v=v*16+c }; printf "%s%.3f", (i?", ":""), v/255 } }'; }

# dpkg_slim LOCALE: the dpkg settings that keep the documentation, manuals and translations a thin client never shows
# off its disk (licenses kept, and the languages en, it and those of LOCALE). In place before the packages are
# installed, and kept in the system for later updates. ${1%%.*} as well as ${1%%_*}: the gettext folder of a language
# is named after the whole locale (zh_CN, pt_BR), so "zh" alone kept no Chinese message at all and the system stayed
# English with LANG=zh_CN.UTF-8; the two-letter form keeps the folders of the languages that have only that (it, nl).
dpkg_slim(){ local l
  echo "# OpenThinRDP: no documentation, manuals or translations on a thin client (licenses kept)"
  # quoted: these are dpkg patterns, the shell must not expand them against the build container
  printf 'path-exclude=%s\n' '/usr/share/doc/*' '/usr/share/man/*' '/usr/share/info/*' '/usr/share/help/*' \
    '/usr/share/locale/*' '/usr/lib/chromium/locales/*'
  echo "path-include=/usr/share/doc/*/copyright"; echo "path-include=/usr/share/locale/locale.alias"
  for l in $(printf '%s\n' en it "${1%%.*}" "${1%%_*}" | sort -u); do
    echo "path-include=/usr/share/locale/$l/*"; echo "path-include=/usr/lib/chromium/locales/$l*.pak"
  done
}

# site_colors: BG_TOP and BG_BOTTOM must be #rrggbb (a name, a typo or a quote would give a wrong splash script or an
# invalid SVG and the build would still succeed); stops the build naming the key
site_colors(){ local k v
  for k in BG_TOP BG_BOTTOM; do
    v=$(get $k)
    [[ $v =~ ^#[0-9a-fA-F]{6}$ ]] || { echo "ERROR: $k in site.conf must be #rrggbb, it is '$v'" >&2; return 1; }
  done
}

# site_copy DIR PATTERN DEST: copies what the site folder holds (CA certificates, packages), says each file, says when
# there is none; a copy that fails stops the build (set -e of the caller)
site_copy(){ local f n=0
  for f in "$1"/$2; do
    [ -f "$f" ] || continue
    cp "$f" "$3/" || return 1
    echo "site: $f -> $3"; n=$((n + 1))
  done
  [ $n -gt 0 ] || echo "site: no $2 in $1"
  return 0
}

# FreeRDP of OpenThinRDP: the packages both images take from its build folder (image/freerdp/inside-debs.sh,
# inside-krb5.sh, inside-tpm2-openssl.sh). The first group is always built, the second only when the build made it.
# The client is in freerdp-x11 since Debian's 3.34; freerdp3-x11 holds the name xfreerdp3, a link to it.
FREERDP_REQUIRED="freerdp-x11 freerdp3-x11 libfreerdp3-3 libfreerdp-client3-3 libwinpr3-3"
FREERDP_OPTIONAL="openthinrdp-krb5 tpm2-openssl"
# freerdp_copy DIR DEST: the .deb files of those packages; echoes (one per line) the optional ones that were there
freerdp_copy(){ local p
  for p in $FREERDP_REQUIRED; do
    ls "$1"/${p}_*.deb >/dev/null 2>&1 || { echo "ERROR: $p is missing from $1" >&2; return 1; }
    cp "$1"/${p}_*.deb "$2/" || return 1
  done
  for p in $FREERDP_OPTIONAL; do
    if ls "$1"/${p}_*.deb >/dev/null 2>&1; then cp "$1"/${p}_*.deb "$2/" || return 1; echo "$p"
    else echo "note: $p was not built, the image has no $p" >&2; fi
  done
}

# otr_rootfs ARCH DIR: the system of an image in DIR (ARCH amd64 or arm64), build.conf sourced: Debian's essential and
# required packages, those of base.list and packages.list and those build.conf asks, then OpenThinRDP (customize.sh)
otr_rootfs(){
  local arch=$1 dir=$2 pk deb=${MIRROR:-http://deb.debian.org/debian} c="main contrib non-free non-free-firmware"
  pk=$( . $B/rootfs/opt/openthinrdp/lib/common.sh; pkg_list "$arch" $B/image/base.list; pkg_list "$arch" $B/image/packages.list )
  [ "${INCLUDE_BROWSER:-no}" != yes ] || pk="$pk chromium fonts-liberation2 fonts-noto-color-emoji"
  # FIRMWARE=all: every firmware of a PC, so the image runs on any (the downloadable ISO); thinclient: ~600 MB less.
  # The Raspberry Pi firmware is in packages.list
  [ "$arch" != amd64 ] || [ "${FIRMWARE:-all}" = thinclient ] || pk="$pk $(grep -v '^#' $B/image/firmware.list)"
  # no documentation, manuals or translations a thin client never shows, before the first package is unpacked
  dpkg_slim "$LOCALE" > /tmp/01-openthinrdp-slim
  mmdebstrap --arch="$arch" --variant=minbase --mode=root --format=directory \
    --aptopt='APT::Install-Recommends "false"' \
    --setup-hook='mkdir -p "$1/etc/dpkg/dpkg.cfg.d" && cp /tmp/01-openthinrdp-slim "$1/etc/dpkg/dpkg.cfg.d/"' \
    --essential-hook="chroot \"\$1\" debconf-set-selections < $B/image/firmware.debconf" \
    --include="$(echo $pk ${EXTRA_FIRMWARE:-} | tr ' ' ',')" \
    --customize-hook="bash $B/image/customize.sh \"\$1\" $arch" \
    "${@:3}" \
    trixie "$dir" "deb $deb trixie $c" "deb $deb trixie-updates $c" \
    "deb ${MIRROR_SECURITY:-http://security.debian.org/debian-security} trixie-security $c" "deb $deb trixie-backports $c"
}
