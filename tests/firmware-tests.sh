# Firmware of the device's own hardware (firmware.sh, lib/apt.sh). Sourced by run-tests.sh (ok, $OTR).
# Real packages: small firmware-* packages built here with dpkg-deb, a local apt archive for the ones to install
# again; the kernel side (modinfo, journalctl) is faked.
FWT=$(mktemp -d); chmod 755 $FWT; mkdir -p $FWT/bin $FWT/repo   # 755: apt reads the archive as its own user
fwpkg(){ # NAME VERSION FILE...: a firmware package with these files under /usr/lib/firmware
  local n=$1 v=$2 d=$FWT/build/$1 f; shift 2; rm -rf "$d"; mkdir -p "$d/DEBIAN"
  for f in "$@"; do mkdir -p "$d/usr/lib/firmware/$(dirname "$f")"; echo "$n $f" > "$d/usr/lib/firmware/$f"; done
  printf 'Package: %s\nVersion: %s\nArchitecture: all\nInstalled-Size: 64\nMaintainer: t <t@t>\nDescription: test firmware\n' "$n" "$v" > "$d/DEBIAN/control"
  dpkg-deb -b -Zgzip "$d" "$FWT/repo/${n}_${v}_all.deb" >/dev/null; }
fwpkg firmware-aaa 1 aaa/a.bin "aaa/with space.bin"
fwpkg firmware-bbb 1 bbb/b1.bin bbb/b2.bin
fwpkg firmware-ccc 1 ccc/c.bin
fwpkg firmware-ddd 1 ddd/d.bin
fwpkg firmware-keepme 1 keep/k.bin
fwpkg firmware-sof-signed 1 intel/sof/sof-tgl.ri
dpkg -i $FWT/repo/*.deb >/dev/null 2>&1
# the local archive apt installs from again (a flat one, trusted: the test signs nothing)
( cd $FWT/repo && for d in *.deb; do dpkg-deb -f "$d"; printf 'Filename: ./%s\nSize: %s\nSHA256: %s\n\n' "$d" "$(stat -c %s "$d")" "$(sha256sum < "$d" | cut -c1-64)"; done > Packages )
echo "deb [trusted=yes] file:$FWT/repo ./" > /etc/apt/sources.list.d/fwtest.list
# the kernel of this "device": two drivers declaring firmware (one with a pattern), one SOF audio driver that declares
# nothing (FW_RULES), nouveau whose GSP package (FW_RULES) no archive of the test has, and a file looked for at the
# start and not found
printf 'drv_a 16384 0 - Live 0x0\ndrv_b 16384 0 - Live 0x0\nsnd_sof_pci_intel_tgl 16384 0 - Live 0x0\nnouveau 16384 0 - Live 0x0\nplain 16384 0 - Live 0x0\n' > $FWT/modules
cat > $FWT/bin/modinfo <<'EOF'
#!/bin/bash
# modinfo [-k VERSION] -F firmware MODULE...
[ "$1" = -k ] && { [ "$2" = 6.12.0-otrtest ] || exit 1; shift 2; }
[ "$1" = -F ] && [ "$2" = firmware ] || exit 1
shift 2; for m in "$@"; do case $m in drv_a) echo aaa/a.bin ;; drv_b) echo 'bbb/b*.bin' ;; drv_dep) echo ccc/c.bin ;; esac; done
EOF
# modprobe -S VERSION -R ALIAS | --show-depends MODULE: the kernel of the installed system, as udev would resolve
cat > $FWT/bin/modprobe <<'EOF'
#!/bin/bash
[ "$1" = -S ] && [ "$2" = 6.12.0-otrtest ] || exit 1
case "$3 $4" in
  "-R pci:v0000AAAAd00000001sv*") echo drv_a ;;
  "-R usb:v0000BBBBp0002d*") echo drv_b ;;
  "-R pci:v0000EEEEd00000001sv*") echo plain ;;
  "--show-depends drv_b") echo "insmod /lib/modules/6.12.0-otrtest/kernel/drv-dep.ko.xz"; echo "insmod /lib/modules/6.12.0-otrtest/kernel/drv_b.ko.xz" ;;
  "--show-depends "*) echo "insmod /lib/modules/6.12.0-otrtest/kernel/$4.ko.xz" ;;
  *) exit 1 ;;
esac
EOF
cat > $FWT/bin/journalctl <<'EOF'
#!/bin/bash
echo "r8169 0000:01:00.0: Direct firmware load for ccc/c.bin failed with error -2"
echo "some line without firmware"
EOF
chmod +x $FWT/bin/*
fw(){ PATH=$FWT/bin:$PATH FW_MODULES=$FWT/modules FW_KEEP="firmware-keepme" FW_APT_HISTORY=$FWT/hist bash $OTR/firmware.sh "$@"; }
mkdir -p $FWT/hist; rm -f /var/lib/openthinrdp/firmware*

fw map
ok "firmware map: file and package, tab between, a file name with a space whole" 'grep -qxF "aaa/with space.bin	firmware-aaa" /var/lib/openthinrdp/firmware.map &&
  grep -qxF "bbb/b2.bin	firmware-bbb" /var/lib/openthinrdp/firmware.map && ! grep -q "	firmware-aaa$" <(grep -v "^aaa/" /var/lib/openthinrdp/firmware.map)'
ok "firmware needed: declared by the drivers (a pattern too), looked for by the kernel, by rule; not the others" '[ "$(fw needed | tr "\n" " ")" = "firmware-aaa firmware-bbb firmware-ccc firmware-nvidia-gsp firmware-sof-signed " ]'

# nothing happens on the live system (no GRUB on the disk)
fw check; ok "firmware: nothing removed on the live system" 'dpkg -s firmware-ddd >/dev/null 2>&1 && [ ! -f /var/lib/openthinrdp/firmware-trimmed ]'

# an installed PC: the hourly check only adds what is missing, it never removes (what is on the disk was chosen at
# the installation)
mkdir -p /etc/default /boot/grub; [ -f /etc/default/grub ] || { touch /etc/default/grub; FWGRUB=1; }
: > $OTR_EVENTS
fw check
ok "firmware check: nothing removed on an installed PC, also the firmware of other hardware" 'dpkg -s firmware-aaa firmware-bbb firmware-ccc firmware-ddd firmware-keepme firmware-sof-signed >/dev/null 2>&1 &&
  ! grep -q "firmware: only what" $OTR_EVENTS && ! grep -q "fw_trim" $OTR/firmware.sh'
dpkg --purge firmware-ddd >/dev/null 2>&1; fw check
ok "firmware map: still knows the files of a package removed (dpkg forgets them)" 'grep -qxF "ddd/d.bin	firmware-ddd" /var/lib/openthinrdp/firmware.map'
dpkg -i $FWT/repo/firmware-ddd_1_all.deb >/dev/null 2>&1

# missing: one removed by the installer (no Requested-By: comes back), one removed by hand (stays away)
dpkg --purge firmware-ccc firmware-aaa >/dev/null 2>&1
printf 'Start-Date: 2026-12-01\nCommandline: apt-get --yes purge firmware-ccc\nPurge: firmware-ccc:amd64 (1)\nEnd-Date: 2026-12-01\n\nStart-Date: 2026-12-02\nCommandline: apt purge firmware-aaa\nRequested-By: otradmin (1000)\nPurge: firmware-aaa:amd64 (1)\nEnd-Date: 2026-12-02\n' > $FWT/hist/history.log
rm -f /var/lib/openthinrdp/.apt-updated /run/openthinrdp-firmware-said; : > $OTR_EVENTS
fw check
ok "firmware missing: what the hardware uses comes back from the mirror" 'dpkg -s firmware-ccc >/dev/null 2>&1 && grep -q "firmware: installed for this hardware: firmware-ccc (in use from the next start)" $OTR_EVENTS'
ok "firmware missing: what was removed by hand stays away, said once" '! dpkg -s firmware-aaa >/dev/null 2>&1 && grep -qx firmware-aaa /var/lib/openthinrdp/firmware-by-hand && grep -q "removed by hand, not installed again: firmware-aaa" $OTR_EVENTS'
fw check
ok "firmware missing: the same thing said once per start" '[ $(grep -c "removed by hand" $OTR_EVENTS) = 1 ]'
ok "firmware missing: a package no archive has is named, the others still installed" 'grep -q "firmware: not in the Debian mirror: firmware-nvidia-gsp" $OTR_EVENTS'
# installed again by hand: no longer "removed by hand", even when the history rotates away
printf 'Start-Date: 2026-12-03\nRequested-By: otradmin (1000)\nInstall: firmware-aaa:amd64 (1)\nEnd-Date: 2026-12-03\n' | gzip > $FWT/hist/history.log.1.gz
mv $FWT/hist/history.log $FWT/hist/history.log.2; gzip $FWT/hist/history.log.2
printf 'Start-Date: 2026-12-04\nCommandline: apt list\nEnd-Date: 2026-12-04\n' > $FWT/hist/history.log
dpkg -i $FWT/repo/firmware-aaa_1_all.deb >/dev/null 2>&1; fw check
ok "firmware by hand: installed again by hand later, it is no longer kept away" '! grep -qx firmware-aaa /var/lib/openthinrdp/firmware-by-hand'
rm -f $FWT/hist/history.log*; fw check
ok "firmware by hand: the record outlives the apt history" '! grep -qx firmware-aaa /var/lib/openthinrdp/firmware-by-hand'

# no room on the disk: nothing installed, said why
dpkg --purge firmware-ccc >/dev/null 2>&1; rm -f /run/openthinrdp-firmware-said; : > $OTR_EVENTS
OTR_DISK_RESERVE_MB=100000000 fw check
ok "firmware missing: not enough room, nothing installed and the reason said" '! dpkg -s firmware-ccc >/dev/null 2>&1 && grep -q "firmware: missing: firmware-ccc, not enough room on the disk: [0-9]* MB free, [0-9]* MB needed" $OTR_EVENTS'

# lib/apt.sh
( . $OTR/lib/apt.sh; k=$(apt_need_kb install firmware-ccc); [ -n "$k" ] && [ "$k" -ge 64 ] ) ; ok "apt_need_kb: the size of an install, from the simulation and the index" '[ $? = 0 ]'
# --assume-no installed a package when apt had nothing to ask: measuring must never install
ok "apt_need_kb: nothing installed by measuring" '! dpkg -s firmware-ccc >/dev/null 2>&1'
( . $OTR/lib/apt.sh; [ "$(apt_need_kb install firmware-keepme)" = 0 ] ); ok "apt_need_kb: 0 when already installed" '[ $? = 0 ]'
( . $OTR/lib/apt.sh; [ -z "$(apt_need_kb install no-such-package-xyz)" ] ); ok "apt_need_kb: nothing when apt refuses" '[ $? = 0 ]'
( . $OTR/lib/apt.sh; disk_room 1 && ! disk_room 999999999999 && [[ $(disk_short 2048) =~ ^not\ enough\ room\ on\ the\ disk:\ [0-9]+\ MB\ free,\ 152\ MB\ needed$ ]] ); ok "disk_room and disk_short" '[ $? = 0 ]'

# an update installs no firmware from the package list (the hardware decides) and asks firmware.sh for what is missing
ok "install.sh: no firmware from packages.list, the missing firmware through firmware.sh" 'grep -q "grep -v .\^firmware-" /src/management/publish/install.sh &&
  grep -q "firmware.sh check" /src/management/publish/install.sh && ! grep -q "Purge: " /src/management/publish/install.sh'
ok "firmware: its timer enabled by the image and by an update" 'grep -q "openthinrdp-firmware.timer" $OTR/lib/units.sh && grep -q "^OnBootSec=5min" /src/rootfs/etc/systemd/system/openthinrdp-firmware.timer'

# --- the end of the installation (preseed late_command): the disk got filesystem.squashfs only, so dpkg has every
# firmware package and the disk none of their files; firmware.sh install takes from firmware.squashfs (here a folder)
# what the hardware present uses. The devices from a fake /sys, resolved by the kernel of the installed system
dpkg -i $FWT/repo/*.deb >/dev/null 2>&1
mkdir -p $FWT/fwsq $FWT/sys/devices/pci0000:00/0000:00:02.0 $FWT/sys/devices/usb1/1-1 $FWT/sys/devices/platform/x
printf 'pci:v0000AAAAd00000001sv*\n' > $FWT/sys/devices/pci0000:00/0000:00:02.0/modalias
printf 'usb:v0000BBBBp0002d*\n' > $FWT/sys/devices/usb1/1-1/modalias
printf 'platform:nothing-for-it\n' > $FWT/sys/devices/platform/x/modalias
( cd / && tar -cf - usr/lib/firmware/aaa usr/lib/firmware/bbb usr/lib/firmware/ccc usr/lib/firmware/ddd usr/lib/firmware/keep usr/lib/firmware/intel ) | tar -C $FWT/fwsq -xf -
rm -rf /usr/lib/firmware/aaa /usr/lib/firmware/bbb /usr/lib/firmware/ccc /usr/lib/firmware/ddd /usr/lib/firmware/keep /usr/lib/firmware/intel/sof
[ -d /lib/modules/6.12.0-otrtest ] || { mkdir -p /lib/modules/6.12.0-otrtest; FWKV=1; }
rm -f /var/lib/openthinrdp/firmware-trimmed; : > $OTR_EVENTS
FW_SYS=$FWT/sys fw install $FWT/fwsq
ok "install: the firmware of the devices present (and of what their drivers need) copied, FW_KEEP too" '[ -f "/usr/lib/firmware/aaa/with space.bin" ] && [ -f /usr/lib/firmware/bbb/b2.bin ] &&
  [ -f /usr/lib/firmware/ccc/c.bin ] && [ -f /usr/lib/firmware/keep/k.bin ] && dpkg -s firmware-aaa firmware-bbb firmware-ccc firmware-keepme >/dev/null 2>&1'
ok "install: the others left out of the disk and of dpkg" '[ ! -e /usr/lib/firmware/ddd/d.bin ] && [ ! -e /usr/lib/firmware/intel/sof/sof-tgl.ri ] && ! dpkg -s firmware-ddd >/dev/null 2>&1 && ! dpkg -s firmware-sof-signed >/dev/null 2>&1'
ok "install: recorded (no trim again at the first start) and said" 'grep -qx "at the installation" /var/lib/openthinrdp/firmware-trimmed && grep -q "firmware: installed for this hardware: .*firmware-ccc.*; left out: .*firmware-ddd" $OTR_EVENTS'
# a virtual machine: devices seen, their drivers use no firmware at all; only FW_KEEP
dpkg -i $FWT/repo/*.deb >/dev/null 2>&1; rm -rf /usr/lib/firmware/aaa /usr/lib/firmware/bbb /usr/lib/firmware/ccc /usr/lib/firmware/ddd /usr/lib/firmware/keep /usr/lib/firmware/intel/sof
mkdir -p $FWT/vmsys/devices/pci0000:00/0000:00:03.0; printf 'pci:v0000EEEEd00000001sv*\n' > $FWT/vmsys/devices/pci0000:00/0000:00:03.0/modalias
: > $OTR_EVENTS; FW_SYS=$FWT/vmsys fw install $FWT/fwsq
ok "install: a virtual machine (drivers found, none using firmware) keeps FW_KEEP only" '[ -f /usr/lib/firmware/keep/k.bin ] && [ ! -e /usr/lib/firmware/aaa/a.bin ] &&
  [ ! -e /usr/lib/firmware/ddd/d.bin ] && dpkg -s firmware-keepme >/dev/null 2>&1 && ! dpkg -s firmware-aaa >/dev/null 2>&1 && ! dpkg -s firmware-sof-signed >/dev/null 2>&1 &&
  grep -q "firmware: installed for this hardware: firmware-keepme; left out: " $OTR_EVENTS && ! grep -q "could not be told" $OTR_EVENTS'
# no device seen (no /sys): nothing can be told, so everything is copied
dpkg -i $FWT/repo/*.deb >/dev/null 2>&1; rm -rf /usr/lib/firmware/ddd /usr/lib/firmware/aaa; mkdir -p $FWT/nosys
FW_SYS=$FWT/nosys fw install $FWT/fwsq
ok "install: hardware not told, every firmware copied, nothing removed" '[ -f /usr/lib/firmware/ddd/d.bin ] && [ -f /usr/lib/firmware/aaa/a.bin ] &&
  dpkg -s firmware-ddd firmware-sof-signed >/dev/null 2>&1 && grep -q "the hardware could not be told at the installation" $OTR_EVENTS'
ok "install: without the firmware squashfs it says so and stops" '! fw install $FWT/nothing-here >/dev/null 2>&1'
[ -n "${FWKV:-}" ] && rm -rf /lib/modules/6.12.0-otrtest
ok "the ISO: the firmware in a squashfs of its own, the installer copies the rest; the end of the installation takes what the hardware uses" 'grep -q "^bash \$B/image/lb/live-build.sh$" /src/image/lb/inside.sh &&
  grep -q "^lb chroot$" /src/image/lb/inside.sh &&grep -q "config/rootfs/excludes" /src/image/lb/inside.sh && grep -q "live/firmware.squashfs" /src/image/lb/inside.sh &&
  grep -q "mount -t squashfs -o loop,ro /cdrom/live/firmware.squashfs /target/mnt/otr-firmware && FW=/mnt/otr-firmware" /src/image/lb/preseed.cfg.in &&
  grep -q "firmware.sh\" install \"\$FW\"" /src/rootfs/opt/openthinrdp/install-finish.sh && ! grep -q "^lb build$" /src/image/lb/inside.sh'

# the parts installed at their first use (need.sh) measured as every install: a part that does not fit is not
# installed, and the events say why; one that fits is. A package "openvpn" of the local archive stands for Debian's
fwpkg openvpn 99 otr-need/openvpn.bin
( cd $FWT/repo && for d in *.deb; do dpkg-deb -f "$d"; printf 'Filename: ./%s\nSize: %s\nSHA256: %s\n\n' "$d" "$(stat -c %s "$d")" "$(sha256sum < "$d" | cut -c1-64)"; done > Packages )
# the real name openvpn is the one need.sh is asked for: its state before the test is kept and put back after it
OVPN_WAS=$(dpkg-query -W -f "\${Version}" openvpn 2>/dev/null)
apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null 2>&1; dpkg --purge openvpn >/dev/null 2>&1; : > $OTR_EVENTS
OTR_DISK_RESERVE_MB=100000000 $OTR/need.sh openvpn >/dev/null 2>&1; rc=$?
ok "need.sh: a part that does not fit on the disk is not installed, the reason in the events" '[ $rc = 1 ] && ! dpkg -s openvpn >/dev/null 2>&1 &&
  grep -q "openvpn could not be installed: not enough room on the disk: [0-9]* MB free, [0-9]* MB needed" $OTR_EVENTS && grep -qx "openvpn: failed" /run/openthinrdp-need-openvpn'
$OTR/need.sh openvpn >/dev/null 2>&1; rc=$?
ok "need.sh: a part that fits is installed, the downloads emptied" '[ $rc = 0 ] && dpkg -s openvpn >/dev/null 2>&1 && grep -q "openvpn installed" $OTR_EVENTS &&
  [ ! -e /run/openthinrdp-need-openvpn ] && [ -z "$(ls /var/cache/apt/archives/*.deb 2>/dev/null)" ]'
dpkg --purge openvpn >/dev/null 2>&1; rm -f /run/openthinrdp-need-openvpn
[ -z "$OVPN_WAS" ] || [ "$OVPN_WAS" = 99 ] || apt-get install -y -q "openvpn=$OVPN_WAS" >/dev/null 2>&1
# a package the image no longer has (install.sh of an update, apt_drop): it goes with what only it had brought; an
# orphan of an earlier install stays, and a package something else still needs is not taken
dpkgdep(){ # NAME DEPENDS
  local d=$FWT/build/$1; rm -rf "$d"; mkdir -p "$d/DEBIAN"
  printf 'Package: %s\nVersion: 1\nArchitecture: all\nMaintainer: t <t@t>\nDescription: test\n%s' "$1" "${2:+Depends: $2
}" > "$d/DEBIAN/control"; dpkg-deb -b -Zgzip "$d" "$FWT/repo/${1}_1_all.deb" >/dev/null; }
dpkgdep otr-dropme otr-dropdep; dpkgdep otr-dropdep; dpkgdep otr-oldorphan; dpkgdep otr-keeper otr-shared; dpkgdep otr-shared; dpkgdep otr-sharer otr-shared
( cd $FWT/repo && for d in *.deb; do dpkg-deb -f "$d"; printf 'Filename: ./%s\nSize: %s\nSHA256: %s\n\n' "$d" "$(stat -c %s "$d")" "$(sha256sum < "$d" | cut -c1-64)"; done > Packages )
apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null 2>&1
apt-get install -y -q otr-dropme otr-oldorphan otr-keeper otr-sharer >/dev/null 2>&1; apt-mark auto otr-oldorphan >/dev/null
r=$( . $OTR/lib/apt.sh; apt_drop otr-dropme otr-keeper ); rc=$?
ok "apt_drop: the package and what only it brought go; an orphan of before and what another package needs stay" '[ $rc = 0 ] && [ -z "$r" ] && ! dpkg -s otr-dropme >/dev/null 2>&1 &&
  ! dpkg -s otr-dropdep >/dev/null 2>&1 && ! dpkg -s otr-keeper >/dev/null 2>&1 && dpkg -s otr-shared otr-sharer otr-oldorphan >/dev/null 2>&1'
# a package that takes the place of another (openthinrdp-x11-tools for x11-xserver-utils, install.sh of an update): apt
# removes the other with it, then apt_drop_orphans takes what only the other had brought (the C preprocessor); an
# orphan of before stays
dpkgdep otr-cppx; dpkgdep otr-oldtools otr-cppx
d=$FWT/build/otr-newtools; rm -rf "$d"; mkdir -p "$d/DEBIAN"
printf 'Package: otr-newtools\nVersion: 1\nArchitecture: all\nMaintainer: t <t@t>\nConflicts: otr-oldtools\nReplaces: otr-oldtools\nDescription: test\n' > "$d/DEBIAN/control"
dpkg-deb -b -Zgzip "$d" "$FWT/otr-newtools_1_all.deb" >/dev/null
( cd $FWT/repo && for d in *.deb; do dpkg-deb -f "$d"; printf 'Filename: ./%s\nSize: %s\nSHA256: %s\n\n' "$d" "$(stat -c %s "$d")" "$(sha256sum < "$d" | cut -c1-64)"; done > Packages )
apt-get -o DPkg::Lock::Timeout=300 update -q >/dev/null 2>&1
pre=0; apt-get install -y -q otr-oldtools >$FWT/oldtools.log 2>&1 && dpkg -s otr-oldtools otr-cppx >/dev/null 2>&1 && pre=1   # the packages to be replaced and dropped ARE there first
r=$( . $OTR/lib/apt.sh; o=$(apt_orphans); apt_install $FWT/otr-newtools_1_all.deb >/dev/null 2>&1 && apt_drop_orphans "$o" ); rc=$?
ok "apt_drop_orphans: a package that replaces another, then what only the other had brought goes; an orphan of before stays" '[ $pre = 1 ] && [ $rc = 0 ] && [ -z "$r" ] && dpkg -s otr-newtools >/dev/null 2>&1 &&
  ! dpkg -s otr-oldtools >/dev/null 2>&1 && ! dpkg -s otr-cppx >/dev/null 2>&1 && dpkg -s otr-oldorphan >/dev/null 2>&1'
dpkg --purge otr-newtools otr-sharer otr-shared otr-oldorphan >/dev/null 2>&1
# every install, removal and update of the device through lib/apt.sh (the wait for an apt already running, the room on
# the disk, the downloads emptied): the old way of calling apt is nowhere else
ok "apt: every install, removal and update of the device through lib/apt.sh (the command search finds apt.sh itself, and nothing else)" 'A="(^|[;&|]|[$][(]) *(sudo +)?([A-Z_]+=[^ ]+ +)*(apt|apt-get) +(-[^ ]+ +)*(install|remove|purge|update|upgrade|full-upgrade|autoremove)"
  [ "$(grep -rlE "$A" $OTR --include=*.sh)" = "$OTR/lib/apt.sh" ] && [ -z "$(grep -rlE "DEBIAN_FRONTEND=noninteractive apt-get|apt-get -o DPkg::Lock" $OTR --include=*.sh | grep -vx "$OTR/lib/apt.sh")" ]'

# clean up: the rest of the suite runs on a "live system" without these packages
dpkg --purge firmware-aaa firmware-bbb firmware-ccc firmware-ddd firmware-keepme firmware-sof-signed >/dev/null 2>&1
rm -f /etc/apt/sources.list.d/fwtest.list /var/lib/openthinrdp/firmware* /var/lib/openthinrdp/.apt-updated /run/openthinrdp-firmware-said
[ -n "${FWGRUB:-}" ] && rm -f /etc/default/grub; rmdir /boot/grub 2>/dev/null
rm -rf $FWT
