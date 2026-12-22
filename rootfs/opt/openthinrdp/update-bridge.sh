#!/bin/bash
# The step through an older release, for a device too old for the release it was offered (install.sh of the package:
# before 0.4.3 an update cannot be installed directly). Fetches the release v<version> from GitHub, checks it as
# auto-update.sh checks any release from there (the project key, its post-quantum signature, the hash of LATEST.txt),
# and installs it with its own install.sh. Run by install.sh from the unpacked package, as root, on a device without a
# management folder; it uses the libraries of the package, the device's own may be too old.
#   update-bridge.sh <version>
# 0 = that version is installed; anything else = it is not, the device is as it was.
# Writes the version installed into $OTR_LIB/update-version itself: the updater that started the install of the release
# would write the release there, which is not what is installed.
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/lib/common.sh"
. "$HERE/lib/apt.sh"
. "$HERE/lib/update-fetch.sh"
. "$HERE/lib/resume.sh"
V=${1:-}
[[ $V =~ ^[0-9A-Za-z._-]+$ ]] || { echo "usage: $0 <version>"; exit 2; }
# one step only: the install.sh of the release it brings must not bridge again (it would loop); it runs with
# OTR_BRIDGE_DEPTH set, and a second bridge refuses
[ -z "${OTR_BRIDGE_DEPTH-}" ] || { echo "ERROR: update-bridge.sh called from inside a bridge"; exit 1; }
UPD=$OTR_LIB/update; W=$UPD/bridge
rm -rf "$W/pkg"; mkdir -p "$W"; chmod 700 "$UPD" "$W"
fail(){ echo "ERROR: $*"; ev "software update $V (the step before a newer release) FAILED: $*"; rm -rf "$W"; exit 1; }
REPO=$(cfg UPDATE_GITHUB); [ -n "$REPO" ] || REPO=OpenThinRdp/openthinrdp
BASE=$(printf "${OTR_UPDATE_TAG_URL:-https://github.com/$REPO/releases/download/v%s}" "$V")
# the project key of the device and the one of the package (which the device's key has just verified)
KEYS=("$OTR/keys/openthinrdp-release.asc" "$HERE/keys/openthinrdp-release.asc")
PQKEYS=("$OTR_PQ_PROJECT" "$HERE/keys/openthinrdp-release-mldsa.pem")
# a device without the post-quantum key (before 0.4.0) checks with the one of the package, whichever key signed
PQKEYS[0]=$(upd_pq_key "${PQKEYS[0]}" "${PQKEYS[1]}")
get(){ upd_http "$BASE/$1" "$W/$1"; }
get LATEST.txt || fail "no index for $V on GitHub"
# the signatures and the fields of the index: as auto-update.sh checks any release from GitHub (lib/update-fetch.sh)
upd_verify_index get LATEST.txt github "$W" KEYS PQKEYS; r=$?
[ $r != 1 ] || fail "the signature of LATEST.txt of $V is not good"
# no answer for the post-quantum signature is no "there is none": tried again at the next check
[ "$UPD_PQ_RC" != 1 ] || fail "the post-quantum signature of LATEST.txt of $V did not come"
[ $r != 3 ] || fail "LATEST.txt of $V: $PQWHY"
{ upd_index_fields "$W/LATEST.txt" && [ "$UPD_V" = "$V" ]; } || fail "LATEST.txt of $V is not valid"
F=$UPD_F; H=$UPD_H
# the package must fit three times over (download, unpacked copy, what it installs), as in auto-update.sh
disk_room $(( 51200 * 3 )) || fail "$(disk_short $(( 51200 * 3 )))"
hash_ok(){ [ -f "$W/$F" ] && [ "$(sha256sum < "$W/$F" | cut -c1-64)" = "$H" ]; }
# (kept from a try that had no time left to install it: not downloaded again)
if ! hash_ok; then
  get "$F" || fail "download of $F failed"
  hash_ok || fail "the hash of $F differs from LATEST.txt"
fi
# The updater that runs this gives the whole of it 30 minutes (auto-update.sh): an install cut by that limit would be
# half done. After a slow download the package stays, and the next try installs it with all the time.
left=$(( 1750 - SECONDS ))
[ $left -ge ${OTR_BRIDGE_MIN:-900} ] || { echo "ERROR: the download took too long, $F is kept: installed at the next try"; exit 1; }
mkdir "$W/pkg"; tar -xzf "$W/$F" -C "$W/pkg" || fail "$F cannot be unpacked"
# the package of that release installs with its own code: cut off (power), it is run again at the next start
resume_arm "$W/pkg" "$HERE/../.." || fail "cannot prepare the install (disk full?)"
( cd "$W/pkg" && OTR_BRIDGE_DEPTH=1 timeout $left bash ./install.sh ); rc=$?
# failed: the package stays, the next start runs it again (update-resume.sh)
[ $rc = 0 ] || { echo "ERROR: its install.sh failed (code $rc)"; ev "software update $V (the step before a newer release) FAILED: its install.sh failed (code $rc)"; exit 1; }
resume_disarm
echo "$V" > "$OTR_LIB/update-version"     # the version installed, as the updater of the device reads it
rm -f "$UPD/github-checked"     # the check that follows, with the code of $V, is not held back for 3 hours
ev "software update $V installed, as the step before a newer release"
rm -rf "$W"
exit 0
