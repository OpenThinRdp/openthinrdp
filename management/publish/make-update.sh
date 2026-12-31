#!/bin/bash
# Build and sign an update package for the thin clients, and publish it in the management folder.
#   make-update.sh -v <version> [-k <gpg key id>] [-q <ML-DSA key PEM>] [-f] [-d <debs folder>]
#                  [-s <site folder>] [-o <management folder>] [-F <reason>]
#     -v  version, must grow (e.g. 0.1.1): devices never install an older one
#     -k  OpenPGP key that signs, in the gpg of this machine: the project key for a release (its public half is
#         rootfs/opt/openthinrdp/keys/openthinrdp-release.asc), or your own key for your own packages (its public
#         half is update-key.asc in the site folder of your image).
#         Without -k nothing is signed here: out/update-<version>/LATEST.txt is signed by the manager with the key
#         kept in its vault (OpenThinRDP-Manager.exe -Sign <path>\LATEST.txt, or Vault > Sign an update), so the
#         signing key never sits on the build machine.
#     -q  with -k: the ML-DSA-65 private key (PEM of OpenSSL, make-mldsa-key.sh) that writes LATEST.txt.mldsa too,
#         the post-quantum signature (sign-mldsa.sh, docs/management.md#post-quantum-signatures). With the project
#         key (-k) it must be the key of rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem;
#         your own key for your own packages. Needs OpenSSL 3.5 or later (Debian 13)
#     -f  ship the FreeRDP with UDP of image/freerdp/freerdp.conf (out/freerdp/<commit>, made by image/build.sh
#         or image/freerdp/build-debs.sh): devices get it when it is newer than theirs. Every architecture built
#         goes in debs/<architecture>/: amd64 (needed), arm64 when out/freerdp/<commit>-arm64 is there
#         (ARCH=arm64 image/freerdp/build-debs.sh); each device installs only its own (install.sh). With them go the
#         .deb files of Debian a device of an earlier release may lack (image/offline-debs/build.sh, run it first):
#         an update from a management folder needs no Internet
#     -d  other .deb files to ship (e.g. your own FreeRDP build): installed only when newer, and only on the
#         devices of their architecture
#     -s  site folder to ship too (site.conf, logos, ca/, update-key.asc,
#         update-key-mldsa.pem, authorized_keys). Never in a release
#     -o  management folder (mounted, e.g. /mnt/thinclients): the package goes to <folder>/updates.
#         Without -o the result stays in out/update-<version>/.
#     -F  signing with the project key needs the release suite green for exactly this package (tests/release/run.sh
#         writes out/report-<version>.json; OTR_RT_REPORT: another file). -F "<reason>" signs without it, and the
#         reason is written into the report. The same sources give the same package, byte for byte, so the package
#         signed is the package that was tested.
# A release (UPDATE_FROM=github) = the files of out/update-<version>/ (package, LATEST.txt and its signatures) attached
# to a GitHub release that is not a pre-release, signed with the project key:
#   make-update.sh -v 0.1.1 -k <project key> -q <project ML-DSA key> -f      (or without -k, then -Sign in the manager)
#   gh release create v0.1.1 out/update-0.1.1/* --title "OpenThinRDP 0.1.1" --notes "..."
# A beta is the same release published with --prerelease: it is not the latest one, so no device takes it by itself;
# checked with check-release.sh -b.
# With -o the index also goes to <folder>/updates/versions/<version>.txt (devices set to that version: UPDATE_TO).
# The file SECURITY_SINCE next to this script names the last version that had security fixes (at most the one built);
# LATEST.txt carries it (security_since=). Set it to the version being built when that one has security fixes.
# Needs: bash, tar, gzip, sha256sum, python3 (the report of the suite), gpg (Linux, WSL, or Git Bash with Gpg4win).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
. "$ROOT/image/common.sh" # pkg_list, freerdp_stamp, x11_stamp

# The options (-v -k -q -f -d -s -o -F)
V="" KEY="" PQK="" FRDP="" DEBS="" SITE="" DEST="" FORCE=""
# the ML-DSA key the devices have
PQPUB="$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem"
# made by the steps below for the ones after them: "<architecture>:<folder>" of the .deb builds to ship, SECURITY_SINCE,
# the folders of the result and of what goes into the package, its name and its sha256
BUILDS=()
OFFLINE=() # "<architecture>:<folder>" of the .deb files of Debian to ship
SS="" OUT="" STAGE="" F="" H=""

options() {
  local o
  while getopts "v:k:q:fd:s:o:F:" o; do
    case $o in
      v) V=$OPTARG ;;
      k) KEY=$OPTARG ;;
      q) PQK=$OPTARG ;;
      f) FRDP=1 ;;
      d) DEBS=$OPTARG ;;
      s) SITE=$OPTARG ;;
      o) DEST=$OPTARG ;;
      F) FORCE=$OPTARG ;;
      *) exit 2 ;;
    esac
  done
  # after a word it does not take, getopts reads no option more: "-f stray -o <folder>" would publish nowhere
  [ $OPTIND -gt $# ] || {
    echo "too many arguments: ${!OPTIND}"
    exit 2
  }
}

# a folder named is there: a mistyped one is never "without it", nor a new folder that no device reads
folders_are_there() {
  local d
  for d in "$SITE" "$DEBS" "$DEST"; do
    [ -z "$d" ] || [ -d "$d" ] || {
      echo "no such folder: $d"
      exit 2
    }
  done
}

# the post-quantum key: only with -k (without -k the manager signs both), and readable before anything is built
post_quantum_key() {
  if [ -n "$PQK" ]; then
    [ -n "$KEY" ] || {
      echo "-q needs -k: without -k, the manager signs LATEST.txt with both keys of its vault"
      exit 2
    }
    [ -f "$PQK" ] || {
      echo "the ML-DSA key $PQK is missing (-q)"
      exit 2
    }
  fi
}

# is_project_key: -k is the project key, the one in rootfs/opt/openthinrdp/keys/openthinrdp-release.asc (its
# fingerprint is read from there, so a rotation of the key needs no change here). One that cannot be told ends the
# script: it is not "another key", which needs neither the second signature nor the yes of the release suite
is_project_key() {
  local pfp mine
  local key=$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc
  pfp=$(gpg --batch --with-colons --show-keys "$key" | awk -F: '/^fpr/ && !n++ {print $10}')
  mine=$(gpg --batch --with-colons --fingerprint "$KEY" | awk -F: '/^fpr/{print $10}')
  if [ -z "$pfp" ] || [ -z "$mine" ]; then
    echo "the key -k $KEY or the one of the project cannot be read: not signed"
    exit 2
  fi
  grep -qx "$pfp" <<<"$mine"
}

# a release of the project (signed with the project key) always carries its post-quantum signature: a manager or a
# device that saw one refuses a newer release without it
needs_both_signatures() {
  if [ -n "$KEY" ] && [ -z "$PQK" ] && is_project_key; then
    echo "signed with the project key: -q <project ML-DSA key> is needed too (LATEST.txt.mldsa)"
    exit 2
  fi
}

# builds_of FOLDER WHAT BUILDER KEPT STAMP: the .deb files of a build of ours, amd64 in FOLDER and arm64 in
# FOLDER-arm64, into BUILDS; an architecture not built is said (BUILDER makes it, its devices keep KEPT), one built from
# other sources than these (its BUILT-FROM is not STAMP) is refused
builds_of() {
  local a d
  for a in amd64 arm64; do
    d=$1
    [ $a = amd64 ] || d="$d-$a"
    if [ ! -f "$d/SHA256SUMS" ]; then
      echo "no $a $2 in $d (ARCH=$a $3): $a devices keep $4"
      continue
    fi
    (cd "$d" && sha256sum -c --quiet SHA256SUMS) || {
      echo "$2 in $d do not match their SHA256SUMS"
      exit 2
    }
    [ "$(cat "$d/BUILT-FROM" 2>/dev/null)" = "$5" ] || {
      echo "$2 in $d are not built from the sources of now: run ARCH=$a $3"
      exit 2
    }
    BUILDS+=("$a:$d")
  done
}

freerdp_builds() {
  local d
  [ -n "$FRDP" ] || return 0
  . "$ROOT/image/freerdp/freerdp.conf"
  d="$ROOT/out/freerdp/$FREERDP_COMMIT"
  # (amd64 is not left out)
  [ -f "$d/SHA256SUMS" ] || {
    echo "no FreeRDP packages in $d: run image/freerdp/build-debs.sh (or image/build.sh) first"
    exit 2
  }
  builds_of "$d" "FreeRDP packages" image/freerdp/build-debs.sh "the FreeRDP they have" \
    "$(freerdp_stamp "$ROOT/image/freerdp")"
}

# xrandr, xset and xhost (image/x11-tools): in every package where built (image/build.sh and build-rpi.sh build them,
# or image/x11-tools/build-deb.sh), so the devices drop x11-xserver-utils and the C preprocessor it brings; without a
# build, the devices of that architecture keep x11-xserver-utils, which works as well
x11_builds() {
  local v
  v=$(. "$ROOT/image/x11-tools/x11-tools.conf" && echo "$X11T_VERSION")
  builds_of "$ROOT/out/x11-tools/$v" "openthinrdp-x11-tools packages" image/x11-tools/build-deb.sh x11-xserver-utils \
    "$(x11_stamp "$ROOT/image/x11-tools")"
}

# the .deb files of Debian of each architecture whose FreeRDP is shipped, built from what the package is built from now
offline_debs() {
  local x a d
  [ -n "$FRDP" ] || return 0
  for x in "${BUILDS[@]}"; do
    [[ ${x#*:} == */out/freerdp/* ]] || continue
    a=${x%%:*}
    d=$ROOT/out/offline-debs/$a
    [ "$(cat "$d/BUILT-FROM" 2>/dev/null)" = "$(offline_stamp "$ROOT" "$a")" ] &&
      (cd "$d" && sha256sum -c --quiet SHA256SUMS) || {
      echo "the .deb files of Debian in $d are missing or of other sources: run image/offline-debs/build.sh"
      exit 2
    }
    OFFLINE+=("$a:$d")
  done
}

version_checks() {
  [[ $V =~ ^[0-9A-Za-z._-]+$ ]] || {
    echo "version missing or not valid (-v)"
    exit 2
  }
  # the last version with security fixes (SECURITY_SINCE): a release is never built without it
  [ -f "$HERE/SECURITY_SINCE" ] || {
    echo "the file SECURITY_SINCE is missing in $HERE: the last version that had security fixes"
    exit 2
  }
  SS=$(grep -v '^#' "$HERE/SECURITY_SINCE" | tr -d ' \r\n' || true)
  [[ $SS =~ ^[0-9]+(\.[0-9]+)+([~+-][0-9A-Za-z.]+)?$ ]] || {
    echo "SECURITY_SINCE: not a version: $SS"
    exit 2
  }
  [ "$(printf '%s\n%s\n' "$SS" "$V" | sort -V | tail -n 1)" = "$V" ] || {
    echo "SECURITY_SINCE: $SS is newer than the version being built ($V)"
    exit 2
  }
  # without a key here the package cannot go to a management folder: it would be published unsigned
  [ -n "$KEY" ] || [ -z "$DEST" ] || {
    echo "-o needs -k: without -k, sign out/update-$V/LATEST.txt in the manager, then copy the 3 files"
    exit 2
  }
  for f in "$ROOT"/rootfs/opt/openthinrdp/*.sh "$ROOT"/rootfs/opt/openthinrdp/lib/*.sh; do bash -n "$f"; done
}

stage() {
  local f x
  OUT="$ROOT/out/update-$V"
  STAGE=$(mktemp -d)
  trap 'rm -rf "$STAGE"' EXIT
  rm -rf "$OUT"
  mkdir -p "$OUT"
  cp -a "$ROOT/rootfs" "$STAGE/rootfs"
  no_bytecode "$STAGE/rootfs"
  # the texts: the one file of each language (translations/), as the image has them
  mkdir -p "$STAGE/rootfs/opt/openthinrdp/lang"
  cp "$ROOT"/translations/*.txt "$STAGE/rootfs/opt/openthinrdp/lang/"
  cp "$HERE/install.sh" "$STAGE/"
  echo "$V" >"$STAGE/VERSION"
  bash "$ROOT/image/commit.sh" >"$STAGE/COMMIT"
  # the changes: devices before 0.5.0 without a management folder read them out of the package for the question they ask
  # before a major update (0.5.0 and later ask nothing and install it by themselves)
  cp "$ROOT/CHANGELOG.md" "$STAGE/"
  # the packages of the image. Never its firmware: which one a device has is up to its hardware (otr/firmware); taken
  # from the list, every update put back the firmware of hardware the device does not have (#271)
  for x in amd64 arm64; do
    pkg_list "$x" "$ROOT/image/packages.list" | grep -v '^firmware-' >"$STAGE/packages.$x"
  done
  # the project's boot picture and its version on a dark card: install.sh puts the card next to it
  mkdir -p "$STAGE/project-branding"
  cp "$ROOT"/image/branding/splash.png "$ROOT"/image/branding/splash-card.png "$STAGE/project-branding/"
  if [ -n "$DEBS" ]; then
    mkdir -p "$STAGE/debs"
    cp "$DEBS"/*.deb "$STAGE/debs/"
  fi
  for x in "${BUILDS[@]}"; do
    mkdir -p "$STAGE/debs/${x%%:*}"
    cp "${x#*:}"/*.deb "$STAGE/debs/${x%%:*}/"
  done
  for x in "${OFFLINE[@]}"; do
    mkdir -p "$STAGE/offline-debs/${x%%:*}"
    # (none of them: an architecture whose devices lack nothing of Debian)
    find "${x#*:}" -maxdepth 1 \( -name '*.deb' -o -name Packages \) -exec cp {} "$STAGE/offline-debs/${x%%:*}/" \;
  done
  if [ -n "$SITE" ]; then
    mkdir -p "$STAGE/site"
    for f in site.conf logo.png splash.png update-key.asc update-key-mldsa.pem authorized_keys; do
      if [ -f "$SITE/$f" ]; then
        cp "$SITE/$f" "$STAGE/site/"
      fi
    done
    if ls "$SITE"/ca/*.crt >/dev/null 2>&1; then
      mkdir -p "$STAGE/site/ca"
      cp "$SITE"/ca/*.crt "$STAGE/site/ca/"
    fi
    [ -n "$(ls -A "$STAGE/site")" ] || {
      echo "nothing of a site in $SITE (-s)"
      exit 2
    }
  fi
}

pack() {
  local f mt day
  # Unix line endings for the files of the site, written by hand on any system (those of the repository have them by
  # .gitattributes)
  for f in "$STAGE"/site/*.conf "$STAGE/site/authorized_keys"; do
    [ ! -f "$f" ] || sed -i 's/\r$//' "$f"
  done
  # modes of the system, whatever the umask or checkout: install.sh copies them onto /, /etc, /opt... (a
  # group-writable /etc makes sshd refuse every key)
  chmod -R u=rwX,go=rX "$STAGE"
  chmod 755 "$STAGE/install.sh" "$STAGE"/rootfs/opt/openthinrdp/{*.sh,run}
  F="openthinrdp-update-$V.tar.gz"
  # the same sources, the same bytes (the signing below checks the hash the release suite tested): names in order, the
  # date of the newest release of the CHANGELOG on every file, no date in the gzip header
  day=$(sed -n '/^## .*([0-9-]\+)/{s/^## .*(\([0-9-]*\)).*/\1/p;q}' "$ROOT/CHANGELOG.md")
  [ -n "$day" ] || { # "date" takes an empty one for today: other bytes every day
    echo "CHANGELOG.md has no dated entry: ## <version> (yyyy-mm-dd)"
    exit 2
  }
  mt=${SOURCE_DATE_EPOCH:-$(date -u -d "$day" +%s)}
  # the day of this version, a lower bound of the date for a device without a synchronized clock (otr/licensing.py)
  echo "$day" >"$STAGE/rootfs/opt/openthinrdp/BUILT"
  chmod 644 "$STAGE/rootfs/opt/openthinrdp/BUILT"
  tar -cf - --sort=name --mtime="@$mt" --owner=0 --group=0 --numeric-owner -C "$STAGE" . | gzip -n >"$OUT/$F"
  H=$(sha256sum "$OUT/$F" | cut -c1-64)
}

# nothing of a release is signed without the yes of the release suite for this very package
suite_said_yes() {
  if [ -n "$KEY" ] && is_project_key; then
    python3 "$ROOT/tests/release/lib/report.py" gate "${OTR_RT_REPORT:-$ROOT/out/report-$V.json}" "$V" "$H" \
      "$ROOT/tests/release/scenarios" "$FORCE"
  fi
}

index() {
  local major
  printf 'version=%s\nfile=%s\nsha256=%s\n' "$V" "$F" "$H" >"$OUT/LATEST.txt"
  # The newest major update (a change to how a session connects or runs), from the file MAJOR of the repository: a
  # managed device crosses it only once the manager released it (UPDATE_MAJOR), one without a management folder installs
  # it by itself. Under the signature, so it cannot be taken away.
  major=$(sed '/^#/d' "$ROOT/MAJOR" | tr -d ' \r\n') # not read is not "no major": the script stops
  if [ -n "$major" ]; then
    [[ $major =~ ^[0-9A-Za-z._-]+$ ]] || {
      echo "MAJOR: not a version: $major"
      exit 2
    }
    echo "major=$major" >>"$OUT/LATEST.txt"
  fi
  echo "security_since=$SS" >>"$OUT/LATEST.txt"
}

sign() {
  local how pub=()
  if [ -z "$KEY" ]; then
    how="OpenThinRDP-Manager.exe -Sign <this folder>\\LATEST.txt (key in the vault)"
    echo "package ready in $OUT, NOT signed yet: $how"
    exit 0
  fi
  gpg --batch --yes --local-user "$KEY" --armor --detach-sign -o "$OUT/LATEST.txt.sig" "$OUT/LATEST.txt"
  gpg --batch --verify "$OUT/LATEST.txt.sig" "$OUT/LATEST.txt"
  [ -n "$PQK" ] || return 0
  # the post-quantum signature: with the project key it must be the ML-DSA key the devices have
  if is_project_key; then pub=("$PQPUB"); fi
  "$HERE/sign-mldsa.sh" "$PQK" "$OUT/LATEST.txt" "${pub[@]}"
}

# copied under another name and renamed into place: a device reading the folder never sees half a file
putf() { cp "$1" "$2.new" && mv -f "$2.new" "$2"; }

# the post-quantum signature of the new index at DEST, or none left of before next to it: the devices refuse the pair
pqput() { if [ -f "$OUT/LATEST.txt.mldsa" ]; then putf "$OUT/LATEST.txt.mldsa" "$1"; else rm -f "$1"; fi; }

publish() {
  echo "package ready in $OUT"
  [ -z "$DEST" ] && exit 0
  mkdir -p "$DEST/updates"
  # package first, then signature and index: a device never sees an index that points to a missing file
  putf "$OUT/$F" "$DEST/updates/$F"
  [ "$(sha256sum "$DEST/updates/$F" | cut -c1-64)" = "$H" ] || {
    echo "the copy in $DEST/updates is not intact"
    exit 1
  }
  # the index of this version too, for the devices set to it (UPDATE_TO=<version>: pilot groups, going back)
  mkdir -p "$DEST/updates/versions"
  # The index first, its signatures last.
  putf "$OUT/LATEST.txt" "$DEST/updates/versions/$V.txt"
  pqput "$DEST/updates/versions/$V.txt.mldsa"
  putf "$OUT/LATEST.txt.sig" "$DEST/updates/versions/$V.txt.sig"
  putf "$OUT/LATEST.txt" "$DEST/updates/LATEST.txt"
  pqput "$DEST/updates/LATEST.txt.mldsa"
  putf "$OUT/LATEST.txt.sig" "$DEST/updates/LATEST.txt.sig"
}

# the last 3 packages stay, each with the index of its version, and every package a device is set to: UPDATE_TO in
# any .conf of config\ (the groups' too),
# read as the devices read them (otr/settings/folder.py: BOM, CRLF, spaces around the line and the "=")
keep_three() {
  local blank='[[:space:]]*' set_to kept="" v
  set_to="^${blank}UPDATE_TO$blank=$blank([0-9A-Za-z._-]+)$blank\$"
  [ ! -e "$DEST/config" ] || kept=$(find "$DEST/config" -type f -iname '*.conf' 2>/dev/null | while IFS= read -r c; do
    sed '1s/^\xEF\xBB\xBF//' "$c" || exit 1
    echo
  done |
    tr -d '\r' |
    sed -nE "s/$set_to/openthinrdp-update-\\1.tar.gz/p" | sort -u) || {
    echo "the settings in $DEST/config could not all be read: no old package removed"
    return 0
  }
  ls -t "$DEST"/updates/openthinrdp-update-*.tar.gz | tail -n +4 | while read -r p; do
    v=${p##*/openthinrdp-update-}
    v=${v%.tar.gz}
    # the index first: never one that names a package that is gone
    grep -qxF "${p##*/}" <<<"$kept" || rm -f "$DEST/updates/versions/$v.txt"{,.sig,.mldsa} "$p"
  done
}

options "$@"
post_quantum_key
needs_both_signatures
freerdp_builds
x11_builds
offline_debs
version_checks
folders_are_there
stage
pack
suite_said_yes
index
sign
publish
keep_three
echo "PUBLISHED $V in $DEST/updates"
