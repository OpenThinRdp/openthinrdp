# Offering the package under test to an installed device of an older version. Sourced after server.sh.
# The package is the one of -p, byte for byte; only its index is signed here, with a throw-away key that takes the
# place of the project's (without a management folder) or is the site's (with one) on the disk of the scenario.
WWW_PORT=""
# the web server of a scenario, laid out as GitHub is
WWW=$S/www
RELEASES=$WWW/OpenThinRdp/openthinrdp/releases
LATEST=$RELEASES/latest/download

# throwaway_key: a key of this scenario, public half in $S/key.asc
throwaway_key() {
  [ -f "$S/key.asc" ] && return 0
  mkdir -m 700 "$S/gpg"
  GNUPGHOME=$S/gpg gpg --batch --quiet --passphrase '' --quick-gen-key suite@example.invalid rsa3072 sign never \
    2>/dev/null || notrun "no test key"
  GNUPGHOME=$S/gpg gpg --batch --armor --export suite@example.invalid >"$S/key.asc"
}
# publish DIR: LATEST.txt and the package of -p in DIR, signed
publish() {
  throwaway_key
  mkdir -p "$1"
  cp "$PKG"/LATEST.txt "$PKG"/*.tar.gz "$1"/
  sign_index "$1/LATEST.txt"
}
sign_index() {
  GNUPGHOME=$S/gpg gpg --batch --yes --local-user suite@example.invalid --armor --detach-sign -o "$1.sig" "$1"
}

# http_server: $WWW on the test machine, for the device http://10.0.2.2:$WWW_PORT
http_server() {
  WWW_PORT=$(free_port)
  python3 -m http.server "$WWW_PORT" --bind 127.0.0.1 -d "$WWW" >"$S/http.log" 2>&1 &
  BG+=($!)
  need 20 "the web server" curl -sf -o /dev/null "http://127.0.0.1:$WWW_PORT/"
}

# release_step VERSION: a release of GitHub that an update goes through (the bridge), kept in the cache
release_step() {
  local d=$CACHE/release-$1 f
  if [ ! -f "$d/complete" ]; then
    mkdir -p "$d"
    for f in LATEST.txt LATEST.txt.sig LATEST.txt.mldsa "openthinrdp-update-$1.tar.gz"; do
      curl -sfL -o "$d/$f" "https://github.com/OpenThinRdp/openthinrdp/releases/download/v$1/$f" ||
        notrun "release $1 could not be downloaded ($f)"
    done
    touch "$d/complete"
  fi
  mkdir -p "$RELEASES/download/v$1"
  cp "$d"/LATEST.txt* "$d"/*.tar.gz "$RELEASES/download/v$1/"
}

# github_disk FILE: the device asks this web server instead of GitHub and trusts the throw-away key. OTR_GITHUB is read
# from 0.5.0 on, the other variables by the versions before
github_disk() {
  local web=http://10.0.2.2:$WWW_PORT
  local r=$web/OpenThinRdp/openthinrdp/releases
  disk_mount "$1"
  sudo -n install -m 644 "$S/key.asc" "$S/mnt/opt/openthinrdp/keys/openthinrdp-release.asc"
  sudo -n rm -f "${S:?}/mnt/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem"
  sudo -n mkdir -p "$S/mnt/etc/systemd/system.conf.d"
  local env="OTR_GITHUB=$web OTR_UPDATE_BASE_URL=$r/latest/download OTR_UPDATE_TAG_URL=$r/download/v%%s"
  env+=" OTR_UPDATE_BETA_URL=$r/download/beta OTR_UPDATE_NOTICE_URL=$r/download/notice"
  printf '[Manager]\nDefaultEnvironment=%s\n' "$env" |
    sudo -n tee "$S/mnt/etc/systemd/system.conf.d/suite.conf" >/dev/null
  disk_umount
}

# stand_in_key: the step through 0.4.4 puts the project's keys back, and requires its post-quantum signature from then
# on: the throw-away key again (a real device keeps the project's, which signs both)
stand_in_key() {
  vm_ssh "sudo -n tee /opt/openthinrdp/keys/openthinrdp-release.asc >/dev/null &&
    sudo -n rm -f /opt/openthinrdp/keys/openthinrdp-release-mldsa.pem /var/lib/openthinrdp/pq-required.github" \
    <"$S/key.asc" 2>/dev/null || true
}
# update_failed: the event of an update that failed (the step before a newer release ends with one that is not)
update_failed() { gssh "sudo -n grep -E 'software update .*FAILED' /var/log/openthinrdp/events.log" |
  grep -v 'as the step before' | tail -1 | grep .; }
version_is() { [ "$(gssh cat /opt/openthinrdp/VERSION)" = "$1" ]; }
update_done() { version_is "$V" && ! gssh systemctl is-active -q openthinrdp-update; }
# wait_update: until the device runs the version under test. A device before 0.5.0 asks on its screen before a major
# update: answered yes. The check is asked again (the 3 hours between two questions do not count here)
wait_update() {
  local end=$((SECONDS + ${1:-1500})) said
  until update_done; do
    ! said=$(update_failed) || fail "the device says: $said"
    [ -z "${STEP-}" ] || stand_in_key
    [ $SECONDS -lt $end ] || {
      gssh "sudo -n cat /var/lib/openthinrdp/update/status; sudo -n tail -30 /var/log/openthinrdp/update-*.log"
      fail "not updated to $V within ${1:-1500} s"
    }
    if vm_running && screen_has 'major update|aggiornamento importante'; then
      say "the question of the major update: yes"
      vm_key ret
    fi
    gssh "sudo -n rm -f /var/lib/openthinrdp/update/github-checked
      sudo -n systemctl start --no-block openthinrdp-report" || true
    waitfor 20 update_done || true
  done
  say "ok: updated to $V"
}

# old_device OLD SETTING...: a device installed from the ISO of the old version, not yet started
old_disk() {
  local old=$1; shift
  local iso=$ISOS/openthinrdp-$old.iso
  [ -f "$iso" ] || notrun "no ISO of $old next to the ISO under test ($iso)"
  ISO=$iso
  ISO_SHA=$(sha256sum "$iso" | cut -c1-64)
  base_disk bios
  DISK=$S/disk.qcow2
  overlay "$BASE" "$DISK"
  disk_access "$DISK" "$@"
  # the old dhcpcd saying goodbye while the switch to networkd stops it for good (lease released; network_is checks that
  # it is gone and the network is up)
  JOURNAL_ALSO='dhcpcd\[[0-9]+\]: main: control_stop: No such file or directory$'
}

# updated_checks [PACKAGE FOLDER]: what must still be so after the update: the settings, the keyboard, FreeRDP of the
# release installed (the one under test), a session
updated_checks() {
  # what the boot applies from the settings (the keyboard) is there once the start is over
  need 180 "the start finished" booted
  check "the setting set before the update is kept" gssh "sudo -n grep -rqx 'TITLE=Kept by the update' /etc/openthinrdp"
  check "the keyboard is kept" gssh "grep -q 'XKBLAYOUT=\"it\"' /etc/default/keyboard"
  healthy bios
  check "xfreerdp3 starts" gssh "xfreerdp3 /version | grep -q 'FreeRDP version'"
  # every client package of FreeRDP the release carries is installed at its version (freerdp-x11 since 3.34, where
  # freerdp3-x11 only holds the name)
  local deb name want
  for deb in $(tar -tzf "${1:-$PKG}"/*.tar.gz | grep -E '^\./debs/amd64/freerdp3?-x11_'); do
    deb=${deb##*/}
    name=${deb%%_*}
    want=${deb#*_}
    want=${want%_*}
    check "$name $want installed" gssh "dpkg-query -W -f '\${Version}' $name | grep -qxF '$want'"
  done
  session_on_it "after the update: a session on the server"
  need 90 "the session on the screen" screen_has 'OTR.?SESSION.?OK'
}
# session_on_it WHAT: signed in on the Italian keyboard of kept_settings, whose '-' is where an American one has '/'
session_on_it() {
  vm_type 'Prova/0300!'
  vm_key ret
  need 120 "$1" rdp_session
}
kept_settings() {
  printf '%s\n' "BROKER=10.0.2.2:$RDP_PORT" DEFAULT_USER=tester RDP_CERT=ignore LANGUAGE=en KEYBOARD=it \
    "TITLE=Kept by the update"
}

# check_now: the device asks for the update now (not only every 5 minutes, or every 3 hours to GitHub)
# network_is new|old: networkd (from 0.5.0) or what was there before, and the device still at its address
network_is() {
  local unit=systemd-networkd
  [ "$1" = new ] || unit=networking
  need 180 "the $1 network ($unit)" gssh "systemctl is-active -q $unit"
  if [ "$1" = new ]; then
    check "the old dhcpcd is gone" gssh "! pgrep -x dhcpcd"
  else
    check "networkd not started" gssh "! systemctl is-active -q systemd-networkd"
  fi
  check "the same address" gssh "ip -4 -o addr show scope global | grep -qw 10.0.2.15"
}

# upgrade OLD NETWORK: a device of version OLD without a management folder updates itself (the releases of GitHub), and
# starts again as the next morning. NETWORK old: apt reaches no mirror, so the device cannot get what networkd needs
upgrade() {
  local old=$1 net=$2 set
  rdp_server
  mapfile -t set < <(kept_settings)
  publish "$LATEST"
  [ "$(printf '%s\n' "$old" 0.4.3 | sort -V | head -1)" = 0.4.3 ] || {
    release_step 0.4.4
    STEP=1
  }
  http_server
  old_disk "$old" "${set[@]}" UPDATE_FROM=github
  github_disk "$DISK"
  if [ "$net" = old ]; then
    disk_mount "$DISK"
    echo 'Acquire::http::Proxy "http://127.0.0.1:9";' | sudo -n tee "$S/mnt/etc/apt/apt.conf.d/99suite" >/dev/null
    disk_umount
  fi
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "the device starts as $old" version_is "$old"
  wait_update
  no_failed_units
  vm_off
  vm_start --fw bios --disk "$DISK"
  need 180 "ssh answers" vm_ssh true
  check "version $V" version_is "$V"
  network_is "$net"
  updated_checks
  vm_off
}

check_now() {
  gssh "sudo -n rm -f /var/lib/openthinrdp/update/github-checked /var/lib/openthinrdp/update/attempts-*
    sudo -n systemctl restart openthinrdp-report"
}
update_status() { gssh "sudo -n cat /var/lib/openthinrdp/update/status"; }
status_says() { update_status | grep -qE "$1"; }
# publish_release FOLDER VERSION: the release VERSION of the project (signed with its key) as the manager publishes it
publish_release() {
  release_step "$2"
  mkdir -p "$1/versions"
  cp "$RELEASES/download/v$2"/*.tar.gz "$1/"
  local s
  for s in "" .sig .mldsa; do cp "$RELEASES/download/v$2/LATEST.txt$s" "$1/versions/$2.txt$s"; done
}
