#!/bin/bash
# Build and sign an update package for the thin clients, and publish it in the management folder.
#   make-update.sh -v <version> [-m <manager folder>] [-k <gpg key id>] [-q <ML-DSA key PEM>]
#                  [-a <code signing folder>] [-f] [-d <debs folder>] [-s <site folder>] [-o <management folder>]
#                  [-F <reason>]
#     -m  optional: the manager as released (build-release.ps1 of its own repository), in a zip of this version with
#         MANIFEST.txt signed with -k, for the managers up to 0.2.27, which update themselves from the release of the
#         devices. Since 1.0.0 the manager has releases of its own (publish-manager.sh of its repository)
#     -a  the launchers of the manager (.exe, .launcher) signed with Authenticode: the folder holds cert.pem and key.pem
#         of the code signing certificate (the project one: docs/code-signing.md of the manager). Windows and the
#         EDRs then see who made them, and an administrator allows them once by signer. Needs osslsigncode
#     -v  version, must grow (e.g. 0.1.1): devices never install an older one
#     -k  OpenPGP key that signs, in the gpg of this machine: the project key for a release (its public half is
#         rootfs/opt/openthinrdp/keys/openthinrdp-release.asc), or your own key for your own packages (its public
#         half is update-key.asc in the site folder of your image).
#         Without -k nothing is signed here: out/update-<version>/LATEST.txt is signed by the manager with the key
#         kept in its vault (OpenThinRDP-Manager.exe -Sign <path>\LATEST.txt, or Vault > Sign an update), so the
#         signing key never sits on the build machine.
#     -q  with -k: the ML-DSA-65 private key (PEM of OpenSSL, make-mldsa-key.sh) that writes LATEST.txt.mldsa too,
#         the post-quantum signature (sign-mldsa.sh, docs/management.md#post-quantum-signatures). With the project
#         key (-k) it must be the key of rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem when that file
#         is there; your own key for your own packages. Needs OpenSSL 3.5 or later (Debian 13)
#     -f  ship the FreeRDP with UDP of image/freerdp/freerdp.conf (out/freerdp/<commit>, made by image/build.sh
#         or image/freerdp/build-debs.sh): devices get it when it is newer than theirs. Every architecture built
#         goes in debs/<architecture>/: amd64 (needed), arm64 when out/freerdp/<commit>-arm64 is there
#         (ARCH=arm64 image/freerdp/build-debs.sh); each device installs only its own (install.sh)
#     -d  other .deb files to ship (e.g. your own FreeRDP build): installed only when newer, and only on the
#         devices of their architecture
#     -s  site folder to ship too (site.conf, logos, ca/, update-key.asc, authorized_keys). Never in a release
#     -o  management folder (mounted, e.g. /mnt/thinclients): the package goes to <folder>/updates.
#         Without -o the result stays in out/update-<version>/.
#     -F  signing with the project key needs the release suite green for exactly this package (tests/release/run.sh
#         writes out/report-<version>.json; OTR_RT_REPORT: another file). -F "<reason>" signs without it, and the
#         reason is written into the report. The same sources give the same package, byte for byte, so the package
#         signed is the package that was tested.
# A release (UPDATE_FROM=github) = the files of out/update-<version>/ (package, manager zip, LATEST.txt and its
# signatures) attached to a GitHub release that is not
# a pre-release, signed with the project key:
#   make-update.sh -v 0.1.1 -k <project key> -q <project ML-DSA key> -f      (or without -k, then -Sign in the manager)
#   gh release create v0.1.1 out/update-0.1.1/* --title "OpenThinRDP 0.1.1" --notes "..."
# With -o the index also goes to <folder>/updates/versions/<version>.txt (devices set to that version: UPDATE_TO).
# The file SECURITY_SINCE next to this script names the last version that had security fixes (at most the one built);
# LATEST.txt carries it (security_since=). Set it to the version being built when that one has security fixes.
# Needs: bash, tar, gzip, sha256sum, python3 (the zip), gpg (Linux, WSL, or Git Bash with Gpg4win).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
V=""
KEY=""
DEBS=""
SITE=""
DEST=""
FRDP=""
FRDPA=()
X11T=()
MDIR=""
ACERT=""
PQK=""
FORCE=""
while getopts "v:m:k:q:a:fd:s:o:F:" o; do
  case $o in
    v) V=$OPTARG ;;
    m) MDIR=$OPTARG ;;
    k) KEY=$OPTARG ;;
    q) PQK=$OPTARG ;;
    a) ACERT=$OPTARG ;;
    f) FRDP=1 ;;
    d) DEBS=$OPTARG ;;
    s) SITE=$OPTARG ;;
    o) DEST=$OPTARG ;;
    F) FORCE=$OPTARG ;;
    *) exit 2 ;;
  esac
done
# the post-quantum key: only with -k (without -k the manager signs both), and readable before anything is built
PQPUB="$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem"
if [ -n "$PQK" ]; then
  [ -n "$KEY" ] || {
    echo "-q needs -k: without -k, the manager signs LATEST.txt with both keys of its vault"; exit 2
  }
  [ -f "$PQK" ] || {
    echo "the ML-DSA key $PQK is missing (-q)"; exit 2
  }
fi
# is_project_key: -k is the project key, the one in rootfs/opt/openthinrdp/keys/openthinrdp-release.asc (its
# fingerprint is read from there, so a rotation of the key needs no change here)
is_project_key() {
  local pfp
  local key=$ROOT/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc
  pfp=$(gpg --batch --with-colons --show-keys "$key" 2>/dev/null | awk -F: '/^fpr/{print $10; exit}')
  [ -n "$pfp" ] && gpg --batch --with-colons --fingerprint "$KEY" 2>/dev/null | awk -F: '/^fpr/{print $10}' |
    grep -qx "$pfp"
}
# a release of the project (signed with the project key) always carries its post-quantum signature: a manager or a
# device that saw one refuses a newer release without it
if [ -n "$KEY" ] && [ -z "$PQK" ] && [ -f "$PQPUB" ] && is_project_key; then
  echo "signed with the project key: -q <project ML-DSA key> is needed too (LATEST.txt.mldsa)"; exit 2
fi
if [ -n "$FRDP" ]; then
  . "$ROOT/image/freerdp/freerdp.conf"
  # "<architecture>:<folder>" of every FreeRDP build to ship (FRDPA)
  for a in amd64 arm64; do
    d="$ROOT/out/freerdp/$FREERDP_COMMIT"
    [ $a = amd64 ] || d="$d-$a"
    if [ ! -f "$d/SHA256SUMS" ]; then
      [ $a = amd64 ] && {
        echo "no FreeRDP packages in $d: run image/freerdp/build-debs.sh (or image/build.sh) first"; exit 2
      }
      echo "no $a FreeRDP packages in $d (ARCH=$a image/freerdp/build-debs.sh): $a devices keep the FreeRDP they have"
      continue
    fi
    (cd "$d" && sha256sum -c --quiet SHA256SUMS) || {
      echo "FreeRDP packages in $d do not match their SHA256SUMS"; exit 2
    }
    FRDPA+=("$a:$d")
  done
fi
# xrandr, xset and xhost (image/x11-tools): in every package where built (image/build.sh and build-rpi.sh build them,
# or image/x11-tools/build-deb.sh), so the devices drop x11-xserver-utils and the C preprocessor it brings; without a
# build, the devices of that architecture keep x11-xserver-utils, which works as well
for a in amd64 arm64; do
  d="$ROOT/out/x11-tools/$(sed -n 's/^VER=//p' "$ROOT/image/x11-tools/inside-deb.sh")"
  [ $a = amd64 ] || d="$d-$a"
  [ -f "$d/SHA256SUMS" ] || {
    echo "no $a openthinrdp-x11-tools in $d (ARCH=$a image/x11-tools/build-deb.sh): $a devices keep x11-xserver-utils"
    continue
  }
  (cd "$d" && sha256sum -c --quiet SHA256SUMS) || {
    echo "openthinrdp-x11-tools in $d does not match its SHA256SUMS"; exit 2
  }
  X11T+=("$a:$d")
done
[[ $V =~ ^[0-9A-Za-z._-]+$ ]] || {
  echo "version missing or not valid (-v)"; exit 2
}
# the last version with security fixes (SECURITY_SINCE): a release is never built without it
[ -f "$HERE/SECURITY_SINCE" ] || {
  echo "the file SECURITY_SINCE is missing in $HERE: the last version that had security fixes"; exit 2
}
SS=$(grep -v '^#' "$HERE/SECURITY_SINCE" | tr -d ' \r\n' || true)
[[ $SS =~ ^[0-9]+(\.[0-9]+)+([~+-][0-9A-Za-z.]+)?$ ]] || {
  echo "SECURITY_SINCE: not a version: $SS"; exit 2
}
[ "$(printf '%s\n%s\n' "$SS" "$V" | sort -V | tail -n 1)" = "$V" ] || {
  echo "SECURITY_SINCE: $SS is newer than the version being built ($V)"; exit 2
}
if [ -n "$MDIR" ]; then
  [ -f "$MDIR/OpenThinRDP-Manager.core" ] || {
    echo "the manager as released is missing in $MDIR (-m <folder of build-release.ps1>)"; exit 2
  }
  [ "$(tr -d '\r\n' <"$MDIR/VERSION")" = "$V" ] || {
    echo "the manager in $MDIR is not version $V"; exit 2
  }
fi
# -a: the launchers signed with Authenticode before MANIFEST.txt, which holds the hash of .launcher; a file already
# signed stays as it is
if [ -n "$ACERT" ] && [ -n "$MDIR" ]; then
  command -v osslsigncode >/dev/null || {
    echo "osslsigncode is missing (apt install osslsigncode)"; exit 2
  }
  [ -f "$ACERT/cert.pem" ] && [ -f "$ACERT/key.pem" ] || {
    echo "no cert.pem and key.pem in $ACERT (-a)"; exit 2
  }
  for x in "$MDIR"/*.exe "$MDIR"/*.launcher; do
    [ -f "$x" ] || continue
    osslsigncode extract-signature -in "$x" -out "$x.sig-check" >/dev/null 2>&1 && {
      rm -f "$x.sig-check"; continue
    }
    rm -f "$x.sig-check"
    osslsigncode sign -certs "$ACERT/cert.pem" -key "$ACERT/key.pem" -n "OpenThinRDP Manager" \
      -i https://github.com/OpenThinRdp/openthinrdp-manager \
      -h sha256 -ts http://timestamp.digicert.com -in "$x" -out "$x.signed" >/dev/null && mv "$x.signed" "$x" || {
        rm -f "$x.signed"
        echo "Authenticode signature failed: $x"; exit 2
      }
    echo "signed (Authenticode): $(basename "$x")"
  done
fi
# without a key here the package cannot go to a management folder: it would be published unsigned
[ -n "$KEY" ] || [ -z "$DEST" ] || {
  echo "-o needs -k: without -k, sign out/update-$V/LATEST.txt in the manager, then copy the 3 files"; exit 2
}
for f in "$ROOT"/rootfs/opt/openthinrdp/*.sh "$ROOT"/rootfs/opt/openthinrdp/lib/*.sh; do bash -n "$f"; done

OUT="$ROOT/out/update-$V"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
rm -rf "$OUT"
mkdir -p "$OUT"
cp -a "$ROOT/rootfs" "$STAGE/rootfs"
# the texts: the one file of each language (translations/), as the image has them
mkdir -p "$STAGE/rootfs/opt/openthinrdp/lang"
cp "$ROOT"/translations/*.txt "$STAGE/rootfs/opt/openthinrdp/lang/"
cp "$HERE/install.sh" "$STAGE/"
echo "$V" >"$STAGE/VERSION"
bash "$ROOT/image/commit.sh" >"$STAGE/COMMIT"
# the changes: devices before 0.5.0 without a management folder read them out of the package for the question they ask
# before a major update (0.5.0 and later ask nothing and install it by themselves)
cp "$ROOT/CHANGELOG.md" "$STAGE/"
cp "$ROOT/image/packages.list" "$STAGE/packages.list"
# the project's pictures: install.sh puts them only where a device still shows an older project picture
mkdir -p "$STAGE/project-branding"
cp "$ROOT"/image/branding/logo.png "$ROOT"/image/branding/splash.png "$ROOT"/image/branding/splash-card.png \
  "$STAGE/project-branding/"
if [ -n "$DEBS" ]; then
  mkdir -p "$STAGE/debs"
  cp "$DEBS"/*.deb "$STAGE/debs/"
fi
for x in "${FRDPA[@]}" "${X11T[@]}"; do
  mkdir -p "$STAGE/debs/${x%%:*}"
  cp "${x#*:}"/*.deb "$STAGE/debs/${x%%:*}/"
done
if [ -n "$SITE" ]; then
  mkdir -p "$STAGE/site"
  for f in site.conf logo.png splash.png update-key.asc update-key-mldsa.pem authorized_keys; do [ -f "$SITE/$f" ] &&
    cp "$SITE/$f" "$STAGE/site/"; done
  if ls "$SITE"/ca/*.crt >/dev/null 2>&1; then
    mkdir -p "$STAGE/site/ca"
    cp "$SITE"/ca/*.crt "$STAGE/site/ca/"
  fi
fi
# Unix line endings and modes, whatever the checkout did
find "$STAGE" -type f \( -name '*.sh' -o -name '*.conf' -o -name '*.rules' -o -name '*.service' -o -name '*.timer' \
  -o -name '*.path' -o -name '*.list' -o -name '*.xml' -o -name 'openthinrdp' \) -exec sed -i 's/\r$//' {} +
# modes of the system, whatever the umask or checkout: install.sh copies them onto /, /etc, /opt... (a
# group-writable /etc makes sshd refuse every key)
chmod -R u=rwX,go=rX "$STAGE"
chmod 755 "$STAGE/install.sh" "$STAGE"/rootfs/opt/openthinrdp/{*.sh,run}
F="openthinrdp-update-$V.tar.gz"
# the same sources, the same bytes (the signing below checks the hash the release suite tested): names in order, the
# date of the newest release of the CHANGELOG on every file, no date in the gzip header
MT=${SOURCE_DATE_EPOCH:-$(date -u -d "$(sed -n 's/^## .*(\([0-9-]*\)).*/\1/p' "$ROOT/CHANGELOG.md" | head -1)" +%s)}
tar -cf - --sort=name --mtime="@$MT" --owner=0 --group=0 --numeric-owner -C "$STAGE" . | gzip -n >"$OUT/$F"
H=$(sha256sum "$OUT/$F" | cut -c1-64)
# nothing of a release is signed without the yes of the release suite for this very package
if [ -n "$KEY" ] && is_project_key; then
  python3 "$ROOT/tests/release/lib/report.py" gate "${OTR_RT_REPORT:-$ROOT/out/report-$V.json}" "$V" "$H" \
    "$ROOT/tests/release/scenarios" "$FORCE"
fi
if [ -n "$MDIR" ]; then
  # The manager of the same version, for its own update (Update the manager): the files of management/windows and a
  # VERSION, and nothing an administrator made there. The launcher .exe is in the zip (a first install) but not in the
  # MANIFEST.txt: each PC builds its own copy (build-launcher.ps1).
  # Its name and hash go into LATEST.txt, so the one signature covers it too.
  MZ="openthinrdp-manager-$V.zip"
  # MANIFEST.txt in the zip: the SHA-256 of each of its files, and with -k its signature (MANIFEST.txt.sig, the project
  # key). The launcher checks them before the manager starts and refuses a changed file (Launcher.cs, Guard).
  MF="$OUT/manager-MANIFEST.txt"
  rm -f "$MF" "$MF.sig"
  python3 - "$MDIR" "$V" "$MF" <<'PY'
import hashlib, os, sys
src, ver, mf = sys.argv[1:4]
skip_ext = ('.exe', '.args', '.old'); skip = {'vault.otr', 'previous', 'VERSION', 'MANIFEST.txt', 'MANIFEST.txt.sig'}
lines = [hashlib.sha256((ver + '\n').encode()).hexdigest() + '  VERSION']
# the launcher .exe is not listed (each PC builds its own copy), nor are .args and .old
for d, dirs, names in os.walk(src):
    dirs[:] = sorted(x for x in dirs if x not in skip)
    for f in sorted(names):
        if f in skip or f.endswith(skip_ext): continue
        p = os.path.join(d, f)
        digest = hashlib.sha256(open(p, 'rb').read()).hexdigest()
        lines.append(digest + '  ' + os.path.relpath(p, src).replace(os.sep, '/'))
open(mf, 'w', newline='\n').write('\n'.join(sorted(lines, key=lambda l: l[66:])) + '\n')
PY
  [ -z "$KEY" ] || gpg --batch --yes --local-user "$KEY" --armor --detach-sign -o "$MF.sig" "$MF"
  python3 - "$MDIR" "$OUT/$MZ" "$V" "$MF" <<'PY'
import os, sys, zipfile
src, dst, ver, mf = sys.argv[1:5]
# the launcher too: not in MANIFEST.txt (each PC has its own copy), in the zip for a first install
skip_ext = ('.args', '.old'); skip = {'vault.otr', 'previous', 'VERSION', 'MANIFEST.txt', 'MANIFEST.txt.sig'}
with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
    for d, dirs, names in os.walk(src):
        dirs[:] = sorted(x for x in dirs if x not in skip)
        for f in sorted(names):
            if f in skip or f.endswith(skip_ext): continue
            p = os.path.join(d, f); z.write(p, os.path.relpath(p, src).replace(os.sep, '/'))
    z.writestr('VERSION', ver + '\n')
    z.write(mf, 'MANIFEST.txt')
    if os.path.exists(mf + '.sig'): z.write(mf + '.sig', 'MANIFEST.txt.sig')
PY
  rm -f "$MF" "$MF.sig"
  MH=$(sha256sum "$OUT/$MZ" | cut -c1-64)
fi
printf 'version=%s\nfile=%s\nsha256=%s\n' "$V" "$F" "$H" >"$OUT/LATEST.txt"
[ -z "$MDIR" ] || printf 'manager=%s\nmanager_sha256=%s\n' "$MZ" "$MH" >>"$OUT/LATEST.txt"
# The newest major update (a change to how a session connects or runs), from the file MAJOR of the repository: a
# managed device crosses it only once the manager released it (UPDATE_MAJOR), one without a management folder installs
# it by itself. Under the signature, so it cannot be taken away.
MJ=$(grep -v '^#' "$ROOT/MAJOR" 2>/dev/null | tr -d ' \r\n' || true)
if [ -n "$MJ" ]; then
  [[ $MJ =~ ^[0-9A-Za-z._-]+$ ]] || {
    echo "MAJOR: not a version: $MJ"; exit 2
  }
  echo "major=$MJ" >>"$OUT/LATEST.txt"
fi
echo "security_since=$SS" >>"$OUT/LATEST.txt"
if [ -z "$KEY" ]; then
  how="OpenThinRDP-Manager.exe -Sign <this folder>\\LATEST.txt (key in the vault)"
  echo "package ready in $OUT, NOT signed yet: $how"
  exit 0
fi
gpg --batch --yes --local-user "$KEY" --armor --detach-sign -o "$OUT/LATEST.txt.sig" "$OUT/LATEST.txt"
gpg --batch --verify "$OUT/LATEST.txt.sig" "$OUT/LATEST.txt"
# the post-quantum signature (-q): signed by the project key, it must be the ML-DSA key the devices have
ISPROJ=""
is_project_key && ISPROJ=1
if [ -n "$PQK" ]; then
  PQP=()
  [ -n "$ISPROJ" ] && [ -f "$PQPUB" ] && PQP=("$PQPUB")
  "$HERE/sign-mldsa.sh" "$PQK" "$OUT/LATEST.txt" "${PQP[@]}"
else
  rm -f "$OUT/LATEST.txt.mldsa"
  # (the same case as the check at the top, kept as an error here too: no release of the project without -q)
  if [ -n "$ISPROJ" ] && [ -f "$PQPUB" ]; then
    why="devices with the project ML-DSA key that had one refuse this release"
    echo "ERROR: LATEST.txt has no post-quantum signature (-q): $why"
    exit 2
  fi
fi
echo "package ready in $OUT"
[ -z "$DEST" ] && exit 0
mkdir -p "$DEST/updates"
# package first, then signature and index: a device never sees an index that points to a missing file
cp "$OUT/$F" "$DEST/updates/"
[ "$(sha256sum "$DEST/updates/$F" | cut -c1-64)" = "$H" ] || {
  echo "the copy in $DEST/updates is not intact"; exit 1
}
# the index of this version too, for the devices set to it (UPDATE_TO=<version>: pilot groups, going back)
mkdir -p "$DEST/updates/versions"
# (a post-quantum signature of before never stays next to a new index: the devices would refuse the pair)
# Each file is copied under another name and renamed into place (a device reading the folder never sees a half-written
# one): the index first, its signatures last.
putf() { cp "$1" "$2.new" && mv -f "$2.new" "$2"; }
pqput() { if [ -f "$OUT/LATEST.txt.mldsa" ]; then putf "$OUT/LATEST.txt.mldsa" "$1"; else rm -f "$1"; fi; }
putf "$OUT/LATEST.txt" "$DEST/updates/versions/$V.txt"
pqput "$DEST/updates/versions/$V.txt.mldsa"
putf "$OUT/LATEST.txt.sig" "$DEST/updates/versions/$V.txt.sig"
putf "$OUT/LATEST.txt" "$DEST/updates/LATEST.txt"
pqput "$DEST/updates/LATEST.txt.mldsa"
putf "$OUT/LATEST.txt.sig" "$DEST/updates/LATEST.txt.sig"
# keep the last 3 packages, and every package a device is set to: UPDATE_TO in any .conf of config\ (the groups' too),
# read as the devices read them (central-apply.sh: BOM, CRLF, spaces around the line and the "=")
BL='[[:space:]]*'
KEEP=$(find "$DEST/config" -type f -iname '*.conf' 2>/dev/null | while IFS= read -r c; do
  sed '1s/^\xEF\xBB\xBF//' "$c"
  echo
done |
  tr -d '\r' |
  sed -nE "s/^${BL}UPDATE_TO${BL}=${BL}([0-9A-Za-z._-]+)${BL}\$/openthinrdp-update-\\1.tar.gz/p" | sort -u || true)
ls -t "$DEST"/updates/openthinrdp-update-*.tar.gz | tail -n +4 | while read -r p; do
  grep -qxF "${p##*/}" <<<"$KEEP" || rm -f "$p"
done
echo "PUBLISHED $V in $DEST/updates"
