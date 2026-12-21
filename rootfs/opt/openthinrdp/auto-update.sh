#!/bin/bash
# Signed software updates, from GitHub or from the management folder (UPDATE_FROM=github|share|off).
#   LATEST.txt       version=<version> / file=<package>.tar.gz / sha256=<hash>
#   LATEST.txt.sig   detached OpenPGP signature of LATEST.txt
#   LATEST.txt.mldsa its post-quantum signature (ML-DSA-65, lib/common.sh pq_check), checked once this device has the
#                    post-quantum key of whoever signs: the project's in the image, the site's from the manager
#   <package>.tar.gz contains install.sh (+ files and .deb packages); management/publish/make-update.sh builds it
# Signatures accepted:
#   github  only the project key, /opt/openthinrdp/keys/openthinrdp-release.asc (in the image and the updates)
#   share   the project key (a release copied into the folder by the manager) or the key of the site,
#           /etc/openthinrdp/update-key.asc (your own packages, built into your image or brought by an update);
#           with UPDATE_KEY=site only the key of the site, once the device has one (the manager re-signs the
#           releases with it), else still the project key: a device is never left without updates
# "check-notice [folder]": run by report.sh (every device but UPDATE_FROM=off): the signed security notice of the project
# (lib/notice.sh), from GitHub, or from updates\notice\ of the management folder when its mount point is given. security=yes in a signed LATEST.txt: a release that installs by itself on a device without a management
# folder even when it is a major update.
# "check <mounted folder>": run by report.sh every 5 minutes and at boot, with the folder mounted.
# "check-github": run by report.sh too, but asks GitHub at most every 3 hours (UPDATE_GITHUB = owner/repository,
# the latest release that is not a pre-release).
# A new version is downloaded, its hash checked, and installed in the background ("install <version>", unit
# openthinrdp-update). Never an older version than the installed one; at most 3 attempts per version.
# UPDATE_TO=<version> instead of latest: exactly that version, also an older one (going back: "install <version>
# downgrade" puts back the FreeRDP of that package too), and nothing newer until the setting changes. Its index is
# updates\versions\<version>.txt in the folder (the manager writes one for every version it publishes) or
# LATEST.txt of the release v<version> on GitHub, signed as LATEST.txt is.
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/apt.sh"
. "$OTR/lib/update-fetch.sh"
PROJECT_KEY=$OTR/keys/openthinrdp-release.asc
SITE_KEY=$OTR_ETC/update-key.asc
# their post-quantum halves (ML-DSA-65): checked when present on the device, see pq_check
PROJECT_PQ=$OTR_PQ_PROJECT
SITE_PQ=$OTR_PQ_SITE
W=$OTR_LIB/update
ST=$W/status
# a device without a management folder asks before installing (kiosk.sh update_question): "<new> <current> [<major>]"
OFFER=/run/openthinrdp-update-offer
mkdir -p $W; chmod 700 $W
# an update job of the manager (schedule.sh) asks now: no 3-hour pause, no UPDATE_HOURS, for one hour
[ -n "$(find /run/openthinrdp-update-now -mmin -60 2>/dev/null)" ] && OTR_UPDATE_NOW=1
# Update now, pressed on the sign-in screen (kiosk.sh notice_band): the same, once
if [ "$1" = check-github ] && [ -n "$(kread openthinrdp-update-now 8)" ]; then OTR_UPDATE_NOW=1; rm -f "$OTR_KRUN/openthinrdp-update-now"; fi

# Packages the last update could not install (install.sh writes their names to packages-missing): said in the status
missing_note(){ [ -s "$OTR_LIB/packages-missing" ] && printf ', DEGRADED: missing packages %s' "$(cat "$OTR_LIB/packages-missing")"; }
if [ "$1" = install ]; then
  V=${2-}
  [[ $V =~ ^[0-9A-Za-z._-]+$ ]] && { [ -z "${3-}" ] || [ "${3-}" = downgrade ]; } || { echo "usage: $0 install <version> [downgrade]"; exit 2; }
  P=$W/pkg-$V; L=$OTR_LOG/update-$V.log
  [ -f "$P/install.sh" ] || { echo "ERROR $V: package not found" > $ST; exit 1; }
  echo "installing: $V (since $(date '+%d/%m %H:%M'))" > $ST
  ev "software update $V: installing"
  echo "2 $V" > /run/openthinrdp-update-progress   # percent and version, for the screens (ui.py)
  : > "$L"
  # Going back: install.sh installs a .deb only when it is newer than the installed one, and the install.sh of an
  # older package knows nothing of going back. So the FreeRDP of that version is put back here first (the reason to go
  # back is often FreeRDP itself), unless FreeRDP is pinned on this device.
  # (the packages of this device's architecture only: lib/common.sh pkg_debs)
  if [ "${3-}" = downgrade ] && [ -n "$(pkg_debs "$P")" ]; then
    DG=()
    for d in $(pkg_debs "$P"); do
      n=$(dpkg-deb -f "$d" Package); v=$(dpkg-deb -f "$d" Version)
      [[ $n == *freerdp* || $n == *winpr* ]] && [ -f $OTR_ETC/freerdp-pinned ] && continue
      [ "$(dpkg-query -W -f '${Version}' "$n" 2>/dev/null)" = "$v" ] || DG+=("$d")
    done
    if [ ${#DG[@]} -gt 0 ]; then
      echo "going back: ${DG[*]##*/}" >> "$L"
      apt_install --allow-downgrades "${DG[@]}" >> "$L" 2>&1 \
        || { echo "ERROR $V: putting back its packages failed (log $L)" > $ST; ev "software update $V FAILED: putting back its packages"; rm -f /run/openthinrdp-update-progress; exit 1; }
    fi
  fi
  ( cd "$P" && timeout 1800 bash ./install.sh ) >> "$L" 2>&1; rc=$?
  rm -f /run/openthinrdp-update-progress
  if [ $rc = 0 ]; then
    # the last update installed, for the status and the diagnostics; the version running is $OTR/VERSION (install.sh)
    echo "$V" > "$OTR_LIB/update-version"
    # an offer waiting on the screen was of before this version: gone (the next check offers what is newer still)
    rm -f $OFFER /run/openthinrdp-update-notes
    echo "up to date: $V ($(date '+%d/%m %H:%M'))$(missing_note)" > $ST
    ev "software update $V installed$(missing_note)"
    rm -rf "$P" "$W"/*.tar.gz "$W"/attempts-*
  else
    echo "ERROR $V: install failed (code $rc, attempt $(cat "$W/attempts-$V" 2>/dev/null)/3, log $L)" > $ST
    ev "software update $V FAILED (code $rc): $(grep -v '^$' "$L" | tail -1 | cut -c1-150)"
  fi
  # Shut down was pressed during the install (kiosk.sh waits for it): switch off now that it is recorded
  # (the file says poweroff or reboot)
  if [ -f "$OTR_KRUN/openthinrdp-poweroff-pending" ]; then
    a=$(kread openthinrdp-poweroff-pending 16); [ "$a" = reboot ] || a=poweroff
    ev "$a after the software update"; systemctl --no-block "$a"
  fi
  exit $rc
fi

# the packages still missing (missing_note) tried again, at most once an hour, until they are in
retry_missing(){ local f=$OTR_LIB/packages-missing m kb
  [ -s "$f" ] || return 0
  [ -z "$(find "$W/packages-retry" -mmin -60 2>/dev/null)" ] || return 0
  touch "$W/packages-retry"; m=$(cat "$f"); apt_update
  kb=$(apt_need_kb install --no-install-recommends $m)
  if [ -n "$kb" ] && disk_room "$kb" && apt_install $m >/dev/null 2>&1; then
    rm -f "$f"; ev "software update: the packages that were missing are installed now: $m"; fi; }
# get NAME DEST: one file of the update source (management folder or GitHub release)
get(){
  if [ "$SRC" = share ]; then cp "$D/$1" "$2" 2>/dev/null
  else
    upd_http "$BASE/$1" "$2"
  fi
}
# vle A B: version A is not newer than B (lib/common.sh ver_le, the Debian rule)
vle(){ ver_le "$1" "$2"; }
# notes FROM TO: the changes of the versions after FROM up to TO, from the CHANGELOG.md of the package (read out of it,
# nothing unpacked), as plain text (the update question shows them)
notes(){
  local l v keep=0
  while IFS= read -r l; do
    if [[ $l == "## "* ]]; then v=${l#\#\# }; v=${v%% *}; keep=0; ! vle "$v" "$1" && vle "$v" "$2" && keep=1; fi
    [ $keep = 1 ] && printf '%s\n' "$l"
  done < <(tar -xzOf "$W/$F" ./CHANGELOG.md 2>/dev/null) | sed 's/\*\*//g; s/`//g; s/^## //'
}
if [ "$1" = check-notice ]; then . "$OTR/lib/notice.sh"; notice_check "${2:-}"; exit 0; fi
# UPDATE_TO: latest, or the one version to have. Going back below the first version that knows this setting would
# bring back an updater that ignores it and goes straight up again: refused.
MIN_TO=0.2.0
TO=$(cfg UPDATE_TO); [ -z "$TO" ] && TO=latest
# UPDATE_CHANNEL=beta: from GitHub, with UPDATE_TO=latest, the newest of the release and of the beta: the
# release tagged "beta" holds the LATEST.txt of the newest pre-release and its package, signed as any release. A beta
# is a version number of its own, so a newer release takes its place by itself.
CH=$(cfg UPDATE_CHANNEL); [ "$CH" = beta ] || CH=stable
IDX=LATEST.txt
# finish TEXT: the status of the check, and the end of it (every early end of a check writes its status here)
finish(){ echo "$*" > $ST; exit 0; }
if [ "$TO" != latest ]; then
  [[ $TO =~ ^[0-9A-Za-z._-]+$ ]] || finish "IGNORED: UPDATE_TO=$TO is not a version"
  ver_le "$MIN_TO" "$TO" || finish "IGNORED: UPDATE_TO=$TO, going back is possible to $MIN_TO or later"
fi
# resolve_source <mode> [folder]: where the index comes from (check = the management folder, check-github = GitHub), and how often it is asked
resolve_source(){
  case "$1" in
    check)
      SRC=share; D="$2/updates"; KEYS=("$PROJECT_KEY" "$SITE_KEY"); PQKEYS=("$PROJECT_PQ" "$SITE_PQ")
      [ "$(cfg UPDATE_KEY)" = site ] && [ -s "$SITE_KEY" ] && { KEYS=("$SITE_KEY"); PQKEYS=("$SITE_PQ"); }
      [ "$TO" != latest ] && IDX=versions/$TO.txt
      [ -f "$D/$IDX" ] || { [ "$TO" != latest ] || finish "no update published in the management folder"
        finish "UPDATE_TO=$TO: this version is not in the management folder (updates\\versions)"; } ;;
    check-github)
      SRC=github; KEYS=("$PROJECT_KEY"); PQKEYS=("$PROJECT_PQ")
      REPO=$(cfg UPDATE_GITHUB)
      if [ "$TO" = latest ]; then BASE=${OTR_UPDATE_BASE_URL:-https://github.com/$REPO/releases/latest/download}
      else BASE=$(printf "${OTR_UPDATE_TAG_URL:-https://github.com/$REPO/releases/download/v%s}" "$TO"); fi
      # at most every 3 hours once GitHub answered (report.sh runs every 5 minutes: without network, e.g. right
      # after boot, it simply tries again at the next run); a changed UPDATE_TO is asked at once
      # (an open offer is not held back: the answer from the device is waited for)
      # (OTR_UPDATE_NOW: a scheduled job of the manager asks now)
      [ -z "$OTR_UPDATE_NOW" ] && [ -f $W/github-checked ] && [ "$(cat $W/github-checked)" = "$TO $CH" ] && [ ! -f $OFFER ] && [ $(( $(date +%s) - $(stat -c %Y $W/github-checked) )) -lt 10800 ] && exit 0 ;;
    *) echo "usage: $0 check <mounted folder> | check-github | install <version> [downgrade]"; exit 2 ;;
  esac
}
# fetch_index: the index of the update (LATEST.txt) fetched and verified (OpenPGP and post-quantum), its version, package and hash read
fetch_index(){
  [ -s "${KEYS[0]}" ] || [ -s "${KEYS[1]:-}" ] || { finish "updates disabled: no signing key"; }
  # a live system that keeps nothing (no settings partition in use: Ventoy, a CD, a stick without room, or the partition
  # made at this start, in use from the next one): an update would be downloaded and unpacked into the memory and be gone
  # at the next start, to be downloaded again then. Only the index is read, below, to tell the person that a newer release
  # is out (the stick has to be written again)
  LIVE_LOST=""; live_stick && ! live_kept && LIVE_LOST=1
  updating && exit 0      # an install is already running
  # one check at a time (a manual run over SSH can overlap the timer's): the second one leaves at once
  exec 7>"$W/check.lock"; flock -n 7 || exit 0
  rm -f $W/LATEST.txt $W/LATEST.txt.sig $W/LATEST.txt.mldsa
  get "$IDX" $W/LATEST.txt; rc=$?
  # the beta channel: the index of the beta too, taken (with its signatures and its package, from there) when it names a
  # newer version than the release, or there is no release yet
  if [ $SRC = github ] && [ "$TO" = latest ] && [ $CH = beta ]; then
    B0=$BASE; BASE=${OTR_UPDATE_BETA_URL:-https://github.com/$REPO/releases/download/beta}
    rm -f $W/LATEST.beta; get "$IDX" $W/LATEST.beta; rb=$?
    VS=$(kv version $W/LATEST.txt)
    VB=$(kv version $W/LATEST.beta)
    if [ $rb = 0 ] && [ -n "$VB" ] && { [ $rc != 0 ] || [ -z "$VS" ] || ! vle "$VB" "$VS"; }; then
      mv -f $W/LATEST.beta $W/LATEST.txt; rc=0; SRC_BETA=1
    else BASE=$B0; rm -f $W/LATEST.beta; [ $rc = 3 ] && [ $rb = 1 ] && rc=1; fi
  fi
  # GitHub answered (also "no release yet"): next question in 3 hours. No answer: at the next run
  [ $SRC = github ] && { [ $rc = 0 ] || [ $rc = 3 ]; } && echo "$TO $CH" > $W/github-checked
  if [ $rc != 0 ]; then
    finish "no update found ($SRC$([ $SRC = github ] && echo " $REPO$([ $rc = 1 ] && echo ', not reachable')"), $(date '+%d/%m %H:%M'))"; fi
  upd_verify_index get "$IDX" $SRC $W KEYS PQKEYS; VR=$?
  if [ $VR = 1 ]; then
    S=$(md5sum < $W/LATEST.txt | cut -c1-32)
    [ "$(cat $W/bad-signature 2>/dev/null)" = "$S" ] || { ev "update from $SRC with an INVALID signature: ignored"; echo "$S" > $W/bad-signature; }
    finish "IGNORED: invalid signature on LATEST.txt ($SRC)"
  fi
  # the post-quantum signature: fetched only when this device has a key to check it with (none = as before), by upd_verify_index
  # (GitHub not answering at all for it: asked again at the next run, not in 3 hours)
  [ $SRC = github ] && [ "$UPD_PQ_RC" = 1 ] && { rm -f $W/github-checked; finish "no update found (github $REPO, not reachable), $(date '+%d/%m %H:%M')"; }
  if [ $VR = 3 ]; then
    S=$(md5sum < $W/LATEST.txt | cut -c1-32)
    [ "$(cat $W/bad-signature 2>/dev/null)" = "pq $S" ] || { ev "update from $SRC refused: $PQWHY"; echo "pq $S" > $W/bad-signature; }
    finish "IGNORED: LATEST.txt ($SRC): $PQWHY"
  fi
  upd_index_fields $W/LATEST.txt || { finish "IGNORED: LATEST.txt not valid"; }
  V=$UPD_V; F=$UPD_F; H=$UPD_H
  [ "$TO" != latest ] && [ "$V" != "$TO" ] && { finish "IGNORED: UPDATE_TO=$TO but the index found is for $V ($SRC)"; }
  PIN=""; [ "$TO" != latest ] && PIN=", UPDATE_TO=$TO"
  [ -n "${SRC_BETA:-}" ] && PIN=", beta"
}
# decide_install: whether this version is to be installed now (newer than the running one, the package here and whole, room on the disk, major update and update hours rules)
decide_install(){
  # the version running: the one of the image or of the last package installed (install.sh writes it). Not the record
  # of the last update (update-version): a newer image over a kept /var/lib would still say the update of before
  CUR=$(cat "$OTR/VERSION" 2>/dev/null)
  [ "$V" = "$CUR" ] && { rm -f $OFFER; retry_missing; finish "up to date: $V ($SRC$PIN, $(date '+%d/%m %H:%M'))$(missing_note)"; }
  DOWN=""
  if [ -n "$CUR" ] && vle "$V" "$CUR"; then
    # older than the installed one: only when asked for by UPDATE_TO
    [ "$TO" = latest ] && { rm -f $OFFER; finish "up to date: $CUR ($SRC has $V, older: ignored)"; }
    DOWN=downgrade
  fi
  if [ -n "$LIVE_LOST" ]; then
    [ $SRC = github ] && [ -z "$DOWN" ] && { printf '%s %s\n' "$CUR" "$V" > /run/openthinrdp-live-old; chmod 644 /run/openthinrdp-live-old; }
    finish "SKIPPED: a live system that keeps nothing (no settings partition in use): an update now would be lost at the next start"
  fi
  N=$(cat "$W/attempts-$V" 2>/dev/null || echo 0)
  [ "$N" -ge 3 ] && { finish "ERROR $V: 3 failed attempts, not retrying (log $OTR_LOG/update-$V.log)"; }
  # at least 10 minutes between attempts: every event line starts report.sh, and without this pause the 3
  # attempts burned out in seconds (e.g. on a freshly installed device with apt busy)
  if [ "$N" -ge 1 ] && [ $(( $(date +%s) - $(stat -c %Y "$W/attempts-$V" 2>/dev/null || echo 0) )) -lt 600 ]; then exit 0; fi
  # Room on the disk: a package of an older version still here goes first. Then the package must fit three
  # times over (the download, its unpacked copy, the files and packages it installs), with the reserve of lib/apt.sh
  # left free; its size is known from the management folder, from GitHub only once downloaded (50 MB until then).
  # Not enough: nothing downloaded, the reason in the status and once in the events, and tried again at every check.
  find "$W" -maxdepth 1 \( -name 'pkg-*' -o -name '*.tar.gz' -o -name '*.tar.gz.part' \) ! -name "pkg-$V" ! -name "$F" -exec rm -rf {} + 2>/dev/null
  room(){ # KB: fits, or the status says why
    disk_room "$1" && { rm -f "$W/room-$V"; return 0; }
    local m; m="SKIPPED $V: $(disk_short "$1") ($SRC)"; echo "$m" > $ST
    [ -f "$W/room-$V" ] || { touch "$W/room-$V"; ev "software update $V waits: $(disk_short "$1")"; }
    return 1; }
  SZ=51200; [ "$SRC" = share ] && SZ=$(( $(stat -c %s "$D/$F" 2>/dev/null || echo 52428800) / 1024 ))
  [ -f "$W/$F" ] && SZ=$(( $(stat -c %s "$W/$F") / 1024 ))
  # already here and whole (downloaded while waiting for the choice on the device): not again
  if [ ! -f "$W/$F" ] || [ "$(sha256sum < "$W/$F" | cut -c1-64)" != "$H" ]; then
    room $(( SZ * 3 )) || exit 0
    get "$F" "$W/$F.part" || { rm -f "$W/$F.part"; finish "ERROR $V: download of $F failed ($SRC)"; }
    if [ "$(sha256sum < "$W/$F.part" | cut -c1-64)" != "$H" ]; then
      rm -f "$W/$F.part"; finish "ERROR $V: package hash differs from LATEST.txt (incomplete copy?)"; fi
    mv -f "$W/$F.part" "$W/$F"
  fi
  # downloaded: what it still needs, now that its size is known (the unpacked copy and the install)
  room $(( $(stat -c %s "$W/$F") / 1024 * 2 )) || exit 0
  # Major updates (a change to how a session connects or runs): LATEST.txt, signed, names the newest one in major=.
  # Going from below it to it or past it crosses it. Never by itself: through the manager, or asked on the device.
  MAJ=$(kv major $W/LATEST.txt); [[ $MAJ =~ ^[0-9A-Za-z._-]+$ ]] || MAJ=""
  CROSS=""; [ -n "$MAJ" ] && [ -z "$DOWN" ] && ! vle "$MAJ" "$CUR" && vle "$MAJ" "$V" && CROSS=$MAJ
  if [ -s "$OTR_LIB/central-common.conf" ]; then
    # Managed (central settings from a management folder): updates as the site says, no question on the device. A
    # major one only once the manager released it to this device: UPDATE_MAJOR (written by the manager after its
    # second confirmation, in common.conf or in the file of a group) at that major version or later.
    if [ -n "$CROSS" ] && ! { [ -n "$(cfg UPDATE_MAJOR)" ] && vle "$CROSS" "$(cfg UPDATE_MAJOR)"; }; then
      rm -f $OFFER; finish "found $V ($SRC): major update ($CROSS), installed once it is released from the manager"
    fi
  else
    # No management folder (the live system from the USB stick, an image of its own with site.conf only): a normal
    # update installs by itself, as on the devices of a folder: in the background, during a session too, and the next
    # session has it (not asked at the sign-in screen, where the first start would wait for it). A major update
    # only is asked on the device, at the sign-in screen, with its changes (kiosk.sh update_question): only with a yes,
    # "not now" until the next start.
    # a security update (security=yes in the signed LATEST.txt) is installed without the question, also a major one
    if [ -n "$CROSS" ] && [ "$(kv security $W/LATEST.txt)" = yes ]; then
      [ -f "$W/security-said-$V" ] || { touch "$W/security-said-$V"; ev "software update $V: a security update, installed without the question although it is a major update ($CROSS)"; }
      CROSS=""
    fi
    if [ -n "$CROSS" ] && [ "$(kread openthinrdp-update-accepted 64)" != "$V" ]; then
      [ -f "$OTR_KRUN/openthinrdp-update-declined" ] && { rm -f $OFFER; finish "kept $CUR by choice on the device ($V available, $SRC), asked again at the next start"; }
      notes "$CUR" "$V" > /run/openthinrdp-update-notes 2>/dev/null; chmod 644 /run/openthinrdp-update-notes
      printf '%s %s %s\n' "$V" "$CUR" "$CROSS" > $OFFER.new; chmod 644 $OFFER.new
      cmp -s $OFFER.new $OFFER && rm -f $OFFER.new || mv -f $OFFER.new $OFFER
      finish "found $V ($SRC): asked on the device at the sign-in, major update"
    fi
  fi
  # UPDATE_HOURS = the hours an update may install in (02-05, also across midnight: 22-06), managed devices only; the
  # package is already here, it installs at the first report inside them (or at once with a scheduled update job)
  UH=$(cfg UPDATE_HOURS)
  if [ -s "$OTR_LIB/central-common.conf" ] && [ -z "$OTR_UPDATE_NOW" ] && [[ $UH =~ ^([0-9]{1,2})-([0-9]{1,2})$ ]]; then
    a=$((10#${BASH_REMATCH[1]})); b=$((10#${BASH_REMATCH[2]})); h=$((10#$(date +%H)))
    if { [ $a -le $b ] && { [ $h -lt $a ] || [ $h -ge $b ]; }; } || { [ $a -gt $b ] && [ $h -lt $a ] && [ $h -ge $b ]; }; then
      finish "found $V ($SRC$PIN): installs between $a:00 and $b:00 (UPDATE_HOURS)"
    fi
  fi
}
# start_install: the package unpacked and its install started in a unit of its own
start_install(){
  # unpacked only now, to be installed: a package that waits (for its hours, for a major update to be released, for the
  # answer on the device) is not unpacked again at every check, every 5 minutes, on a disk that is often a small flash
  rm -rf "$W/pkg-$V"; mkdir -p "$W/pkg-$V"
  tar -xzf "$W/$F" -C "$W/pkg-$V" || { rm -rf "$W/pkg-$V"; finish "ERROR $V: package cannot be extracted"; }
  rm -f $OFFER /run/openthinrdp-update-now
  # the status before the start: the install, already running once systemd-run returns, writes its own after it
  if [ -n "$DOWN" ]; then echo "found $V ($SRC$PIN): going back from $CUR, install started" > $ST
  else echo "found $V ($SRC$PIN): install started" > $ST; fi
  # an attempt counts once the install started: systemd refusing it uses up none
  # (the count is written first, the install reads it in its failure message; put back when systemd-run refuses)
  echo $((N + 1)) > "$W/attempts-$V"
  systemd-run --unit=openthinrdp-update --collect --no-block --property=Nice=10 "$OTR/auto-update.sh" install "$V" $DOWN >/dev/null 2>&1 \
    || { if [ "$N" = 0 ]; then rm -f "$W/attempts-$V"; else echo "$N" > "$W/attempts-$V"; fi
         finish "ERROR $V: the install could not be started (systemd-run), tried again at the next check"; }
  [ -n "$DOWN" ] && ev "software update: going back from $CUR to $V (UPDATE_TO)"
}

resolve_source "$@"
fetch_index
decide_install
start_install
exit 0
