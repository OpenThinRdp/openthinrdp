#!/bin/bash
# Installer inside every update package (run by the updater, otr/updates, as root, from the unpacked package).
# Brings an installed thin client to the files of the package without interrupting a remote session: if a session is
# open, the new kiosk starts at the next sign-in or boot. Cut off at any point (power, a reset), it is run again at the
# next start by openthinrdp-update-resume.service (lib/resume.sh), with OTR_RESUME=1.
# With nothing of the device's own programs before the files are copied, those of the package instead: it runs on a
# device that may be old or half updated. The steps, in their order, are at the end of the file.
set -u
cd "$(dirname "$0")" || exit 1
OTR=/opt/openthinrdp
log() { echo "$(date '+%H:%M:%S') $*"; }
# progress for the screens of the device: "percent version"
prog() { echo "$1 $(cat VERSION 2>/dev/null)" >/run/openthinrdp-update-progress 2>/dev/null; }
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
  local n age gave_up BF=/var/lib/openthinrdp/update/bridge-fails
  # a step that keeps failing is not downloaded again at every check: after 3 failures one try a day
  n=$(cat "$BF" 2>/dev/null)
  [[ $n =~ ^[0-9]{1,4}$ ]] || n=0
  age=$(($(date +%s) - $(stat -c %Y "$BF" 2>/dev/null || echo 0))) # below 0: written while the clock was ahead
  if [ "$n" -ge 3 ] && [ $age -ge 0 ] && [ $age -lt 86400 ]; then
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
      (. rootfs/opt/openthinrdp/lib/common.sh && ev "$gave_up")
    }
  fi
  exit 1
}
check_version() {
  local from old
  from=""
  # not read is not "older than all": the step before would take the device back
  [ ! -e $OTR/VERSION ] || from=$(cat "$OTR/VERSION") || {
    log "ERROR: $OTR/VERSION cannot be read, nothing changed (the next check tries again)"
    exit 1
  }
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
# the helpers of the NEW version: the paths and events, finishing after a cut
load_libraries() {
  . rootfs/opt/openthinrdp/lib/common.sh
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
# the packages of Debian (otr/updates/packages.py of the NEW version): those the image has and this device lacks, those
# it no longer has
listed_packages() {
  rootfs/opt/openthinrdp/run updates.packages listed || log "WARNING: the packages of Debian were not all looked at"
}
# 3) the .deb files shipped in the package (FreeRDP), the newer ones only. When they cannot be installed no file was
# replaced yet: nothing to finish, the next check of the updater tries again
carried_packages() {
  rootfs/opt/openthinrdp/run updates.packages carried || {
    [ -n "${OTR_RESUME-}" ] || resume_disarm
    exit 1
  }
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
# The listings are checked to their end ("wait"): one cut short by a read error would leave files of before under the
# new VERSION.
copy_tree() {
  local f programs='./opt/openthinrdp/*'
  while IFS= read -r -d '' f; do
    f=${f#.}
    mkdir -p "/${f#/}" && chmod 755 "/${f#/}" || return 1
  done < <(cd rootfs && find . -type d -print0)
  wait $! || return 1
  # The programs and their modules (otr/) change last, when what they use of the system (units, sudoers) is on the
  # disk. A cut can still leave old and new ones side by side: the next start finishes the copy before the kiosk,
  # the report and the schedule run (openthinrdp-update-resume.service, which needs none of them).
  copy_files_of ! -path "$programs" && sync && copy_files_of -path "$programs"
}
# copy_files_of TEST...: the files of rootfs that "find" picks with TEST
copy_files_of() {
  local f
  while IFS= read -r -d '' f; do
    f=${f#./}
    cp -a --no-preserve=ownership "rootfs/$f" "/$f.otr-new" && mv -fT "/$f.otr-new" "/$f" || {
      rm -f "/$f.otr-new"
      return 1
    }
  done < <(cd rootfs && find . ! -type d "$@" -print0)
  wait $!
}
# The session open in the kiosk of before 0.5.0 has a FreeRDP that runs rdp-action.sh of before at the close key, and
# that reads the settings with the library of before (cfg): kept under a name that goes with the rest of that kiosk
keep_close_key() {
  [ -e $OTR/rdp-action.sh ] && grep -q '^cfg()' "$OTR/lib/common.sh" || return 0
  must cp -a "$OTR/lib/common.sh" "$OTR/lib/kiosk-common.sh"
  must sed -i 's|/lib/common\.sh$|/lib/kiosk-common.sh|' "$OTR/rdp-action.sh"
}
copy_files() {
  find rootfs -name __pycache__ -prune -exec rm -rf {} + # of the programs that ran from here
  must chmod -R u=rwX,go=rX rootfs
  # the kiosk of before 0.5.0 asks root through sudo until its last session is over (openthinrdp-session.service
  # removes this)
  [ ! -e $OTR/kiosk.sh ] || must cp -a /etc/sudoers.d/openthinrdp /etc/sudoers.d/openthinrdp-before
  keep_close_key
  must copy_tree
  chmod 755 "$OTR"/*.sh "$OTR/run"
  chmod 0440 /etc/sudoers.d/openthinrdp
  # the kiosk restarted by this update is not a start of the device: it must not log its sign-in screen as the time from
  # power on (the mark of this start, made now should the update come before the first sign-in screen)
  # as the kiosk, whose folder it is: a link it put there is not followed with the rights of root
  # (only a mark: a link there the kiosk cannot write is no failure of the copy)
  [ ! -d $OTR_KRUN ] || runuser -u kiosk -- touch "$OTR_KRUN/kiosk.bootready" 2>/dev/null || :
}

# Migrations: what the versions this package updates (FROM_MIN and later) left that this one no longer has. Each says
# the version that made it needed, and goes when FROM_MIN passes that version (docs/release-checklist.md). What the
# kiosk of before 0.5.0 still calls goes with its last session (openthinrdp-session.service).
migrations() {
  # 0.5.0: a .link file does it
  rm -f "$OTR/wol.sh" \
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
  rm -f "$OTR"/lang/*.sh
  # 0.4.5: never used, the kiosk switches off through sudo (#239)
  rm -f /etc/polkit-1/rules.d/49-openthinrdp-power.rules
  # 0.4.5: the sound of the session follows PipeWire (#282)
  rm -f /etc/alsa/conf.d/60-openthinrdp-card.conf
  # 0.4.5: their work was done by 0.4.3
  rm -f "$OTR/fix-owners.sh" "$OTR_LIB/fix-owners-done" "$OTR_LIB/.initramfs-nowifi"
  # 0.4.7: in otr/ since 0.5.0
  rm -f "$OTR"/lib/{signatures,report-status}.sh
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
  # (a PIN hash in it goes to its file of root at once, in place of the one the site had before: otr/settings/pin.py.
  # Its file is removed only for a site.conf without one: a PIN typed meanwhile moves the new one there)
  [ -f site/site.conf ] && {
    must install -m644 site/site.conf /etc/openthinrdp/site.conf
    grep -q '^SETTINGS_PIN_SHA256=' site/site.conf || rm -f "$OTR_PIN_SITE"
  }
  for f in logo splash; do [ -f site/$f.png ] && must install -m644 "site/$f.png" "$OTR/branding/$f.png"; done
  # the boot splash follows by itself (otr/splash.py, at the next report): it rebuilds the initramfs
  ls site/ca/*.crt >/dev/null 2>&1 && {
    mkdir -p /etc/openthinrdp/ca
    must install -m644 site/ca/*.crt /etc/openthinrdp/ca/
  }
  for f in update-key.asc update-key-mldsa.pem authorized_keys; do
    [ ! -f site/$f ] || must install -m644 "site/$f" "/etc/openthinrdp/$f"
  done
}
# the last of the files
finish_files() {
  # the project's boot picture on its own dark card (0.3.6), for light background colours (otr/splash.py): only next to
  # the project's own splash, never next to a picture of the site
  if [ -f project-branding/splash-card.png ]; then
    if cmp -s project-branding/splash.png "$OTR/branding/splash.png"; then
      must install -m644 project-branding/splash-card.png "$OTR/branding/splash-card.png"
    else
      rm -f "$OTR/branding/splash-card.png"
    fi
  fi
  # a PIN hash a device of before 0.5.0 still has in its settings file goes to its file of root
  "$OTR/run" settings.pin migrate
  # the version last of the files: it says the package is installed, so it is never there before the files are (on the
  # disk, not only in memory)
  sync
  [ -f VERSION ] && must resume_put VERSION "$OTR/VERSION" 644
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
  # (what cannot be had is in the events, and the timer tries again every hour)
  "$OTR/run" firmware || log "WARNING: the firmware of this hardware could not be looked at"
  # what the kernels Debian removed left on the disk (otr/old_kernels.py)
  "$OTR/run" old_kernels || log "WARNING: what the removed kernels left could not be removed now"
  # Broadcom's Wi-Fi driver for a kernel that has none yet, on a device whose card runs with it (otr/broadcom)
  "$OTR/run" broadcom.build new || log "WARNING: the Broadcom Wi-Fi driver could not be built now (see the events)"
  "$OTR/run" browser || log "WARNING: the browser policy could not be written"
  "$OTR/run" apply now ||
    log "WARNING: the settings were not all applied, again at the next start and report"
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
listed_packages
prog 40
carried_packages
prog 75
copy_files
# the units of this version at once: a timer of before would run a script that migrations removes (the schedule of
# 0.4.x, every minute, left a failed unit)
systemctl daemon-reload
migrations
site_files
finish_files
prog 88
systemctl daemon-reload
# the units as the image of this version sets them (lib/units.sh). Debian's security updates: their settings are files
# of the rootfs, taken by the daemon-reload above
. "$OTR/lib/units.sh"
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
