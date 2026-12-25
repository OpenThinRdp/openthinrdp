#!/bin/bash
# The release suite: every check of a release that a machine can make. Runs on a Linux test machine with KVM.
#   tests/release/run.sh -p <update package folder> -i <iso> [-f "<old version> ..."] [-o <scenario>] [-j <n>]
#     [-w <folder>]
#     -p  out/update-<version> of management/publish/make-update.sh (made without -k: the signing comes after)
#     -i  the ISO of the release to install from; the ISOs of the old versions are looked for next to it
#     -f  versions the updates start from (default: LAST_RELEASE below, 0.4.3, 0.3.15)
#     -o  only the scenarios whose name matches this pattern (the report then does not allow signing)
#     -j  at most <n> VMs of 2 GB at once (default 3)
#     -w  work folder: cache of installed disks, logs (default $OTR_RT_WORK or ~/otr-release-tests)
# Result: out/report-<version>.json (or $OTR_RT_REPORT) and a table. Exit 0 only when everything ran and passed.
set -euo pipefail
REL=$(dirname "$(readlink -f "$0")")
ROOT=$(cd "$REL/../.." && pwd)
usage() {
  cat <<'USAGE'
The release suite: every check of a release that a machine can make. Runs on a Linux test machine with KVM.
  tests/release/run.sh -p <update package folder> -i <iso> [-f "<old version> ..."] [-o <scenario>] [-j <n>]
    [-w <folder>] [-r <run folder>]
    -p  out/update-<version> of management/publish/make-update.sh (made without -k: the signing comes after)
    -i  the ISO of the release to install from; the ISOs of the old versions are looked for next to it
    -f  versions the updates start from (default: LAST_RELEASE below, 0.4.3, 0.3.15)
    -o  only the scenarios whose name matches this pattern (the report then does not allow signing)
    -j  at most <n> VMs of 2 GB at once (default 3)
    -r  a finished run again (its "logs in"): only the scenarios of -o, on the same ISO and package; the others keep
        their result, and the report allows signing as that of a whole run
    -w  work folder: cache of installed disks, logs (default $OTR_RT_WORK or ~/otr-release-tests)
USAGE
  exit 2
}
PKG=""
ISO=""
export LAST_RELEASE=0.4.7 # the scenarios of the updates from the last release read it
# a release is judged from these versions at least: without one of them the report does not allow signing
FROM="$LAST_RELEASE 0.4.3 0.3.15"
OLD=$FROM
ONLY=""
J=3
WORK=${OTR_RT_WORK:-$HOME/otr-release-tests}
AGAIN=""
while getopts "p:i:f:o:j:w:r:" o; do
  case $o in
    p) PKG=$OPTARG ;;
    i) ISO=$OPTARG ;;
    f) OLD=$OPTARG ;;
    o) ONLY=$OPTARG ;;
    j) J=$OPTARG ;;
    w) WORK=$OPTARG ;;
    r) AGAIN=$OPTARG ;;
    *) usage ;;
  esac
done
[ -f "$PKG/LATEST.txt" ] && [ -f "$ISO" ] || usage
PKG=$(readlink -f "$PKG")
ISO=$(readlink -f "$ISO")
# every tool before anything is started: a suite that cannot check does not run
PATH=$PATH:/usr/sbin:/sbin
for t in qemu-system-x86_64 qemu-img qemu-nbd python3 convert tesseract ssh ssh-keygen docker flock sha256sum gpg \
  openssl nc curl xorriso mksquashfs; do
  command -v $t >/dev/null || {
    echo "$t is missing on this machine"; exit 2
  }
done
{ [ -w /dev/kvm ] && sudo -n true; } || {
  echo "KVM and sudo without password are needed"; exit 2
}
V=$(sed -n 's/^version=//p' "$PKG/LATEST.txt" | tr -d '\r')
F=$(sed -n 's/^file=//p' "$PKG/LATEST.txt" | tr -d '\r')
[ -n "$V" ] && [ -f "$PKG/$F" ] || {
  echo "$PKG/LATEST.txt names no package that is there"; exit 2
}
PKG_SHA=$(sha256sum "$PKG/$F" | cut -c1-64)
[ "$PKG_SHA" = "$(sed -n 's/^sha256=//p' "$PKG/LATEST.txt" | tr -d '\r')" ] || {
  echo "the package does not match its LATEST.txt"; exit 2
}
echo "reading the ISO"
ISO_SHA=$(sha256sum "$ISO" | cut -c1-64)
# the ISO and the package of the same sources, or the report would not be of one release
COMMIT=$(tar -xzOf "$PKG/$F" ./COMMIT 2>/dev/null) || COMMIT=""
T=$(mktemp -u)
ISO_COMMIT=""
if xorriso -osirrox on -indev "$ISO" -extract /.disk/commit "$T" >/dev/null 2>&1; then
  ISO_COMMIT=$(cat "$T")
  rm -f "$T"
fi
[ -n "$COMMIT" ] && [ "$COMMIT" = "$ISO_COMMIT" ] ||
  {
    echo "the package is of commit ${COMMIT:-unknown}, the ISO of ${ISO_COMMIT:-unknown}:" \
      "build both from the same sources"
    exit 2
  }
RUN=${AGAIN:-$WORK/runs/$(date +%Y%m%d-%H%M%S)-$$}
if [ -n "$AGAIN" ] && { [ -z "$ONLY" ] || [ "$(cat "$AGAIN/images" 2>/dev/null)" != "$ISO_SHA $PKG_SHA" ]; }; then
  echo "-r needs -o, and the run of this very ISO and package"
  exit 2
fi
CACHE=$WORK/cache
mkdir -p "$RUN" "$CACHE"
REPORT=${OTR_RT_REPORT:-$ROOT/out/report-$V.json}
mkdir -p "$(dirname "$REPORT")"
# the old report of this version must not let through what this run is about to judge
rm -f "${REPORT:?}"
echo "$ISO_SHA $PKG_SHA" >"$RUN/images"
[ -f "$RUN/key" ] || ssh-keygen -q -t ed25519 -N '' -f "$RUN/key"
ISOS=$(dirname "$ISO")
export PKG ISO ISO_SHA ISOS V CACHE KEY=$RUN/key

# one line per scenario to run: name, file, argument
LIST=()
ALL=1
for f in "$REL"/scenarios/*.sh; do
  n=$(basename "$f" .sh)
  if grep -q '^# from-old' "$f"; then
    for o in $OLD; do LIST+=("$n-$o $n.sh $o"); done
  else LIST+=("$n $n.sh"); fi
done
for o in $FROM; do [[ " $OLD " == *" $o "* ]] || ALL=0; done
NAMES=()
for l in "${LIST[@]}"; do NAMES+=("${l%% *}"); done
if [ -n "$ONLY" ]; then
  [ -n "$AGAIN" ] || ALL=0
  SEL=()
  # shellcheck disable=SC2053   # a pattern is meant
  for l in "${LIST[@]}"; do [[ ${l%% *} == $ONLY ]] && SEL+=("$l"); done
  [ ${#SEL[@]} -gt 0 ] || {
    echo "no scenario matches $ONLY"; exit 2
  }
  LIST=("${SEL[@]}")
  [ -n "$AGAIN" ] || {
    NAMES=()
    for l in "${LIST[@]}"; do NAMES+=("${l%% *}"); done
  }
fi

. "$REL/lib/common.sh"
one() {
  local name=$1 file=$2 arg=${3:-} S=$RUN/$1 t0=$SECONDS limit rc=0 status
  rm -rf "${S:?}" # of the run before (-r)
  mkdir -p "$S"
  limit=$(sed -n 's/^# limit=//p' "$REL/scenarios/$file" | head -1)
  S=$S timeout -k 60 "${limit:-1800}" bash "$REL/lib/scenario.sh" "$file" $arg >"$S/log" 2>&1 || rc=$?
  # also after a scenario that was killed: no VM and no connected disk is left
  leftovers "$S" >>"$S/log" 2>&1
  case $rc in 0) status=pass ;; 3) status="not run" ;; *) status=fail ;; esac
  [ $rc = 0 ] || [ -s "$S/reason" ] || echo "ended with $rc" >"$S/reason"
  [ -f "$S/reason" ] || : >"$S/reason"
  printf '%s\t%s\t%s\t%s\n' "$name" "$status" "$((SECONDS - t0))" "$(head -1 "$S/reason")" >"$S/result"
  echo "$(date +%T) $name: $status ($((SECONDS - t0)) s) $(head -1 "$S/reason")"
}
# stopped (Ctrl-C, kill): the scenarios running are told to stop, each cleans up what it started
trap 'for p in $(jobs -p); do pkill -TERM -P "$p"; kill "$p"; done 2>/dev/null; exit 130' TERM INT
START=$SECONDS
echo "release suite of $V: ${#LIST[@]} scenarios, $J VMs at most, logs in $RUN"
for l in "${LIST[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$J" ]; do wait -n || true; done
  # shellcheck disable=SC2086   # name, file and argument
  one $l &
done
wait
python3 "$REL/lib/report.py" write "$REPORT" "$RUN" --version "$V" \
  --commit "$COMMIT" \
  --iso "$ISO_SHA" --package "$PKG_SHA" --complete "$ALL" --old "$OLD" --seconds "$((SECONDS - START))" "${NAMES[@]}"
