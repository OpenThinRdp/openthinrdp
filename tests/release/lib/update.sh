# Offering the package under test to an installed device of an older version. Sourced after server.sh.
# The package is the one of -p, byte for byte; only its index is signed here, with a throw-away key that takes the
# place of the project's (without a management folder) or is the site's (with one) on the disk of the scenario.
GITHUB_PORT=""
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

# web_certificate NAME...: a throw-away authority ($S/ca.crt) and a certificate of it for those names ($S/web/web.crt,
# web.key)
web_certificate() {
  local key=(-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes) names
  names=$(printf 'DNS:%s,' "$@")
  mkdir -p "$S/web"
  {
    openssl req -x509 "${key[@]}" -days 30 -subj "/CN=release suite" -keyout "$S/ca.key" -out "$S/ca.crt" \
      -addext "keyUsage=critical,keyCertSign" &&
      openssl req "${key[@]}" -subj "/CN=$1" -addext "subjectAltName=${names%,}" \
        -addext extendedKeyUsage=serverAuth -keyout "$S/web/web.key" -out "$S/web/web.csr" &&
      openssl x509 -req -in "$S/web/web.csr" -CA "$S/ca.crt" -CAkey "$S/ca.key" -CAcreateserial \
        -copy_extensions copy -days 30 -out "$S/web/web.crt"
  } 2>"$S/openssl.log" || notrun "no certificate for $1"
}
# github_server: $WWW as https://github.com for the devices of this scenario, with a certificate of a throw-away
# authority that github_disk makes them trust; sets GITHUB_PORT, which vm_start forwards 10.0.2.100:443 to
github_server() {
  web_certificate github.com
  GITHUB_PORT=$(free_port)
  mkdir -p "$WWW"
  python3 "$LIB/https.py" "$GITHUB_PORT" "$WWW" "$S/web/web.crt" "$S/web/web.key" >"$S/http.log" 2>&1 &
  BG+=($!)
  need 20 "the web server" curl -sf -o /dev/null --cacert "$S/ca.crt" \
    --connect-to "github.com:443:127.0.0.1:$GITHUB_PORT" https://github.com/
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

# trust_disk FILE: the throw-away authority of the websites of a scenario is trusted by the device, and the throw-away
# key takes the place of the project's (nothing of the product changed)
trust_disk() {
  disk_mount "$1"
  sudo -n install -m 644 "$S/key.asc" "$S/mnt/opt/openthinrdp/keys/openthinrdp-release.asc"
  sudo -n rm -f "${S:?}/mnt/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem"
  # both: the bundle programs read now, and the folder it is made from again
  sudo -n install -D -m 644 "$S/ca.crt" "$S/mnt/usr/local/share/ca-certificates/release-suite.crt"
  sudo -n tee -a "$S/mnt/etc/ssl/certs/ca-certificates.crt" <"$S/ca.crt" >/dev/null
  disk_umount
}
# github_disk FILE: github.com is this scenario's web server for the device (every version of it): its name leads to
# the address qemu forwards
github_disk() {
  trust_disk "$1"
  disk_mount "$1"
  echo "10.0.2.100 github.com" | sudo -n tee -a "$S/mnt/etc/hosts" >/dev/null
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
# version_is VERSION [CHANNEL]: the one installed, asked over CHANNEL (the ssh of the VM of the scenario unless said)
version_is() { [ "$("${2:-gssh}" cat /opt/openthinrdp/VERSION)" = "$1" ]; }
# the unit of the update has ended (nothing said: the device could not be asked)
update_ended() { case "$(gssh systemctl is-active openthinrdp-update)" in inactive | failed) true ;; *) false ;; esac; }
update_done() { version_is "$V" && update_ended; }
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

# old_disk OLD SETTING...: a device installed from the ISO of the old version, not yet started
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
  local deb name want debs
  debs=$(tar -tzf "${1:-$PKG}"/*.tar.gz | grep -E '^\./debs/amd64/freerdp3?-x11_')
  [ -n "$debs" ] || fail "the package carries no client package of FreeRDP (debs/amd64/freerdp*-x11_*)"
  for deb in $debs; do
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

# network_is new|old: networkd (from 0.5.0) or what was there before, and the device still at its address
network_is() {
  local unit=systemd-networkd
  [ "$1" = new ] || unit=networking
  need 180 "the $1 network ($unit)" gssh "systemctl is-active -q $unit"
  if [ "$1" = new ]; then
    check "the old dhcpcd is gone" absent "pgrep -x dhcpcd" gssh
  else
    check "networkd not started" gssh "test \$(systemctl is-active systemd-networkd) = inactive"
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
  github_server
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

# check_now: the device asks for the update now (not only every 5 minutes, or every 3 hours to GitHub)
check_now() {
  gssh "sudo -n sh -c 'cd /var/lib/openthinrdp/update && rm -f github-checked attempts-*'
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

# force_update: what "Force update" of the manager runs on the device (manager, PowerDesk "update")
force_update() {
  gssh "sudo -n sh -c 'cd /var/lib/openthinrdp/update 2>/dev/null && rm -f github-checked attempts-*'
    sudo -n systemctl start --no-block openthinrdp-report.service"
}
# gave_up VERSION N: the N-th attempt at VERSION is over
gave_up() {
  [ "$(gssh "sudo -n cat /var/lib/openthinrdp/update/attempts-$1")" = "$2" ] && update_ended &&
    gssh "sudo -n grep -q '^ERROR $1' /var/lib/openthinrdp/update/status"
}
# stuck_at VERSION: the device as the one of #298: VERSION in the management folder, three attempts at it failed for
# want of the Internet, and it tries no more. Its folder of the updates is left as the attempts left it
stuck_at() {
  local n=$S/share/updates try
  release_step "$1"
  rm -f "$n"/*.tar.gz
  cp "$RELEASES/download/v$1/LATEST.txt" "$RELEASES/download/v$1"/*.tar.gz "$n/"
  sign_index "$n/LATEST.txt"
  for try in 1 2 3; do
    # (10 minutes between two attempts: the count made older, as if they had gone by)
    gssh "sudo -n sh -c 'cd /var/lib/openthinrdp/update && rm -f github-checked
      [ ! -e attempts-$1 ] || touch -d -11min attempts-$1'
      sudo -n systemctl start --no-block openthinrdp-report" || true
    need 900 "attempt $try at $1 failed" gave_up "$1" "$try"
  done
  # the failure of those devices: apt knows the packages of Debian and cannot fetch them
  check "$1 failed fetching from the mirror" gssh "sudo -n grep -q 'Failed to fetch' /var/log/openthinrdp/update-$1.log"
  check "still on the old version" absent "grep -qx '$1' /opt/openthinrdp/VERSION" gssh
  force_update || fail "Force update could not be asked"
  need 900 "Force update tries $1 again" gave_up "$1" 1
  # (its failures are what was wanted: the wait for the version under test does not read them)
  gssh "sudo -n sed -i 's/software update $1 .*FAILED/$1 not installed/' /var/log/openthinrdp/events.log" || true
  rm -f "$n"/*.tar.gz
  publish "$n"
}

# offline_update PORTAL OLD...: devices of a management folder (a Windows share) with no way to the Internet (qemu's
# "restrict": only the share and the desktop answer), one of each version OLD, updated one after the other. PORTAL yes:
# apt also goes through a proxy that answers every request with a sign-in page, as a company's does
offline_update() {
  local portal=$1 old set port before
  shift
  rdp_server
  mapfile -t set < <(
    kept_settings | sed 's/10\.0\.2\.2:/10.0.2.100:/'
    managed_settings | sed 's/10\.0\.2\.2/10.0.2.100/'
  )
  mkdir -p "$S/share/config" "$S/share/updates"
  throwaway_key
  echo UPDATE_MAJOR=0.4.3 >"$S/share/config/common.conf"
  smb_share "$S/share"
  GUEST_FWD=("10.0.2.100:445=445" "10.0.2.100:$RDP_PORT=$RDP_PORT")
  if [ "$portal" = yes ]; then
    port=$(free_port)
    python3 -I "$LIB/portal.py" "$port" >"$S/portal.log" 2>&1 &
    BG+=($!)
    need 20 "the proxy" curl -s -o /dev/null "http://127.0.0.1:$port/"
    GUEST_FWD+=("10.0.2.101:3128=$port")
  fi
  for old; do
    say "from $old, without Internet$([ "$portal" = no ] || echo ", behind a proxy that asks to sign in")"
    old_disk "$old" "${set[@]}"
    managed_disk "$DISK"
    # as a device that once reached its mirror: apt knows the packages of Debian, and finds out only while fetching
    # them that it cannot (#298). Without those lists it says at once that it does not know them, and leaves them out
    rm -f "$S"/share/updates/*
    unset OFFLINE
    vm_start --fw bios --disk "$DISK"
    need 300 "the lists of the mirror, while there is Internet" vm_ssh "sudo -n apt-get update -qq"
    vm_off
    publish "$S/share/updates"
    OFFLINE=1
    if [ "$portal" = yes ]; then
      disk_mount "$DISK"
      printf 'Acquire::%s::Proxy "http://10.0.2.101:3128";\n' http https |
        sudo -n tee "$S/mnt/etc/apt/apt.conf.d/99suite" >/dev/null
      disk_umount
    fi
    vm_start --fw bios --disk "$DISK"
    need 180 "ssh answers" vm_ssh true
    check "the device starts as $old" version_is "$old"
    check "no way to the Internet" gssh \
      "test -z \"\$(timeout 8 bash -c '</dev/tcp/1.1.1.1/80 && echo reached' 2>/dev/null)\""
    # the release before, given up after 3 attempts, is where the devices of #298 were
    [ "$old" != "$LAST_RELEASE" ] || stuck_at 0.5.0
    before=$(gssh "grep -c ' install ' /var/log/dpkg.log") || before=0
    [ "$old" != "$LAST_RELEASE" ] || force_update
    wait_update
    say "packages installed by the update: $(($(gssh "grep -c ' install ' /var/log/dpkg.log") - before))"
    check "no package is missing" gssh "test ! -e /var/lib/openthinrdp/packages-missing"
    check "no mirror was asked" absent "sudo -n grep -q 'the mirror is asked' /var/log/openthinrdp/update-$V.log" gssh
    no_failed_units
    vm_off
    vm_start --fw bios --disk "$DISK"
    need 180 "ssh answers" vm_ssh true
    check "version $V" version_is "$V"
    network_is new
    # a company's network without Internet has its gateway all the same; qemu names none when it restricts the device,
    # and the sign-in waits for one (as before 0.5.0). Nothing goes further than the test machine's forwards
    gssh "sudo -n ip route add default via 10.0.2.2" || fail "the gateway could not be set"
    updated_checks
    vm_off
  done
  unset OFFLINE
}
