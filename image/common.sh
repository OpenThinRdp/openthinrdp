# What the PC image (image/iso/inside.sh) and the Raspberry Pi image (image/rpi/inside.sh) do the same way. Sourced
# inside the containers with B (the source tree) and S (the site folder) set, and by the build scripts on the host.

# engine_find: ENGINE, docker or podman; stops the build without one
engine_find() {
  ENGINE=$(command -v docker || command -v podman) || {
    echo "Docker or Podman needed"
    return 1
  }
}

# build_start [SITE], run by the two image build scripts (HERE and ROOT set): SITE (the folder given, else image/site,
# else image/site.example) with its build.conf, ENGINE, and the out folder
build_start() {
  SITE=${1:-$HERE/site}
  [ -d "$SITE" ] || {
    # the example is for who named no folder: a mistyped one would build an image without the site
    [ -z "${1:-}" ] || {
      echo "No site folder $1"
      return 1
    }
    echo "No $SITE: building with image/site.example"
    SITE=$HERE/site.example
  }
  SITE=$(cd "$SITE" && pwd) || return 1 # the engine takes a bare name for a volume of its own
  [ -f "$SITE/build.conf" ] || {
    echo "$SITE/build.conf missing"
    return 1
  }
  engine_find || return 1
  mkdir -p "$ROOT/out"
}

# image_run SCRIPT [OPTION...], run by the two image build scripts: SCRIPT of image/ in a privileged trixie container
# with the sources in /build and the result in /out; OPTION: more of the "run" of the engine
image_run() {
  local script=$1
  shift
  # --ulimit nofile: Docker gives a container a limit of about a billion open files, and apt-get closes every one it
  # could have before it runs a program: minutes of one processor. With a normal limit: seconds.
  "$ENGINE" run --rm --privileged --ulimit nofile=1024:524288 \
    -v "$ROOT/rootfs":/build/rootfs:ro -v "$HERE":/build/image:ro -v "$SITE":/build/site:ro \
    -v "$ROOT/translations":/build/translations:ro \
    -v "$ROOT/VERSION":/build/VERSION:ro -v "$ROOT/out":/out "$@" \
    debian:trixie bash "/build/image/$script"
}

# arch_container: for ARCH (amd64 when not set) SUF, IMG and PLAT of the container that builds its packages. amd64
# keeps the names it always had; another architecture gets "-<arch>" after the folder and the archive. Its container
# image is the arm64 repository of the official Debian image, not "debian:trixie" with --platform: with Docker's
# classic image store that would make the local "debian:trixie" an arm64 image for every later build.
arch_container() {
  ARCH=${ARCH:-amd64}
  case $ARCH in
    amd64)
      SUF=""
      IMG=debian:trixie
      PLAT=()
      ;;
    arm64)
      SUF=-arm64
      IMG=arm64v8/debian:trixie
      PLAT=(--platform linux/arm64)
      ;;
    *)
      echo "ARCH must be amd64 or arm64"
      return 2
      ;;
  esac
}

# get KEY: a setting of the site, else its default
get() { sed -n "s/^$1=//p" "$S/site.conf" "$B/rootfs/opt/openthinrdp/defaults.conf" 2>/dev/null | tr -d '\r' |
  grep -v '^$' | head -1; }

# dpkg_slim LOCALE: the dpkg settings that keep the documentation, manuals and translations a thin client never shows
# off its disk (licenses kept, and the languages en, it and those of LOCALE). In place before the packages are
# installed, and kept in the system for later updates. ${1%%.*} as well as ${1%%_*}: the gettext folder of a language
# is named after the whole locale (zh_CN, pt_BR), so "zh" alone kept no Chinese message at all and the system stayed
# English with LANG=zh_CN.UTF-8; the two-letter form keeps the folders of the languages that have only that (it, nl).
dpkg_slim() {
  local l
  echo "# OpenThinRDP: no documentation, manuals or translations on a thin client (licenses kept)"
  # quoted: these are dpkg patterns, the shell must not expand them against the build container
  printf 'path-exclude=%s\n' '/usr/share/doc/*' '/usr/share/man/*' '/usr/share/info/*' '/usr/share/help/*' \
    '/usr/share/locale/*' '/usr/lib/chromium/locales/*'
  echo "path-include=/usr/share/doc/*/copyright"
  echo "path-include=/usr/share/locale/locale.alias"
  for l in $(printf '%s\n' en it "${1%%.*}" "${1%%_*}" | sort -u); do
    echo "path-include=/usr/share/locale/$l/*"
    echo "path-include=/usr/lib/chromium/locales/$l*.pak"
  done
}

# site_colors: BG_TOP and BG_BOTTOM must be #rrggbb (a name, a typo or a quote would give a wrong splash script or an
# invalid SVG and the build would still succeed); stops the build naming the key
site_colors() {
  local k v
  for k in BG_TOP BG_BOTTOM; do
    v=$(get "$k")
    [[ $v =~ ^#[0-9a-fA-F]{6}$ ]] || {
      echo "ERROR: $k in site.conf must be #rrggbb, it is '$v'" >&2
      return 1
    }
  done
}

# site_copy DIR PATTERN DEST: copies what the site folder holds (CA certificates, packages), says each file, says when
# there is none; a copy that fails stops the build (set -e of the caller)
site_copy() {
  local f n=0
  for f in "$1"/$2; do
    [ -f "$f" ] || continue
    # readable by all whatever the modes of the checkout: the device's own programs read them
    install -m644 "$f" "$3/" || return 1
    echo "site: $f -> $3"
    n=$((n + 1))
  done
  [ $n -gt 0 ] || echo "site: no $2 in $1"
  return 0
}

# site_debs ARCH FROM TO: the packages of the site for this architecture; one that cannot be read stops the build
site_debs() {
  local d a
  for d in "$2"/*.deb; do
    [ -f "$d" ] || continue
    a=$(dpkg-deb -f "$d" Architecture) || return 1
    case $a in
      "$1" | all) cp "$d" "$3/" || return 1 ;;
      *) echo "skipped (not $1): ${d##*/}" ;;
    esac
  done
}

# no_bytecode DIR: what a Python of the build machine left in a copy of the sources: the same sources, the same bytes
no_bytecode() { find "$1" -name __pycache__ -type d -prune -exec rm -rf {} +; }

# freerdp_stamp DIR (image/freerdp): what the packages are built from, the recipe, the sources and the patch. Kept with
# them (BUILT-FROM): packages built from something else are not taken for built
freerdp_stamp() {
  (cd "$1" && cat freerdp.conf inside-*.sh ./*.patch ../debian-source.sh 2>/dev/null) | sha256sum | cut -c1-64
}

# x11_stamp DIR (image/x11-tools): the same for openthinrdp-x11-tools
x11_stamp() {
  (cd "$1" && cat x11-tools.conf inside-deb.sh ../debian-source.sh) | sha256sum | cut -c1-64
}

# offline_stamp ROOT ARCH: the same for the .deb files of Debian of an update package (image/offline-debs)
offline_stamp() {
  local f="$1/out/freerdp" x="$1/out/x11-tools" suf=""
  [ "$2" = amd64 ] || suf=-$2
  (
    . "$1/image/freerdp/freerdp.conf"
    . "$1/image/x11-tools/x11-tools.conf"
    cd "$1/image" && cat packages.list offline-debs/inside.sh offline-debs/baseline/*."$2".status.gz
    cat "$f/$FREERDP_COMMIT$suf/SHA256SUMS" "$x/$X11T_VERSION$suf/SHA256SUMS" 2>/dev/null
    true
  ) | sha256sum | cut -c1-64
}

# freerdp_debs ARCH, run by the build scripts (HERE and ROOT set): out/freerdp/<commit> (-arm64) filled with
# OpenThinRDP's FreeRDP: the archive of the release, checked against its sums, else built here
freerdp_debs() {
  local arch=$1 suffix="" sums tar fd stamp
  . "$HERE/freerdp/freerdp.conf"
  [ "$arch" = amd64 ] || suffix=-$arch
  sums=$HERE/freerdp/SHA256SUMS${suffix/-/.}
  fd=$ROOT/out/freerdp/$FREERDP_COMMIT$suffix
  stamp=$(freerdp_stamp "$HERE/freerdp")
  if [ -f "$fd/SHA256SUMS" ] && [ "$(cat "$fd/BUILT-FROM" 2>/dev/null)" != "$stamp" ]; then
    echo "The packages in $fd are of another recipe: moved to ${fd##*/}.old"
    rm -rf "$fd.old"
    mv "$fd" "$fd.old"
  fi
  if [ ! -f "$fd/SHA256SUMS" ] && [ -s "$sums" ]; then
    tar=$(awk '{print $2}' "$sums")
    echo "Downloading the FreeRDP packages: $FREERDP_RELEASE_URL/$tar"
    rm -rf "$fd.part"
    mkdir -p "$fd.part"
    if curl -fsSL -o "$fd.part/$tar" "$FREERDP_RELEASE_URL/$tar" &&
      (cd "$fd.part" && sha256sum -c --quiet "$sums" && tar -xf "$tar" && rm "$tar" &&
        sha256sum -c --quiet SHA256SUMS); then
      echo "$stamp" >"$fd.part/BUILT-FROM"
      rm -rf "$fd"
      mv "$fd.part" "$fd"
    else
      echo "Download failed or the archive does not match ${sums##*/}: building the packages"
      rm -rf "$fd.part"
    fi
  fi
  [ -f "$fd/SHA256SUMS" ] || ARCH=$arch "$HERE/freerdp/build-debs.sh"
}

# FreeRDP of OpenThinRDP: the packages both images take from its build folder (image/freerdp/inside-debs.sh,
# inside-krb5.sh, inside-tpm2-openssl.sh). The first group is always built, the second only when the build made it.
# The client is in freerdp-x11 since Debian's 3.34; freerdp3-x11 holds the name xfreerdp3, a link to it.
FREERDP_REQUIRED="freerdp-x11 freerdp3-x11 libfreerdp3-3 libfreerdp-client3-3 libwinpr3-3"
FREERDP_OPTIONAL="openthinrdp-krb5 tpm2-openssl"
# freerdp_copy DIR DEST: the .deb files of those packages
freerdp_copy() {
  local p
  for p in $FREERDP_REQUIRED; do
    ls "$1"/"${p}"_*.deb >/dev/null 2>&1 || {
      echo "ERROR: $p is missing from $1" >&2
      return 1
    }
    cp "$1"/"${p}"_*.deb "$2/" || return 1
  done
  for p in $FREERDP_OPTIONAL; do
    if ls "$1"/"${p}"_*.deb >/dev/null 2>&1; then
      cp "$1"/"${p}"_*.deb "$2/" || return 1
    else
      echo "note: $p was not built, the image has no $p" >&2
    fi
  done
}

# pkg_list ARCH FILE: the packages of a package list (image/packages.list) for one architecture: what is between
# "#if ARCHITECTURES <arch>..." (or "#nif") and "#endif" only when it applies, no comments, no empty lines
pkg_list() {
  awk -v a="$1" '
    /^#if ARCHITECTURES / { s = 1; for (i = 3; i <= NF; i++) if ($i == a) s = 0; next }
    /^#nif ARCHITECTURES / { s = 0; for (i = 3; i <= NF; i++) if ($i == a) s = 1; next }
    /^#endif/ { s = 0; next }
    /^[[:space:]]*(#|$)/ { next }
    !s { print $1 }
  ' "$2"
}

# otr_rootfs ARCH DIR: the system of an image in DIR (ARCH amd64 or arm64), build.conf sourced: Debian's essential and
# required packages, those of base.list and packages.list and those build.conf asks, then OpenThinRDP (customize.sh)
otr_rootfs() {
  local arch=$1 dir=$2 pk deb=${MIRROR:-http://deb.debian.org/debian} c="main contrib non-free non-free-firmware"
  pk=$(pkg_list "$arch" "$B/image/base.list" && pkg_list "$arch" "$B/image/packages.list")
  [ "${INCLUDE_BROWSER:-no}" != yes ] || pk="$pk chromium fonts-liberation2 fonts-noto-color-emoji"
  # FIRMWARE=all: every firmware of a PC, so the image runs on any (the downloadable ISO); thinclient: ~600 MB less.
  # The Raspberry Pi firmware is in packages.list
  [ "$arch" != amd64 ] || [ "${FIRMWARE:-all}" = thinclient ] || pk="$pk $(grep -v '^#' "$B/image/firmware.list")"
  # no documentation, manuals or translations a thin client never shows, before the first package is unpacked
  dpkg_slim "$LOCALE" >/tmp/01-openthinrdp-slim
  # a Raspberry Pi takes kernel and boot firmware from Raspberry Pi's archive, nothing else (otr/rpi.py)
  local hooks=() more=() of=$B/rootfs/opt/openthinrdp/rpi
  if [ "$arch" = arm64 ]; then
    hooks=('--setup-hook=mkdir -p "$1/etc/apt/preferences.d"'
      "--setup-hook=cp $of/raspberrypi.pref \"\$1/etc/apt/preferences.d/openthinrdp-raspberrypi\"")
    more=("$(grep '^deb ' "$of/raspberrypi.list")")
  fi
  mmdebstrap --arch="$arch" --variant=minbase --mode=root --format=directory \
    --aptopt='APT::Install-Recommends "false"' \
    --setup-hook='mkdir -p "$1/etc/dpkg/dpkg.cfg.d" && cp /tmp/01-openthinrdp-slim "$1/etc/dpkg/dpkg.cfg.d/"' \
    --essential-hook="chroot \"\$1\" debconf-set-selections < $B/rootfs/opt/openthinrdp/firmware.debconf" \
    --include="$(printf '%s ' "$pk" "${EXTRA_FIRMWARE:-}" | xargs | tr ' ' ',')" \
    --customize-hook="bash $B/image/customize.sh \"\$1\" $arch" \
    "${hooks[@]}" "${@:3}" \
    trixie "$dir" "deb $deb trixie $c" "deb $deb trixie-updates $c" \
    "deb ${MIRROR_SECURITY:-http://security.debian.org/debian-security} trixie-security $c" \
    "deb $deb trixie-backports $c" "${more[@]}"
}
