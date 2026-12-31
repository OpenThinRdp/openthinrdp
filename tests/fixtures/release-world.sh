#!/bin/bash
# release-world.sh SCENARIO [ARGUMENT]: a scenario of the release suite run whole with no VM, no container and no disk.
# Every channel out of the script (the ssh of the VM and of the Raspberry Pi, docker, the screen, the web) is a fake that
# gives the right answer, and every check of the scenario is asked once more with all of them dead. Exit 0: the scenario
# passed and no check was green on a dead channel (those that were are listed). DEAD=1: dead from the start.
# What only looks at files of this machine is not asked again. REL: another copy of tests/release.
set -uo pipefail
exec </dev/null
TESTS=$(dirname "$(dirname "$(readlink -f "$0")")")
REL=${REL:-$TESTS/release}
LIB=$REL/lib
S=$(mktemp -d)
trap 'rm -rf "$S"' EXIT
for f in common vm install checks server disks update licence; do . "$LIB/$f.sh"; done
export DEAD=${DEAD:-} V=9.0.0 LAST_RELEASE=0.4.7
export PKG=$S/pkg ISO=$S/pkg/openthinrdp.iso ISOS=$S/pkg ISO_SHA=0 KEY=$S/key CACHE=$S/cache
ROOT=$S/root
VM_EXTRA=() BG=() CT=() SSH_PORT=22 GREEN=$S/green ASKED=$S/asked
export OTR_RT_WINDOWS="$S"/windows.txt

# the right answers of the far side to the words of a command
far() {
  case $1 in
    *'; echo $?') echo 1 ;; # absent: looked, and not there
    "systemctl is-system-running") echo running ;;
    "systemctl is-active openthinrdp-update") echo inactive ;;
    "cat /opt/openthinrdp/VERSION") echo "${INSTALLED:-$V}" ;;
    *"update/status") printf '%s\n' "up to date: $LAST_RELEASE" "up to date: $V (github, beta" "up to date: $V (github, 1" \
      "up to date: $V (share, 1" "up to date: 0.5.0" "invalid signature" "hash differs" SKIPPED IGNORED ;;
    *"FAILED' /var/log"*) return 1 ;;
    *"signin-key.sh status") printf '%s\n' license=yes license=no ;;
    *"vpn.sh status") printf '%s\n' "openvpn: up" "wireguard: up post-quantum" off ;;
    *"vpn.sh pubkey") echo "a2V5=" ;;
    *"remote-screen.sh start") echo TOKEN=token ;;
    *"--output=size"*) echo 8 ;;
    *"pgrep -u tester xterm") echo 4242 ;;
    "cat /boot/firmware/config.txt" | "cat /etc/X11/xorg.conf.d/30-openthinrdp-vc4.conf") echo "of the release" ;;
    *"apt-daily-upgrade.service") printf '%s\n' ActiveState=inactive ExecMainStartTimestampMonotonic=5 ;;
    *"openthinrdp-status.txt") printf '%s\n' INTERNET=yes INTERNET=no INTERNET=proxy-auth ;;
    *save-config.sh*) touch "$S/proxied" ;;
    *"'smartcard installed'"*) touch "$S/reader" ;; # scenarios/smartcard.sh: PC/SC is there from now
    *"cat /tmp/freerdp-args")
      echo /f
      [ ! -e "$S/reader" ] || echo /smartcard
      ;;
    *"squid/access.log")
      # what the proxy of scenarios/proxy.sh was asked: nothing before the device has it
      echo "0 squid started"
      [ ! -e "$S/proxied" ] ||
        printf '1 2 3 TCP_TUNNEL/200 4 CONNECT %s otr HIER_DIRECT/x -\n' openthinrdp.com:443 github.com:443 \
          rdp.example.test:3389
      ;;
  esac
}
vm_ssh() {
  [ ! -p /dev/stdin ] || cat >/dev/null
  [ -z "$DEAD" ] || return 255
  far "$*"
}
docker() {
  [ -z "$DEAD" ] || return 1
  case $1 in
    exec)
      [ "$2" != -i ] || { shift; cat >/dev/null; }
      shift 2
      far "${*: -1}$([ "$1" != pgrep ] || echo " $*")"
      ;;
    run) echo container ;;
    port) echo 127.0.0.1:3389 ;;
    wait) echo 0 ;;
    logs) echo "passed 1, failed 0" ;;
  esac
}
curl() {
  [ -z "$DEAD" ] || return 7
  case $* in *token=token*) echo "HTTP/1.1 101" ;; *token=wrong*) echo "HTTP/1.1 403" ;; esac
}
# every word a scenario looks for on the screen
vm_text() {
  [ -n "$DEAD" ] || printf '%s\n' "alongside, free space, Unattended, which disk, will be erased, No internal disk" \
    "Keyboard, Time zone, administrator account, it again, Language and keyboard, Initial configuration, Server" \
    "Remote desktop sign-in, Remote desktop not reachable, accedi, password non valida, riconnessione, spegni" \
    "$([ "${LIC-}" = no ] || echo PIN)" "non raggiungibile" \
    "badge not valid, OTR SESSION OK, session ended, administrator, reconnect, switch off, OTR WINDOWS OK, Copying"
}
# the licence of the site: no key and no list is made, the screen asks the PIN with it only
licence_keys() { :; }
licence_make_keys() { :; }
licence_web() { :; }
licence_list() { LIC=$1; }
# the picture of the screen: black
convert() { [ -n "$DEAD" ] || echo 1; }
timeout() { [ -z "$DEAD" ]; }
ssh() { :; }
sleep() { :; }
free_port() { echo 2222; }

# the VM, its disks and the servers that are not asked anything
# (with everything dead no VM starts)
vm_start() {
  [ -z "$DEAD" ] || fail "no VM"
  VM_PID=1
}
vm_running() { :; }
vm_stopped() { :; }
unattended_install() { [ -z "$DEAD" ] || fail "no VM"; }
for f in web_certificate trust_disk vm_off vm_cut vm_link vm_key vm_type vm_click_blue vm_shot ssh_drop qmp disk_access \
  disk_umount overlay github_disk \
  managed_disk github_server throwaway_key sign_index smb_share mksquashfs xorriso \
  mkfs.vfat; do
  eval "$f() { :; }"
done
# (a real wait: a scenario reads what its command in the background wrote; the made-up pids of VMs are no children)
wait() { command wait "$@" 2>/dev/null || :; }
# the attempts of a device at a version it cannot install: counted on the device
gave_up() { [ -z "$DEAD" ]; }
# the disks of a scenario: files of the right names, and large where their size is looked at
qemu-img() { truncate -s 600M "${*: -2:1}"; }
base_disk() {
  unattended_install
  BASE=$S/base.qcow2
}
device() {
  unattended_install
  DISK=$S/disk.qcow2
}
old_disk() {
  unattended_install
  DISK=$S/disk.qcow2
  touch "$DISK"
}
release_step() {
  mkdir -p "$RELEASES/download/v$1"
  cp "$PKG"/*.tar.gz "$RELEASES/download/v$1/"
  for s in "" .sig .mldsa; do cp "$PKG/LATEST.txt" "$RELEASES/download/v$1/LATEST.txt$s"; done
}
disk_mount() {
  local m=$S/mnt
  mkdir -p "$m/etc/default" "$m/etc/openthinrdp" "$m/opt/openthinrdp" "$m/rw/etc/openthinrdp" "$m/boot/grub"
  echo 'XKBLAYOUT="it"' >$m/etc/default/keyboard
  echo Europe/Rome >$m/etc/timezone
  echo 'otradmin:$y$hash' >$m/etc/shadow
  echo '/ union' >$m/persistence.conf
  echo SETUP=workgroup >$m/rw/etc/openthinrdp/openthinrdp.conf
  echo 'set timeout=5' >$m/boot/grub/grub.cfg
  echo "$V" >$m/opt/openthinrdp/VERSION
}
publish() {
  mkdir -p "$1"
  cp "$PKG"/LATEST.txt* "$PKG"/*.tar.gz "$1"/
}
other_system() { echo "another system" >"$1"; }
sfdisk() { echo "$S/disk.raw2 : start=     2048, size= 100, type=da"; }
sudo() {
  while [[ ${1-} == -* ]]; do shift; done
  case ${1##*/} in
    mount) disk_mount ;;
    umount | modprobe) ;;
    lab.sh | run.sh) [ -z "$DEAD" ] ;;
    *) "$@" ;;
  esac
}

# what only looks at files of this machine
local_look() { case $1 in test | grep | sudo | vm_running | vm_stopped | installed_here | written) true ;; *) false ;; esac; }
# again WHAT COMMAND...: asked with every channel dead, it must not be green
again() {
  local what=$1; shift
  echo "$what" >>"$ASKED"
  if (export DEAD=1; "$@") >/dev/null 2>&1; then echo "green on a dead channel: $what" >>"$GREEN"; fi
}
check() {
  local what=$1; shift
  local_look "$@" || again "$what" "$@"
  [ "$1" != version_is ] || local INSTALLED=$2
  "$@" >/dev/null 2>&1 || fail "$what"
}
waitfor() {
  shift
  local_look "$@" || again "$*" "$@"
  [ "$1" != version_is ] || local INSTALLED=$2
  "$@" >/dev/null 2>&1
}
for f in journal_clean no_failed_units wait_update; do eval "real_$(declare -f $f)"; done
journal_clean() { again journal_clean real_journal_clean; real_journal_clean; }
no_failed_units() { again no_failed_units real_no_failed_units "$@"; real_no_failed_units "$@"; }
wait_update() { again wait_update real_wait_update 0; real_wait_update "$@"; }

# the files the scenarios and their library read
mkdir -p "$PKG" "$CACHE" "$ROOT/tests" "$S/tree/debs/amd64"
mkdir -p "$S/tree/debs/arm64"
touch "$S/tree/debs/amd64/freerdp3-x11_3.0-1_amd64.deb" "$S/tree/debs/arm64/freerdp3-x11_3.0-1_arm64.deb"
touch "$ISO" "$PKG/openthinrdp-$LAST_RELEASE.iso" "$PKG/openthinrdp-0.3.15.iso"
tar -czf "$PKG/openthinrdp-update-$V.tar.gz" -C "$S/tree" ./debs
printf 'version=%s\n' "$V" >"$PKG/LATEST.txt"
cp "$PKG/LATEST.txt" "$PKG/LATEST.txt.sig"
gzip -c </dev/null >"$PKG/openthinrdp-$V-rpi-arm64.img.gz"
cp "$PKG/openthinrdp-$V-rpi-arm64.img.gz" "$PKG/openthinrdp-0.5.0-rpi-arm64.img.gz" # RPI_OLD of scenarios/arm.sh
echo "throw-away key" >"$KEY.pub"
echo "throw-away key" >"$S/key.asc" # what throwaway_key and github_server would make
echo "throw-away authority" >"$S/ca.crt"
# the files of the Raspberry Pi that scenarios/arm.sh compares with those on the board
mkdir -p "$ROOT/rootfs/opt/openthinrdp/rpi" "$ROOT/rootfs/etc/X11/xorg.conf.d"
echo "of the release" >"$ROOT/rootfs/opt/openthinrdp/rpi/config.txt"
echo "of the release" >"$ROOT/rootfs/etc/X11/xorg.conf.d/30-openthinrdp-vc4.conf"
echo "192.0.2.1 tester password" >"$OTR_RT_WINDOWS"
cat >"$ROOT/tests/rpi-qemu.sh" <<'RPI'
#!/bin/bash
case $1 in
  ssh)
    [ -z "$DEAD" ] || exit 255
    case ${*: -1} in *VERSION) echo "$V" ;; *--output=size*) echo 8 ;; esac
    ;;
  start)
    [ -z "$DEAD" ] || exit 1
    mkdir -p "$3"
    echo 1 >"$3/qemu.pid"
    echo 22 >"$3/port"
    ;;
  *) [ -z "$DEAD" ] ;;
esac
RPI
chmod +x "$ROOT/tests/rpi-qemu.sh"

run_scenario() {
  . "$REL/scenarios/$1"
  scenario "${2:-}"
}
(run_scenario "$1" "${2:-0.3.15}") >"$S/log" 2>&1
rc=$?
[ $rc = 0 ] || tail -5 "$S/log"
[ ! -s "$GREEN" ] || { cat "$GREEN"; rc=1; }
exit "$rc"
