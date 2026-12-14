#!/bin/bash
# Installer inside every update package (run by auto-update.sh as root, from the unpacked package).
# Brings an installed thin client to the files of the package without interrupting a remote session:
# if a session is open, the new kiosk starts at the next sign-in or boot.
set -u
cd "$(dirname "$0")"
OTR=/opt/openthinrdp
log(){ echo "$(date '+%H:%M:%S') $*"; }
log "### $(hostname), remote sessions open: $(pgrep -c xfreerdp3)"
# progress for the screens of the device (ui.py): "percent version"
prog(){ echo "$1 $(cat VERSION 2>/dev/null)" > /run/openthinrdp-update-progress 2>/dev/null; }
prog 5

# 1) everything must be valid before anything is touched
for f in rootfs/opt/openthinrdp/*.sh rootfs/opt/openthinrdp/lib/*.sh; do
  bash -n "$f" || { log "ERROR: syntax of $f"; exit 1; }
done
visudo -cqf rootfs/etc/sudoers.d/openthinrdp || { log "ERROR: sudoers file not valid"; exit 1; }
# the helpers of the NEW version (package list and .deb files by architecture, room on the disk)
. rootfs/opt/openthinrdp/lib/common.sh
. rootfs/opt/openthinrdp/lib/apt.sh
ARCH=$(otr_arch)
# the keyboard of the device before the update, from the files still installed (4c)
KB_BEFORE=$(cfg KEYBOARD)

prog 15
# 2) Debian packages the new version needs and that are missing (needs the Debian mirror). Those of this
# architecture only: packages.list keeps the PC-only ones (GRUB, Intel drivers) and the Raspberry Pi ones apart.
# Never the firmware of the list: which firmware a device has is up to its hardware (firmware.sh, step 5); taken
# from the list, every update put back the firmware of hardware the device does not have (#271).
# Never the Secure Boot chain on a PC started with a legacy BIOS: its installation removed it (grub-pc boots it, the
# preseed's late_command), and every update installed it again (0.4.3). Only when they fit on the disk with room to
# spare (lib/apt.sh); otherwise at the next update. INSTALL_EFI: another /sys/firmware/efi, for the tests.
efi_only(){ if [ -d "${INSTALL_EFI:-/sys/firmware/efi}" ]; then cat; else grep -vxE 'shim-signed|grub-efi-amd64-signed'; fi; }
if [ -f packages.list ]; then
  MISSING=$(pkg_list "$ARCH" packages.list | grep -v '^firmware-' | efi_only | while read -r p; do dpkg -s "$p" >/dev/null 2>&1 || echo "$p"; done | tr '\n' ' ')
  if [ -n "${MISSING// /}" ]; then
    apt_update
    KB=$(apt_need_kb install --no-install-recommends $MISSING)
    if [ -z "$KB" ]; then log "WARNING: apt refuses to install the missing packages (no Debian mirror?): $MISSING"
    elif ! disk_room "$KB"; then log "WARNING: missing packages not installed, $(disk_short "$KB"): $MISSING"
    else
      log "installing missing packages: $MISSING"
      apt_install $MISSING >/dev/null 2>&1 || log "WARNING: some packages could not be installed: $MISSING"
    fi
  fi
  # what the image has is never taken away by an autoremove, also when it came as a dependency of a package that goes
  # (plymouth-label, with plymouth-themes until 0.4.5)
  apt-mark manual $(pkg_list "$ARCH" packages.list | grep -v '^firmware-' | efi_only | while read -r p; do dpkg -s "$p" >/dev/null 2>&1 && echo "$p"; done) >/dev/null 2>&1
fi
# packages the image no longer has (0.4.5: fuse3, unused; plymouth-themes, eight themes nobody sees): removed from the
# devices too, and only when nothing else would go with them (a site that installed a program needing one keeps it)
DROPPED="fuse3 plymouth-themes"
r=$(apt_purge_only '' $DROPPED) || log "kept, $r: $DROPPED"

prog 40
# 3) .deb files shipped in the package (e.g. a FreeRDP build): only when newer than the installed ones.
# /etc/openthinrdp/freerdp-pinned (with the reason inside) keeps FreeRDP as it is on this device.
# debs/*.deb and debs/<architecture>/*.deb (make-update.sh -f: FreeRDP for amd64 and arm64), only those built for
# this architecture or for all.
DEBS=$(pkg_debs .)
if [ -n "$DEBS" ]; then
  INST=()
  for d in $DEBS; do
    n=$(dpkg-deb -f "$d" Package); v=$(dpkg-deb -f "$d" Version); cur=$(dpkg-query -W -f '${Version}' "$n" 2>/dev/null)
    if [[ $n == *freerdp* || $n == *winpr* ]] && [ -f /etc/openthinrdp/freerdp-pinned ]; then
      log "$n not updated: pinned ($(head -1 /etc/openthinrdp/freerdp-pinned))"; continue
    fi
    { [ -z "$cur" ] || dpkg --compare-versions "$v" gt "$cur"; } && INST+=("$d")   # ./debs/...: a path for apt
  done
  if [ ${#INST[@]} -gt 0 ]; then
    apt_update
    # one that does not fit stops the update before any file of it is copied (auto-update.sh tries again later)
    KB=$(apt_need_kb install "${INST[@]}")
    [ -n "$KB" ] && ! disk_room "$KB" && { log "ERROR: $(disk_short "$KB") for ${INST[*]}"; exit 1; }
    if apt_install "${INST[@]}" >/dev/null 2>&1; then log "installed: ${INST[*]}"
    else log "ERROR: installing ${INST[*]}"; exit 1; fi
  fi
fi

prog 75
# 4) files: the whole rootfs of the package. The device settings (/etc/openthinrdp/openthinrdp.conf,
# smb.cred, keys) are not in the rootfs, so they are never overwritten.
# cp -a also gives /, /etc, /opt... the modes of the package's folders: always 755/644 here, whatever the package
# was built with. This also repairs a device that got the 0.1.1 package built with umask 002 (/etc group-writable:
# sshd refused every key).
chmod -R u=rwX,go=rX rootfs
cp -a --no-preserve=ownership rootfs/. /
chmod 755 $OTR/*.sh; chmod 0440 /etc/sudoers.d/openthinrdp
# files of the system owned by the kiosk account (some ISOs, built from a copied cache): back to root (0.3.11)
bash $OTR/fix-owners.sh || log "fix-owners.sh failed (code $?)"
# the directory of the files the kiosk writes for root (0.4.0): made at boot, made here too for the session that
# restarts after this update without a new boot
bash -c ". /opt/openthinrdp/lib/common.sh; otr_krun" || log "the directory of the kiosk could not be made"
# the sign-in screen of this start was already there (an update installs on a device in use): the kiosk that restarts
# must not count its own start as the time from power on to sign-in (from 0.3.x, whose kiosk kept that mark in /tmp,
# a device logged "ready 110 s after power on" for the restart of the update, 0.4.3)
[ -d /run/openthinrdp/kiosk ] && touch /run/openthinrdp/kiosk/kiosk.bootready
# files of older versions that were renamed or dropped
rm -f /etc/udev/rules.d/60-openthinrdp-link-up.rules   # 0.1.8: 90-openthinrdp-net.rules
rm -f $OTR/lang/*.sh   # the texts are lang/<code>.txt now, the one file of each language
rm -f /etc/polkit-1/rules.d/49-openthinrdp-power.rules   # 0.4.5: never used, the kiosk switches off through sudo (#239)
# 0.4.3: the screen of the kiosk is a service (openthinrdp-session.service, enabled in step 5), no longer the automatic
# login on tty1 with ~/.bash_profile, ~/.xinitrc, openbox-session and our /etc/xdg/openbox/autostart, which ran with
# dash (#270). That autostart goes now (ours only: one without the kiosk in it is Debian's), and the files of the
# old start in the home folder: as the kiosk account (root never follows a path the account could point elsewhere).
# The session running now has them read already
grep -qs '/opt/openthinrdp/kiosk.sh' /etc/xdg/openbox/autostart && rm -f /etc/xdg/openbox/autostart
runuser -u "$OTR_KIOSK_USER" -- bash -c 'cd && rm -f .xinitrc .config/openbox/rc.xml && { ! grep -qs startx .bash_profile || rm -f .bash_profile; }' 2>/dev/null
[ -f VERSION ] && cp VERSION $OTR/VERSION
# pictures of the project (logo, boot splash): a device still showing an OLDER project picture gets the current
# one. Only a file that is exactly a known project picture is replaced, so the pictures of your own image stay.
# When image/branding changes, add the sha256 of the pictures being replaced here.
PROJECT_PICTURES="f74ab1f03903e282fe309fcde20b72d74980f53317f5346cd330a550703641db db53949e775da810e22110aaea8c70f927da77d8bd43b5fcbe09a49bc8590366
  c0164681359bdf3bc6c2ca16c42fb633232b467725be9acc082dd287f269dcd0 502303aede93b009d1dd7dfb294478de11da555a7bf8817d0c2d53ea43f05270"
for f in logo splash; do
  [ -f project-branding/$f.png ] && [ -f $OTR/branding/$f.png ] || continue
  h=$(sha256sum < $OTR/branding/$f.png | cut -c1-64)
  if [[ " $(echo $PROJECT_PICTURES) " == *" $h "* ]] && ! cmp -s project-branding/$f.png $OTR/branding/$f.png; then
    install -m644 project-branding/$f.png $OTR/branding/$f.png; log "$f.png: the current picture of the project"
  fi
done
# site files, when the package carries them (make-update.sh -s)
if [ -d site ]; then
  [ -f site/site.conf ] && install -m644 site/site.conf /etc/openthinrdp/site.conf
  for f in logo splash; do [ -f site/$f.png ] && install -m644 site/$f.png $OTR/branding/$f.png; done
  # the boot splash follows by itself (branding.sh splash, at the next report): it rebuilds the initramfs
  ls site/ca/*.crt >/dev/null 2>&1 && { mkdir -p /etc/openthinrdp/ca; install -m644 site/ca/*.crt /etc/openthinrdp/ca/; }
  [ -f site/update-key.asc ] && install -m644 site/update-key.asc /etc/openthinrdp/update-key.asc
  [ -f site/update-key-mldsa.pem ] && install -m644 site/update-key-mldsa.pem /etc/openthinrdp/update-key-mldsa.pem
  [ -f site/authorized_keys ] && install -m644 site/authorized_keys /etc/openthinrdp/authorized_keys
fi
# 4b) the keyboard in the site file of the downloadable ISO (#269): it fixed KEYBOARD=us for every device, so the
# keyboard never followed the language. Only that file (its own words at the top, no broker in it) and only that
# line. The same for its LANGUAGE=en (0.4.3): set there, a new device never asked its language at the first start.
# English stays the default (defaults.conf), so a device already set up sees no change.
SF=/etc/openthinrdp/site.conf
if [ -f $SF ] && grep -q "^# The downloadable ISO is built with this file as it is" $SF && ! grep -q "^BROKER=" $SF; then
  grep -qx "KEYBOARD=us" $SF && sed -i 's/^KEYBOARD=us$/#KEYBOARD=us/' $SF && log "site.conf of the downloadable ISO: the keyboard follows the language now"
  grep -qx "LANGUAGE=en" $SF && sed -i 's/^LANGUAGE=en$/#LANGUAGE=en/' $SF && log "site.conf of the downloadable ISO: a new device asks its language now"
fi
# 4c) a device already in use keeps the keyboard it had (0.4.3): KEYBOARD=us was inherited (4b, and defaults.conf
# before 0.4.3), so a us chosen on the device was never stored, and an Italian or German device typing with us
# (passwords too) would get its language's layout now. Only a new device (no broker, nothing set up) follows the
# language; a keyboard in the device's own file is its choice and stays as it is.
KB_NOW=$(otr_keyboard)
if [[ $KB_BEFORE =~ ^[a-z][a-z0-9_-]{1,15}$ ]] && [ "$KB_NOW" != "$KB_BEFORE" ] && [ -f "$OTR_CONF" ] && ! grep -q "^KEYBOARD=" "$OTR_CONF" && ! region_open; then
  [ -s "$OTR_CONF" ] && [ -n "$(tail -c1 "$OTR_CONF")" ] && echo >> "$OTR_CONF"
  echo "KEYBOARD=$KB_BEFORE" >> "$OTR_CONF" && log "keyboard kept: $KB_BEFORE (the language's would be $KB_NOW)"
fi
# the project's boot picture on its own dark card (0.3.6), for light background colours (otr_splash): only next to
# the project's own splash, never next to a picture of the site
if [ -f project-branding/splash-card.png ]; then
  if cmp -s project-branding/splash.png $OTR/branding/splash.png; then install -m644 project-branding/splash-card.png $OTR/branding/splash-card.png
  else rm -f $OTR/branding/splash-card.png; fi
fi

prog 88
# 5) services, rules and settings applied again
systemctl daemon-reload
# the units as the image of this version sets them (lib/units.sh): the screen of the kiosk from the next start of X on
# (0.4.3); the automatic login on tty1 not at the next boot, but still there for the X session running now until step
# 6 or kiosk-after-session.sh moves it (otr_session_restart). Debian's security updates: their settings are files of
# the rootfs since 0.4.5 (security-updates.sh), taken by the daemon-reload above
. $OTR/lib/units.sh; units_set >/dev/null 2>&1 || log "WARNING: a unit of OpenThinRDP could not be enabled or masked"
systemctl start openthinrdp-report.timer openthinrdp-report.path openthinrdp-schedule.timer openthinrdp-keep-log.service >/dev/null 2>&1
udevadm control --reload; udevadm trigger --subsystem-match=input --action=change
# the firmware this hardware uses and the disk lacks (0.4.3). It replaces the repair of 0.4.2 for the devices
# installed from the 0.4.1 ISO (#266), which put back every firmware of the image: also the one of hardware the
# device does not have, and the one an administrator had removed by hand (#271). The removal of the firmware of
# other hardware, once, is up to openthinrdp-firmware.timer, from the next start
$OTR/firmware.sh missing || log "WARNING: missing firmware not installed now (see the events): the timer tries again every hour"
$OTR/browser-policy.sh
$OTR/apply.sh now
# the live system on a stick written with an older image: the settings partition from this update on (persist.sh)
otr_installed || $OTR/persist.sh
# Openbox reads its settings again: only the one the kiosk starts with ours (0.4.3). The Openbox of a session of an
# older version read ~/.config/openbox/rc.xml, gone with this update (step 4): told to read it again it would take
# Debian's own settings, menu and shortcuts included, until the switch
pgrep -xf "openbox --config-file $OTR/openbox-rc.xml" >/dev/null && runuser -u kiosk -- env DISPLAY=:0 openbox --reconfigure >/dev/null 2>&1

prog 98
# 6) the new kiosk: at once if nobody is connected (restart of the X session, synchronous: started in the
# background inside the update unit it would be killed when the unit ends), otherwise as soon as the open session
# is over (kiosk-after-session.sh, in a unit of its own) or at the next start
# the Shut down button was pressed during the install: no restart (it would kill the kiosk that waits to switch off)
# (the kiosk running now is the one before the update: 0.4.0 and later write in /run/openthinrdp/kiosk, older ones in /tmp)
if [ -f /run/openthinrdp/kiosk/openthinrdp-poweroff-pending ] || [ -f /tmp/openthinrdp-poweroff-pending ]; then log "power off requested during the install: auto-update.sh switches off"
elif pgrep -x xfreerdp3 >/dev/null; then
  if systemd-run --unit=openthinrdp-kiosk-after-session --collect "$OTR/kiosk-after-session.sh" >/dev/null 2>&1; then
    log "remote session open: new kiosk when it is over"
  else log "remote session open: new kiosk at the next start"; fi
else log "restarting the X session with the new kiosk"; sleep 1; otr_session_restart; fi
exit 0
