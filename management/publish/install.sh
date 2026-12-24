#!/bin/bash
# Installer inside every update package (run by the updater, otr/updates, as root, from the unpacked package).
# Brings an installed thin client to the files of the package without interrupting a remote session: if a session is
# open, the new kiosk starts at the next sign-in or boot. Cut off at any point (power, a reset), it is run again at the
# next start by openthinrdp-update-resume.service (lib/resume.sh), with OTR_RESUME=1.
# In shell, and with nothing of the device's own programs before the files are copied: it runs on a device that may be
# old or half updated. The steps, in their order, are at the end of the file.
set -u
cd "$(dirname "$0")" || exit 1
OTR=/opt/openthinrdp
log() { echo "$(date '+%H:%M:%S') $*"; }
# progress for the screens of the device: "percent version"
prog() { echo "$1 $(cat VERSION 2>/dev/null)" >/run/openthinrdp-update-progress 2>/dev/null; }
# miss PACKAGES: written down (packages-missing): the update says DEGRADED in its status and the next checks try again
# (otr/updates/check.py)
miss() {
  local before
  before=$(cat "$OTR_LIB/packages-missing" 2>/dev/null)
  echo "${before:+$before }$*" >"$OTR_LIB/packages-missing"
  ev "software update: packages missing, the device runs without them: $*"
}

# 1) everything must be valid before anything is touched
# The versions this package updates: 0.4.3 and later. What an older one needed on the way (its migrations) is no
# longer here; such a device goes through 0.4.4 first, whose update still carries them. With a management folder the
# manager does that step. Without one (updates from GitHub) this package does it itself (otr/updates/bridge.py): it
# installs 0.4.4, and the next update check of the device, now with the code of 0.4.4, brings it to the release.
FROM_MIN=0.4.3
BRIDGE=0.4.4
# bridge_step: $BRIDGE installed, and the end of this package.
# The updater that runs this counts the attempts (3 per version, then it stops for good), writes its count before it
# starts this, and on success writes THIS release as the version installed. Neither is true here: the release is not
# installed, and a step is not an attempt to be counted. So the count is cleared in both cases, and the end is an error
# even when the step worked, which leaves the version the step wrote in place.
bridge_step() {
  local n gave_up BF=/var/lib/openthinrdp/update/bridge-fails
  # a step that keeps failing is not downloaded again at every check: after 3 failures one try a day
  n=$(cat "$BF" 2>/dev/null)
  [[ $n =~ ^[0-9]{1,4}$ ]] || n=0
  if [ "$n" -ge 3 ] && [ $(($(date +%s) - $(stat -c %Y "$BF" 2>/dev/null || echo 0))) -lt 86400 ]; then
    rm -f /var/lib/openthinrdp/update/attempts-*
    log "ERROR: $BRIDGE could not be installed $n times, next try a day after the last one"
    exit 1
  fi
  if python3 -I -c 'import sys
sys.path.insert(0, sys.argv[1])
from otr.updates.bridge import main
sys.exit(main(sys.argv[2]))' "$PWD/rootfs/opt/openthinrdp" "$BRIDGE"; then
    rm -f /var/lib/openthinrdp/update/attempts-* "$BF"
    log "$BRIDGE installed as the step before $(cat VERSION 2>/dev/null); that follows at the next check"
  else
    rm -f /var/lib/openthinrdp/update/attempts-*
    echo $((n + 1)) >"$BF"
    log "ERROR: $BRIDGE could not be installed, tried again at the next check"
    [ $((n + 1)) != 3 ] || {
      gave_up="software update $BRIDGE (the step before a newer release) failed 3 times: from now on one try a day"
      echo "$(date '+%Y-%m-%d %H:%M:%S') $gave_up" >>/var/log/openthinrdp/events.log
    }
  fi
  exit 1
}
check_version() {
  local from old
  from=$(cat $OTR/VERSION 2>/dev/null)
  # (compared by the Debian rule)
  if [ -z "$from" ] || dpkg --compare-versions "$from" lt "$FROM_MIN"; then
    old="this device has OpenThinRDP ${from:-of an unknown version}, this update needs $FROM_MIN or later"
    if [ ! -s /var/lib/openthinrdp/central-common.conf ] && [ -d rootfs/opt/openthinrdp/otr/updates ]; then
      log "$old: installing $BRIDGE first"
      bridge_step
    fi
    log "ERROR: $old: install $BRIDGE first (UPDATE_TO=$BRIDGE), then this one"
    exit 1
  fi
}
check_package() {
  local f
  for f in rootfs/opt/openthinrdp/*.sh rootfs/opt/openthinrdp/lib/*.sh; do
    bash -n "$f" || {
      log "ERROR: syntax of $f"
      exit 1
    }
  done
  visudo -cqf rootfs/etc/sudoers.d/openthinrdp || {
    log "ERROR: sudoers file not valid"
    exit 1
  }
}

# 2) from here on the device changes
# the helpers of the NEW version: the paths and events, the packages and the room on the disk, finishing after a cut
load_libraries() {
  . rootfs/opt/openthinrdp/lib/common.sh
  . rootfs/opt/openthinrdp/lib/apt.sh
  . rootfs/opt/openthinrdp/lib/resume.sh
}
# armed to run again should it be cut off (at a start that does so it is armed already)
prepare() {
  [ -n "${OTR_RESUME-}" ] || resume_arm "$PWD" rootfs || {
    log "ERROR: cannot prepare the update (disk full?), nothing changed"
    exit 1
  }
  # a package left half installed by an install cut off before
  DEBIAN_FRONTEND=noninteractive dpkg --configure -a >/dev/null 2>&1 || log "WARNING: dpkg --configure -a failed"
}
# an error before any file was replaced: nothing to finish, the next check of the updater tries again
give_up() {
  log "ERROR: $*"
  [ -n "${OTR_RESUME-}" ] || resume_disarm
  exit 1
}

# Debian packages the new version needs and that are missing (needs the Debian mirror). Those of this architecture only:
# packages.list keeps the PC-only ones (GRUB, Intel drivers) and the Raspberry Pi ones apart. Never the firmware of the
# list: which firmware a device has is up to its hardware (otr/firmware, apply_again); taken from the list, every
# update put back the firmware of hardware the device does not have (#271).
# Never the Secure Boot chain on a PC started with a legacy BIOS: its installation removed it (grub-pc boots it,
# otr/install), and every update installed it again (0.4.3). INSTALL_EFI: another /sys/firmware/efi, for the tests.
efi_only() {
  if [ -d "${INSTALL_EFI:-/sys/firmware/efi}" ]; then
    cat
  else
    grep -vxE 'shim-signed|grub-efi-amd64-signed'
  fi
}
# 0.5.0: the network moves from ifupdown and dhcpcd to networkd and resolved at the next start (otr/net/migrate.py). Not
# installed here on a device still on the old network: the setup of systemd-resolved takes resolv.conf over at once. The
# old programs stay, to go back to them
old_network() { if [ -x /usr/sbin/ifup ]; then grep -vx systemd-resolved; else cat; fi; }
# the packages of the list this device is to have
wanted() { pkg_list "$(otr_arch)" packages.list | grep -v '^firmware-' | efi_only; }
# install_missing PACKAGES: only when they fit on the disk with room to spare; otherwise at the next update
install_missing() {
  local kb
  apt_update
  kb=$(apt_need_kb install --no-install-recommends $1)
  if [ -z "$kb" ]; then
    log "WARNING: apt refuses to install the missing packages (no Debian mirror?): $1"
    miss "$1"
  elif ! disk_room "$kb"; then
    log "WARNING: missing packages not installed, $(disk_short "$kb"): $1"
    miss "$1"
  else
    log "installing missing packages: $1"
    apt_install $1 >/dev/null 2>&1 || {
      log "WARNING: some packages could not be installed: $1"
      miss "$1"
    }
  fi
}
missing_packages() {
  local missing have
  apt-mark manual ifupdown dhcpcd-base >/dev/null 2>&1 || true
  [ -f packages.list ] || return 0
  missing=$(apt_missing $(wanted | old_network) | tr '\n' ' ')
  rm -f "$OTR_LIB/packages-missing"
  [ -z "${missing// /}" ] || install_missing "$missing"
  # what the image has is never taken away by an autoremove, also when it came as a dependency of a package that goes
  # (plymouth-label, with plymouth-themes until 0.4.5)
  mapfile -t have < <(apt_present $(wanted))
  [ ${#have[@]} -eq 0 ] || apt-mark manual "${have[@]}" >/dev/null 2>&1
}
# packages the image no longer has (0.4.5: fuse3, unused; plymouth-themes, eight themes nobody sees; hsetroot, whose
# background the kiosk draws, with Ghostscript and Poppler under it): removed from the devices too, with what only they
# had brought, and only when nothing else would go with them (a site that installed a program needing one keeps it)
dropped_packages() {
  local dropped="fuse3 plymouth-themes hsetroot" why
  # 0.5.0: the kiosk is one program and draws its own windows. The one of before still needs them until its last
  # session is over
  [ -e $OTR/kiosk.sh ] || dropped="$dropped yad xprintidle xdotool"
  why=$(apt_drop $dropped) || log "kept, $why: $dropped"
}

# 3) .deb files shipped in the package (e.g. a FreeRDP build): only when newer than the installed ones.
# /etc/openthinrdp/freerdp-pinned (with the reason inside) keeps FreeRDP as it is on this device.
# debs/*.deb and debs/<architecture>/*.deb (make-update.sh -f: FreeRDP for amd64 and arm64), only those built for
# this architecture or for all.
# newer_debs: those of the package to install, in INST
newer_debs() {
  local d n v cur
  INST=()
  for d in $(pkg_debs .); do
    n=$(dpkg-deb -f "$d" Package)
    v=$(dpkg-deb -f "$d" Version)
    # (a package unpacked half way counts as not there, and is installed again)
    cur=""
    if apt_has "$n"; then cur=$(dpkg-query -W -f '${Version}' "$n"); fi
    if [[ $n == *freerdp* || $n == *winpr* ]] && [ -f /etc/openthinrdp/freerdp-pinned ]; then
      log "$n not updated: pinned ($(head -1 /etc/openthinrdp/freerdp-pinned))"
      continue
    fi
    { [ -z "$cur" ] || dpkg --compare-versions "$v" gt "$cur"; } && INST+=("$d") # ./debs/...: a path for apt
  done
}
# openthinrdp-x11-tools (xrandr, xset, xhost) takes the place of x11-xserver-utils: apt removes that one with it, and
# then what only it had brought (the C preprocessor, 0.4.5) goes as the dropped packages do
own_debs() {
  local kb i orphans why
  newer_debs
  [ ${#INST[@]} -gt 0 ] || return 0
  orphans=$(apt_orphans)
  apt_update
  # one that does not fit stops the update before any file of it is copied (the updater tries again later)
  kb=$(apt_need_kb install "${INST[@]}")
  # the provider of the TPM (PIN and badge sign-in) needs libraries of Debian: without a mirror the rest goes in
  # without it, and the next checks try again (packages-missing)
  if [ -z "$kb" ] && [[ " ${INST[*]} " == */tpm2-openssl_* ]]; then
    for i in "${!INST[@]}"; do [[ ${INST[i]} != */tpm2-openssl_* ]] || unset "INST[$i]"; done
    miss tpm2-openssl
    kb=$(apt_need_kb install "${INST[@]}")
  fi
  [ -n "$kb" ] && ! disk_room "$kb" && give_up "$(disk_short "$kb") for ${INST[*]}"
  if apt_install "${INST[@]}" >/dev/null 2>&1; then
    log "installed: ${INST[*]}"
  else
    give_up "installing ${INST[*]}"
  fi
  why=$(apt_drop_orphans "$orphans") || log "kept, $why: what ${INST[*]} left needed by nothing"
}

# 4) files: the whole rootfs of the package. The device settings (/etc/openthinrdp/openthinrdp.conf, smb.cred, keys) are
# not in the rootfs, so they are never overwritten. The folders get the modes of the package's: always 755/644 here,
# whatever the package was built with (a package built with umask 002 made /etc group-writable, and sshd refused every
# key). Every file is written whole under another name and renamed into place: a cut leaves the old file or the new one,
# never half of one. A copy that fails (disk full, read-only filesystem) ends the package with an error before VERSION
# is written: the updater then does not record the release as installed and tries again at the next check (the copy is
# safe to repeat).
must() { "$@" || {
  log "ERROR: $* failed, the update is not installed (the next check tries again)"
  exit 1
}; }
copy_tree() {
  local f PROGRAMS='./opt/openthinrdp/[^/]*'
  while IFS= read -r -d '' f; do
    f=${f#.}
    mkdir -p "/${f#/}" && chmod 755 "/${f#/}" || return 1
  done < <(cd rootfs && find . -type d -print0)
  while IFS= read -r -d '' f; do
    f=${f#./}
    cp -a --no-preserve=ownership "rootfs/$f" "/$f.otr-new" && mv -fT "/$f.otr-new" "/$f" || {
      rm -f "/$f.otr-new"
      return 1
    }
    # the programs last, after all their modules are on the disk: cut anywhere, the old program or the new one finds
    # what it imports
  done < <(
    cd rootfs && find . ! -type d ! -regex "$PROGRAMS" -print0
    sync
    find . ! -type d -regex "$PROGRAMS" -print0
  )
}
copy_files() {
  must chmod -R u=rwX,go=rX rootfs
  # the kiosk of before 0.5.0 asks root through sudo until its last session is over (openthinrdp-session.service
  # removes this)
  [ ! -e $OTR/kiosk.sh ] || must cp -a /etc/sudoers.d/openthinrdp /etc/sudoers.d/openthinrdp-before
  must copy_tree
  chmod 755 $OTR/*.sh $OTR/run
  chmod 0440 /etc/sudoers.d/openthinrdp
  # the kiosk restarted by this update is not a start of the device: it must not log its sign-in screen as the time from
  # power on (the mark of this start, made now should the update come before the first sign-in screen)
  [ -d $OTR_KRUN ] && touch $OTR_KRUN/kiosk.bootready
}

# Migrations: what the versions this package updates (FROM_MIN and later) left that this one no longer has. Each says
# the version that made it needed, and goes when FROM_MIN passes that version (docs/release-checklist.md). What the
# kiosk of before 0.5.0 still calls goes with its last session (openthinrdp-session.service).
migrations() {
  # 0.5.0: a .link file does it
  rm -f $OTR/wol.sh \
    /etc/systemd/system/openthinrdp-wol.service /etc/systemd/system/multi-user.target.wants/openthinrdp-wol.service
  # 0.5.0: in otr/, started by "run module"
  rm -f "${OTR:?}"/{apply,auto-update,central-apply,network,persist,report,schedule,secrets,settings-pin,stats}.sh
  # 0.5.0: in otr/
  rm -f "${OTR:?}"/{boot,branding,browser-install,browser-policy,firmware,install-finish,keep-session-log}.sh \
    "${OTR:?}"/{security-updates,site-stick,usb-mount,wifi-broadcom}.sh "${OTR:?}"/lib/{eap,netif,secrets}.sh \
    "${OTR:?}"/vncbridge.py
  # 0.5.0: the DNS of the tunnel is resolved's
  rm -f /usr/lib/dhcpcd/dhcpcd-hooks/90-openthinrdp-vpn
  # 0.4.5: the texts are lang/<code>.txt, the one file of each language
  rm -f $OTR/lang/*.sh
  # 0.4.5: never used, the kiosk switches off through sudo (#239)
  rm -f /etc/polkit-1/rules.d/49-openthinrdp-power.rules
  # 0.4.5: the sound of the session follows PipeWire (#282)
  rm -f /etc/alsa/conf.d/60-openthinrdp-card.conf
  # 0.4.5: their work was done by 0.4.3
  rm -f $OTR/fix-owners.sh $OTR_LIB/fix-owners-done $OTR_LIB/.initramfs-nowifi
  # 0.4.7: in otr/ since 0.5.0
  rm -f $OTR/lib/{signatures,report-status}.sh
  # 0.4.7: the kernel of trixie-backports, in the builds between 0.4.6 and 0.4.7
  rm -f /etc/apt/preferences.d/openthinrdp-kernel
  # 0.5.0: in apt-.service.d, for both services
  rm -f /etc/systemd/system/apt-daily.service.d/openthinrdp.conf
  # 0.5.0: remember.sh closed it to the kiosk (up to 0.4.x, with the password in the TPM)
  chmod 755 /etc/openthinrdp
}

# site files, when the package carries them (make-update.sh -s)
site_files() {
  local f
  [ -d site ] || return 0
  # (a PIN hash in it goes to its file of root at once, in place of the one the site had before: otr/settings/pin.py)
  [ -f site/site.conf ] && {
    must install -m644 site/site.conf /etc/openthinrdp/site.conf
    rm -f $OTR_PIN_SITE
  }
  for f in logo splash; do [ -f site/$f.png ] && must install -m644 site/$f.png $OTR/branding/$f.png; done
  # the boot splash follows by itself (otr/splash.py, at the next report): it rebuilds the initramfs
  ls site/ca/*.crt >/dev/null 2>&1 && {
    mkdir -p /etc/openthinrdp/ca
    must install -m644 site/ca/*.crt /etc/openthinrdp/ca/
  }
  for f in update-key.asc update-key-mldsa.pem authorized_keys; do
    [ ! -f site/$f ] || must install -m644 site/$f /etc/openthinrdp/$f
  done
}
# the last of the files
finish_files() {
  # the project's boot picture on its own dark card (0.3.6), for light background colours (otr/splash.py): only next to
  # the project's own splash, never next to a picture of the site
  if [ -f project-branding/splash-card.png ]; then
    if cmp -s project-branding/splash.png $OTR/branding/splash.png; then
      must install -m644 project-branding/splash-card.png $OTR/branding/splash-card.png
    else
      rm -f $OTR/branding/splash-card.png
    fi
  fi
  # a PIN hash a device of before 0.5.0 still has in its settings file goes to its file of root
  "$OTR/run" settings.pin migrate
  # the version last of the files: it says the package is installed, so it is never there before the files are (on the
  # disk, not only in memory)
  sync
  [ -f VERSION ] && must resume_put VERSION $OTR/VERSION 644
  sync
}

# 5) services, rules and settings applied again
services() {
  # the firewall (0.4.5) at once, its rules of this version: the SSH connection of the manager that may be running this
  # update stays (established), every other port is closed from now on
  systemctl reload-or-restart openthinrdp-firewall.service >/dev/null 2>&1 ||
    log "WARNING: the firewall could not be loaded"
  # what the kiosk asks root for (otrd): the program of this version from the next request on
  systemctl start openthinrdp-otrd.socket >/dev/null 2>&1 &&
    systemctl try-restart openthinrdp-otrd.service >/dev/null 2>&1 ||
    log "WARNING: the service of the kiosk (otrd) could not be started"
  systemctl start openthinrdp-report.timer openthinrdp-report.path openthinrdp-keep-log.service >/dev/null 2>&1 ||
    log "WARNING: the reporting timers or the log keeper could not be started"
  udevadm control --reload
  udevadm trigger --subsystem-match=input --action=change
}
apply_again() {
  # the firmware this hardware uses and the disk lacks (otr/firmware; never every firmware of the image, #271)
  $OTR/run firmware ||
    log "WARNING: missing firmware not installed now (see the events): the timer tries again every hour"
  # Broadcom's Wi-Fi driver for a kernel that has none yet, on a device whose card runs with it (otr/broadcom)
  $OTR/run broadcom.build new || log "WARNING: the Broadcom Wi-Fi driver could not be built now (see the events)"
  $OTR/run browser || log "WARNING: the browser policy could not be written"
  $OTR/run apply now ||
    log "WARNING: the settings were not all applied, again at the next start and report"
  # Openbox reads its settings again (openbox-rc.xml of this version)
  pgrep -xf "openbox --config-file $OTR/openbox-rc.xml" >/dev/null &&
    runuser -u kiosk -- env DISPLAY=:0 openbox --reconfigure >/dev/null 2>&1
}

log "### $(hostname), remote sessions open: $(pgrep -c xfreerdp3)"
# its lock says that an update runs: held by the updater of 0.5.0 and later, here for an older one
exec 6>>/run/openthinrdp-update-progress
flock -n 6
prog 5
check_version
check_package
load_libraries
prepare
prog 15
missing_packages
dropped_packages
prog 40
own_debs
prog 75
copy_files
migrations
site_files
finish_files
prog 88
systemctl daemon-reload
# the units as the image of this version sets them (lib/units.sh). Debian's security updates: their settings are files
# of the rootfs, taken by the daemon-reload above
. $OTR/lib/units.sh
units_set >/dev/null 2>&1 || log "WARNING: a unit of OpenThinRDP could not be enabled or masked"
# finishing at a start: the files are in place, the rest is done by the start that follows (update-resume.sh restarts)
[ -z "${OTR_RESUME-}" ] || exit 0
services
apply_again
prog 98
resume_disarm
# 6) the new kiosk: the one that runs sees this mark and ends by itself, back at the sign-in screen and with nobody
# typing. The kiosk of before 0.5.0 (kiosk.sh, gone with it) knows no mark: a unit of its own waits for its session to
# end
if [ ! -e $OTR/kiosk.sh ]; then
  touch /run/openthinrdp/new-kiosk
elif systemd-run --unit=openthinrdp-kiosk-after-session --collect "$OTR/kiosk-after-session.sh" >/dev/null 2>&1; then
  log "the new kiosk starts as soon as no session is open"
else
  log "the new kiosk comes at the next start"
fi
exit 0
