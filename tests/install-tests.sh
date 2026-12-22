# The installation from the ISO: the partitions of the preseed, the end of the installation (install-finish.sh)
# and the settings of the live stick brought onto the disk (persist.sh import). Sourced by run-tests.sh (ok, $OTR).
IT=$(mktemp -d); chmod 755 $IT; mkdir -p $IT/repo $IT/build
# the preseed and the two scripts it runs from the medium (install-early.sh, install-late.sh), as one text to read
PS=$(mktemp); cat /src/image/lb/preseed.cfg.in /src/image/lb/install-early.sh /src/image/lb/install-late.sh > $PS
ok "preseed: the early and the late command are the scripts on the medium, copied there by the build, and they are valid sh" 'grep -qx "d-i partman/early_command string sh /cdrom/install/install-early.sh" /src/image/lb/preseed.cfg.in && grep -qx "d-i preseed/late_command string sh /cdrom/install/install-late.sh" /src/image/lb/preseed.cfg.in &&
  grep -q "cp \$B/image/lb/install-early.sh \$B/image/lb/install-late.sh config/includes.binary/install/" /src/image/lb/inside.sh && sh -n /src/image/lb/install-early.sh && sh -n /src/image/lb/install-late.sh'

# --- the preseed
ok "preseed: a recipe of our own, UEFI 300 MB EFI and the root, BIOS 1 MB of GRUB and a bootable root; no swap partition, no question for it" 'grep -q "expert_recipe .otr :: 300 300 300 free .primary{ } .iflabel{ msdos gpt } .reusemethod{ } method{ efi }" $PS &&
  grep -q "expert_recipe .otr :: 1 1 1 free .iflabel{ gpt } .reusemethod{ } method{ biosgrub } . 1800 2000 -1 ext4 .bootable{ }" $PS && ! grep -q "linux-swap\|method{ swap }" $PS &&
  grep -qx "d-i partman-basicfilesystems/no_swap boolean false" $PS && ! grep -q "choose_recipe" $PS'
ok "preseed: no firmware copied by the installer, no password hash in the file, every line with its owner" 'grep -qx "d-i hw-detect/firmware-lookup string never" $PS &&
  grep -qx "d-i passwd/user-password-crypted password !" $PS && ! grep -q "@ADMIN_HASH@\|ADMIN_HASH" $PS /src/image/lb/inside.sh && ! grep -qE "^[a-z-]+/[a-z]" $PS'
ok "preseed: the end of the installation is install-finish.sh, given the stick and the firmware squashfs" 'grep -q "in-target /opt/openthinrdp/install-finish.sh \"\$CD\" \"\$FW\"" $PS &&
  grep -q "\$2 == \"/cdrom\"" $PS && [ -x /src/rootfs/opt/openthinrdp/install-finish.sh ]'
ok "image: zstd for the initramfs and zram instead of a swap partition, on every architecture; xinit no more" 'pkg_list amd64 $PL | grep -qx zstd && pkg_list arm64 $PL | grep -qx zstd &&
  pkg_list amd64 $PL | grep -qx systemd-zram-generator && ! pkg_list amd64 $PL | grep -qx xinit && pkg_list amd64 $PL | grep -qx xauth &&
  grep -qx "zram-size = min(ram / 2, 4096)" /src/rootfs/etc/systemd/zram-generator.conf && grep -qx "compression-algorithm = zstd" /src/rootfs/etc/systemd/zram-generator.conf'

# --- install-finish.sh: real packages (built here), the files of the system elsewhere
itpkg(){ # NAME [DEPENDS]
  local d=$IT/build/$1; rm -rf "$d"; mkdir -p "$d/DEBIAN" "$d/usr/share/doc/$1"; echo "$1" > "$d/usr/share/doc/$1/test"
  printf 'Package: %s\nVersion: 1\nArchitecture: all\nMaintainer: t <t@t>\nDescription: test\n%s' "$1" "${2:+Depends: $2
}" > "$d/DEBIAN/control"
  dpkg-deb -b -Zgzip "$d" "$IT/repo/$1_1_all.deb" >/dev/null; }
itpkg live-boot; itpkg live-config; itpkg live-config-systemd live-config; itpkg intel-microcode; itpkg amd64-microcode
itpkg otr-needs-live-config live-config
fi_env(){ printf 'MODULES=dep\nupdate_initramfs=yes\n' > $IT/ir.conf
  printf '%s\n' 'UUID=1 / ext4 errors=remount-ro 0 1' '/dev/sr0        /media/cdrom0   udf,iso9660 user,noauto     0       0' '/dev/sdb1 /mnt/data ext4 defaults 0 2' > $IT/fstab
  printf 'processor : 0\nvendor_id : GenuineIntel\n' > $IT/cpuinfo; echo "BOOT_IMAGE=/vmlinuz root=UUID=1 otr.dualboot=1" > $IT/cmdline
  printf '%s\n' 'GRUB_DEFAULT=0' 'GRUB_TIMEOUT=5' 'GRUB_DISTRIBUTOR=Debian' 'GRUB_CMDLINE_LINUX_DEFAULT="quiet"' '#GRUB_DISABLE_OS_PROBER=false' > $IT/grub
  mkdir -p $IT/grubdir $IT/bin; printf '#!/bin/sh\necho ran >> %s/update-grub.ran\n' $IT > $IT/bin/update-grub; chmod +x $IT/bin/update-grub; rm -f $IT/update-grub.ran
  rm -f $OTR_LIB/.dualboot $OTR_LIB/.grub-silent $OTR_LIB/.grub-dualboot; : > $OTR_EVENTS; }
firun(){ PATH=$IT/bin:$PATH OTR_GRUB=$IT/grub OTR_GRUB_DIR=$IT/grubdir FI_IRCONF=$IT/ir.conf FI_FSTAB=$IT/fstab FI_CPUINFO=$IT/cpuinfo FI_CMDLINE=$IT/cmdline FI_NO_INITRAMFS=1 $OTR/install-finish.sh "" "" >/dev/null 2>&1; }
dpkg -i $IT/repo/live-boot_1_all.deb $IT/repo/live-config_1_all.deb $IT/repo/live-config-systemd_1_all.deb $IT/repo/intel-microcode_1_all.deb $IT/repo/amd64-microcode_1_all.deb >/dev/null 2>&1
for p in live-boot live-config live-config-systemd intel-microcode amd64-microcode; do dpkg -s $p >/dev/null 2>&1 || echo "ERROR: $p was not installed before install-finish.sh" >&2; done   # the removals below start from them
fi_env; firun
ok "install-finish: the live packages gone all at once, the microcode of the other maker (Intel CPU: the AMD one) gone, its own kept" '! dpkg -s live-boot >/dev/null 2>&1 &&
  ! dpkg -s live-config >/dev/null 2>&1 && ! dpkg -s live-config-systemd >/dev/null 2>&1 && ! dpkg -s amd64-microcode >/dev/null 2>&1 && dpkg -s intel-microcode >/dev/null 2>&1'
ok "install-finish: the CD line of the installer out of fstab, the rest as it was; the initramfs setting back; the dual boot mark; said" '! grep -q "^/dev/sr0" $IT/fstab &&
  grep -q "^UUID=1 / ext4" $IT/fstab && grep -q "^/dev/sdb1 /mnt/data" $IT/fstab && grep -qx "update_initramfs=yes" $IT/ir.conf && grep -qx "MODULES=dep" $IT/ir.conf && [ -f $OTR_LIB/.dualboot ] &&
  grep -q "installation: finished in" $OTR_EVENTS'
ok "install-finish: the boot menu set at the installation (the first start silent too); alongside Windows the menu with Windows, one update-grub" 'grep -qx "GRUB_TIMEOUT=5" $IT/grub &&
  grep -qx "GRUB_TIMEOUT_STYLE=menu" $IT/grub && grep -qx "GRUB_DISTRIBUTOR=OpenThinRDP" $IT/grub && grep -qx "GRUB_DISABLE_OS_PROBER=false" $IT/grub &&
  grep -q "^GRUB_CMDLINE_LINUX_DEFAULT=.quiet splash " $IT/grub && [ -f $OTR_LIB/.grub-silent ] && [ -f $OTR_LIB/.grub-dualboot ] && [ $(wc -l < $IT/update-grub.ran) = 1 ]'
# a package of the system needs a live one: nothing removed (apt would take it along), said
dpkg -i $IT/repo/live-config_1_all.deb $IT/repo/otr-needs-live-config_1_all.deb >/dev/null 2>&1
fi_env; printf 'vendor_id : AuthenticAMD\n' > $IT/cpuinfo; echo "BOOT_IMAGE=/vmlinuz" > $IT/cmdline; firun
ok "install-finish: never what apt would take along (a package needing a live one), said; AMD CPU: the Intel microcode goes; no dual boot mark" 'dpkg -s live-config >/dev/null 2>&1 &&
  dpkg -s otr-needs-live-config >/dev/null 2>&1 && grep -q "not removed, apt would take otr-needs-live-config" $OTR_EVENTS && ! dpkg -s intel-microcode >/dev/null 2>&1 && [ ! -f $OTR_LIB/.dualboot ]'
ok "install-finish: without Windows the boot menu hidden, no time to wait; boot.sh then has nothing left to do" 'grep -qx "GRUB_TIMEOUT=0" $IT/grub && grep -qx "GRUB_TIMEOUT_STYLE=hidden" $IT/grub &&
  ! grep -q "^GRUB_DISABLE_OS_PROBER=false" $IT/grub && [ ! -f $OTR_LIB/.grub-dualboot ] && ( . $OTR/lib/common.sh; PATH=$IT/bin:$PATH OTR_GRUB=$IT/grub OTR_GRUB_DIR=$IT/grubdir grub_setup ) &&
  [ $(wc -l < $IT/update-grub.ran) = 1 ] && grep -q "^  grub_setup$" $OTR/boot.sh && ! grep -q "GRUB_TIMEOUT" $OTR/boot.sh'
ok "preseed: with a BIOS grub-pc goes in first, then install-finish.sh (its update-grub finds the boot loader in place)" 'b=$(grep -n "apt-install grub-pc" $PS | cut -d: -f1); f=$(grep -n "in-target /opt/openthinrdp/install-finish.sh" $PS | cut -d: -f1); [ -n "$b" ] &&
  [ -n "$f" ] && [ "$b" -lt "$f" ]'
# BIOS, "install alongside Windows": partman-auto/disk is empty; grub-pc goes to the disk chosen in the early command
# (grub-installer/bootdev), never to "the first disk" of list-devices (it can be the installation stick); none chosen:
# nothing is written and the late command fails. A failing step (grub-install, update-grub) fails it too.
LC=$(sed -n '1,/^CD=/p' /src/image/lb/install-late.sh | sed '$d; s|! -d /sys/firmware/efi|1 = 1|')
lcrun(){ ( b=$(mktemp -d); printf '#!/bin/sh\ncase "$1" in grub-installer/bootdev) echo "$BD" ;; esac\n' > $b/debconf-get
    printf '#!/bin/sh\necho "$*" >> %s/calls\ncase "$*" in *"$FAILON"*) [ -n "$FAILON" ] && exit 1 ;; esac\nexit 0\n' $b > $b/in-target; cp $b/in-target $b/apt-install; cp $b/in-target $b/logger
    printf '#!/bin/sh\necho "list-devices used" >> %s/calls\necho /dev/sdb\n' $b > $b/list-devices
    chmod +x $b/*; mkdir -p /target/tmp; PATH=$b:$PATH; ( eval "$LC" ) 2>/dev/null; echo "rc=$?"; cat $b/calls 2>/dev/null; rm -rf $b ); }
ok "preseed: BIOS late_command uses the disk of the early command, never the first disk of list-devices; no disk or a failed step fails it" '[ -n "$LC" ] && ! grep -q "list-devices disk | head" $PS &&
  o=$(BD=/dev/sda FAILON="" lcrun) && echo "$o" | grep -q "^rc=0" && echo "$o" | grep -q "grub-install --target=i386-pc /dev/sda" && ! echo "$o" | grep -q "list-devices used" && ! echo "$o" | grep -q /dev/sdb &&
  o=$(BD="" FAILON="" lcrun) && echo "$o" | grep -q "^rc=1" && ! echo "$o" | grep -q "grub-install" && echo "$o" | grep -q "grub-pc not installed" &&
  o=$(BD=/dev/sda FAILON="grub-install" lcrun) && echo "$o" | grep -q "^rc=1" && echo "$o" | grep -q "the boot loader was not installed on /dev/sda" && ! echo "$o" | grep -q "update-grub" &&
  o=$(BD=/dev/sda FAILON="update-grub" lcrun) && echo "$o" | grep -q "^rc=1"'
# a live package whose removal records the initramfs setting of that moment; update-initramfs records its calls
dpkg --purge otr-needs-live-config live-config >/dev/null 2>&1
itpkg live-tools; printf '#!/bin/sh\nsed -n "s/^update_initramfs=//p" %s/ir.conf >> %s/ir.during\n' $IT $IT > $IT/build/live-tools/DEBIAN/postrm
chmod 755 $IT/build/live-tools/DEBIAN/postrm; dpkg-deb -b -Zgzip $IT/build/live-tools $IT/repo/live-tools_1_all.deb >/dev/null; dpkg -i $IT/repo/live-tools_1_all.deb >/dev/null 2>&1
printf '#!/bin/sh\necho "$* ir=$(sed -n "s/^update_initramfs=//p" %s/ir.conf)" >> %s/ir.calls\n' $IT $IT > $IT/bin/update-initramfs; chmod +x $IT/bin/update-initramfs
fi_env; rm -f $IT/ir.during $IT/ir.calls
PATH=$IT/bin:$PATH OTR_GRUB=$IT/grub OTR_GRUB_DIR=$IT/grubdir FI_IRCONF=$IT/ir.conf FI_FSTAB=$IT/fstab FI_CPUINFO=$IT/cpuinfo FI_CMDLINE=$IT/cmdline $OTR/install-finish.sh "" "" >/dev/null 2>&1
ok "install-finish: the initramfs held while the packages go (update_initramfs=no), made once at the end with the setting back" '! dpkg -s live-tools >/dev/null 2>&1 &&
  [ "$(sort -u $IT/ir.during)" = no ] && [ "$(cat $IT/ir.calls)" = "-u -k all ir=yes" ] && grep -qx "update_initramfs=yes" $IT/ir.conf'
rm -f $IT/bin/update-initramfs
dpkg --purge otr-needs-live-config live-config live-boot live-config-systemd intel-microcode amd64-microcode >/dev/null 2>&1
rm -f $OTR_LIB/.dualboot $OTR_LIB/.grub-silent $OTR_LIB/.grub-dualboot

# --- persist.sh import: the upper folder (rw) of a settings partition, onto a fake root
mkrw(){ # DEVICE-ID-LINE (empty = no device.id)
  rm -rf $IT/rw $IT/root; mkdir -p $IT/rw/etc/openthinrdp/ca $IT/rw/etc/openthinrdp/sealed $IT/rw/etc/wpa_supplicant $IT/rw/var/lib/openthinrdp \
    $IT/rw/var/lib/bluetooth/AA:BB $IT/rw/etc/ssh $IT/root/etc/openthinrdp
  printf 'HOSTNAME=thinclient-ccddee\nBROKER=rdp.example\nLANGUAGE=it\n' > $IT/rw/etc/openthinrdp/openthinrdp.conf
  echo "SITE=1" > $IT/rw/etc/openthinrdp/site.conf; echo cert > $IT/rw/etc/openthinrdp/ca/site.crt
  echo key > $IT/rw/etc/openthinrdp/update-key.asc; echo sealed > $IT/rw/etc/openthinrdp/sealed/wifi.conf.cred
  echo wifi > $IT/rw/etc/wpa_supplicant/openthinrdp-wifi.conf; echo it > $IT/rw/var/lib/openthinrdp/lang
  echo "0.4.4" > $IT/rw/var/lib/openthinrdp/update-version; echo "at the installation" > $IT/rw/var/lib/openthinrdp/firmware-trimmed
  echo "MGMT=1" > $IT/rw/var/lib/openthinrdp/central-common.conf; echo pair > $IT/rw/var/lib/bluetooth/AA:BB/info
  echo hostkey > $IT/rw/etc/ssh/ssh_host_ed25519_key; chmod 600 $IT/rw/etc/ssh/ssh_host_ed25519_key; echo other > $IT/rw/etc/ssh/sshd_config
  [ -n "$1" ] && echo "$1" > $IT/rw/var/lib/openthinrdp/device.id
  # deleted in the live system: an overlay whiteout (a character device 0/0) over a file of the disk
  echo old > $IT/root/etc/openthinrdp/smb.cred; WO=1; mknod $IT/rw/etc/openthinrdp/smb.cred c 0 0 2>/dev/null; [ -c $IT/rw/etc/openthinrdp/smb.cred ] || { WO=0; echo "NOTE: no whiteout here (mknod is not allowed in this container): the deleted-file checks are skipped" >&2; }
  rm -rf $IT/sys; mkdir -p $IT/sys/class/dmi/id $IT/sys/class/net/eth0/device $IT/sys/class/net/lo
  echo 4C4C4544-0042-3510-8051-B4C04F4A1234 > $IT/sys/class/dmi/id/product_uuid; echo 00:11:22:cc:dd:ee > $IT/sys/class/net/eth0/address
  echo 00:00:00:00:00:00 > $IT/sys/class/net/lo/address; : > $OTR_EVENTS; }
imp(){ PERSIST_SYS=$IT/sys IMP_ROOT=$IT/root $OTR/persist.sh import-dir $IT/rw >/dev/null 2>&1; }
R=$IT/root
mkrw "4c4c4544-0042-3510-8051-b4c04f4a1234 00:11:22:cc:dd:ee"; imp
ok "import, the same machine: settings with its name, site, certificates, the sealed secrets, Wi-Fi, pairings, SSH host key, language" 'grep -qx "HOSTNAME=thinclient-ccddee" $R/etc/openthinrdp/openthinrdp.conf &&
  [ -f $R/etc/openthinrdp/site.conf ] && [ -f $R/etc/openthinrdp/ca/site.crt ] && [ -f $R/etc/openthinrdp/sealed/wifi.conf.cred ] && [ -f $R/etc/wpa_supplicant/openthinrdp-wifi.conf ] &&
  [ -f $R/var/lib/bluetooth/AA:BB/info ] && [ "$(stat -c %a $R/etc/ssh/ssh_host_ed25519_key)" = 600 ] && [ -f $R/var/lib/openthinrdp/lang ] && [ -f $R/var/lib/openthinrdp/central-common.conf ] &&
  grep -q "set up live on this machine" $OTR_EVENTS'
ok "import, the same machine: never the state of the updates, of the firmware, the machine id or another SSH file; a file deleted live deleted here" '[ ! -e $R/var/lib/openthinrdp/update-version ] &&
  [ ! -e $R/var/lib/openthinrdp/firmware-trimmed ] && [ ! -e $R/var/lib/openthinrdp/device.id ] && [ ! -e $R/etc/ssh/sshd_config ] && { [ "$WO" = 0 ] || { [ -c $IT/rw/etc/openthinrdp/smb.cred ] &&
  [ ! -e $R/etc/openthinrdp/smb.cred ] && grep -q "1 deleted there" $OTR_EVENTS; }; }'
mkrw "11111111-2222-3333-4444-555555555555 00:aa:bb:cc:dd:ee"; imp
ok "import, another machine (a stick to install many): settings without the name, site, certificates, update key, language; nothing of that device" '! grep -q "^HOSTNAME=" $R/etc/openthinrdp/openthinrdp.conf &&
  grep -qx "BROKER=rdp.example" $R/etc/openthinrdp/openthinrdp.conf && [ -f $R/etc/openthinrdp/site.conf ] && [ -f $R/etc/openthinrdp/ca/site.crt ] && [ -f $R/etc/openthinrdp/update-key.asc ] &&
  [ -f $R/var/lib/openthinrdp/lang ] && [ ! -e $R/etc/openthinrdp/sealed ] && [ ! -e $R/etc/wpa_supplicant ] && [ ! -e $R/var/lib/bluetooth ] && [ ! -e $R/etc/ssh ] &&
  [ ! -e $R/var/lib/openthinrdp/central-common.conf ] && [ -f $R/etc/openthinrdp/smb.cred ] && grep -q "set up live on another machine" $OTR_EVENTS'
mkrw "03000200-0400-0500-0006-000700080009 00:11:22:cc:dd:ee"; echo 03000200-0400-0500-0006-000700080009 > $IT/sys/class/dmi/id/product_uuid; imp
ok "import: a board UUID every unit shares tells nothing, the network card does (same machine)" 'grep -q "set up live on this machine" $OTR_EVENTS && [ -f $R/etc/openthinrdp/sealed/wifi.conf.cred ]'
mkrw "03000200-0400-0500-0006-000700080009 00:99:99:99:99:99"; echo 03000200-0400-0500-0006-000700080009 > $IT/sys/class/dmi/id/product_uuid; imp
ok "import: the same shared UUID and no card in common: another machine" 'grep -q "set up live on another machine" $OTR_EVENTS'
mkrw ""; imp
ok "import: no machine id, even with a name from a MAC of this machine: another machine, to be safe" 'grep -q "set up live on another machine" $OTR_EVENTS && ! grep -q "^HOSTNAME=" $R/etc/openthinrdp/openthinrdp.conf'
mkrw "11111111-2222-3333-4444-555555555555 00:aa:bb:cc:dd:ee"; printf 'ssh-ed25519 AAAAC3Nza admin@pc\ncommand="rm -rf /" ssh-rsa AAAA evil\nnot a key\n' > $IT/rw/etc/openthinrdp/authorized_keys
ln -s /etc/hostname $IT/rw/etc/openthinrdp/update-key-mldsa.pem; printf 'BROKER=bad host;reboot\nLANGUAGE=it\n' > $IT/rw/etc/openthinrdp/openthinrdp.conf; imp
ok "import, a stick prepared elsewhere: only regular files (a link on it is not copied), the settings checked as the settings dialog does, only well-formed SSH key lines" '[ ! -e $R/etc/openthinrdp/update-key-mldsa.pem ] && [ ! -L $R/etc/openthinrdp/update-key-mldsa.pem ] &&
  [ ! -e $R/etc/openthinrdp/openthinrdp.conf ] && grep -q "settings of the live stick are not valid" $OTR_EVENTS && [ "$(cat $R/etc/openthinrdp/authorized_keys)" = "ssh-ed25519 AAAAC3Nza admin@pc" ]'
rm -rf $IT/rw; : > $OTR_EVENTS; imp
ok "import: no settings partition content, nothing done, nothing said" '[ ! -s $OTR_EVENTS ]'
ok "persist.sh: the live system writes the id of its machine (board UUID and cards) for a later installation, only when it changed" '( PS=$(mktemp -d); mkdir -p $PS/class/dmi/id $PS/class/net/eth0/device $PS/class/net/lo; echo 11111111-2222-3333-4444-555555555555 > $PS/class/dmi/id/product_uuid; echo AA:BB:CC:00:00:01 > $PS/class/net/eth0/address; echo 00:00:00:00:00:00 > $PS/class/net/lo/address
  OTR_LIB=$(mktemp -d); PERSIST_SYS=$PS; eval "$(xsed -n "/^dev_id(){/,/printf . %s. \"\${m,,}\"; done; }/p" $OTR/persist.sh)"; eval "$(grep "^id=\$(dev_id); " $OTR/persist.sh)"
  [ "$(cat $OTR_LIB/device.id)" = "11111111-2222-3333-4444-555555555555 aa:bb:cc:00:00:01" ] || exit 1
  touch -d @978307200 $OTR_LIB/device.id; eval "$(grep "^id=\$(dev_id); " $OTR/persist.sh)"; [ "$(stat -c %Y $OTR_LIB/device.id)" = 978307200 ] || exit 1
  echo AA:BB:CC:00:00:02 > $PS/class/net/eth0/address; eval "$(grep "^id=\$(dev_id); " $OTR/persist.sh)"; [ "$(cat $OTR_LIB/device.id)" = "11111111-2222-3333-4444-555555555555 aa:bb:cc:00:00:02" ] )'
ok "persist.sh: the first start's copy onto the stick leaves out the secrets that are plain files (folder password, Wi-Fi key, SSH host keys, VPN and 802.1X secrets), keeps the settings and the sealed ones, and the folder is for root only" '( . $OTR/lib/common.sh; eval "$(sed -n "/^seed_strip(){/,/chmod 700 \"\$1\"; }/p" $OTR/persist.sh)"; D=$(mktemp -d)
  mkdir -p $D/etc/openthinrdp/sealed $D/etc/openthinrdp/vpn $D/etc/openthinrdp/dot1x $D/etc/wpa_supplicant $D/etc/ssh
  for f in etc/openthinrdp/smb.cred etc/openthinrdp/vpn/wg.key etc/openthinrdp/dot1x/password etc/openthinrdp/rdp-login etc/wpa_supplicant/openthinrdp-wifi.conf etc/ssh/ssh_host_ed25519_key; do echo secret > $D/$f; done
  echo s > $D/etc/openthinrdp/sealed/smb.cred.cred; echo BROKER=x > $D/etc/openthinrdp/openthinrdp.conf; echo pub > $D/etc/ssh/ssh_host_ed25519_key.pub; chmod 755 $D
  seed_strip $D; r=0; for f in etc/openthinrdp/smb.cred etc/openthinrdp/vpn/wg.key etc/openthinrdp/dot1x/password etc/openthinrdp/rdp-login etc/wpa_supplicant/openthinrdp-wifi.conf etc/ssh/ssh_host_ed25519_key; do [ ! -e $D/$f ] || r=1; done
  [ $r = 0 ] && [ -f $D/etc/openthinrdp/sealed/smb.cred.cred ] && [ -f $D/etc/openthinrdp/openthinrdp.conf ] && [ -f $D/etc/ssh/ssh_host_ed25519_key.pub ] && [ "$(stat -c %a $D)" = 700 ]; r=$?; rm -rf $D; exit $r )'
# seed run as it is, with the device node, mount, umount and mktemp replaced (the target folder is a plain one): what is copied, and that the
# secrets that are plain files are not
SD=$(mktemp -d); mkdir -p $SD/bin $SD/mnt /var/lib/bluetooth /var/log/openthinrdp; echo pair > /var/lib/bluetooth/pairing; echo done > /var/log/openthinrdp/selftest.md
printf '#!/bin/sh\nexit 0\n' > $SD/bin/mount; cp $SD/bin/mount $SD/bin/umount; printf '#!/bin/sh\necho %s\n' $SD/mnt > $SD/bin/mktemp; chmod +x $SD/bin/*
touch $SD/part; echo $SD/part > /run/openthinrdp-persist.part; sed 's#\[ -b "\$p" \]#[ -e "$p" ]#' $OTR/persist.sh > $SD/persist-copy.sh
PATH=$SD/bin:$PATH bash $SD/persist-copy.sh seed >/dev/null 2>&1
ok "persist.sh: the first start's settings copied onto the new partition with the pairings and the hardware test, the plain secrets left out" '[ -f $SD/mnt/rw/etc/openthinrdp/openthinrdp.conf ] && [ "$(cat $SD/mnt/rw/var/lib/bluetooth/pairing)" = pair ] &&
  [ "$(cat $SD/mnt/rw/var/log/openthinrdp/selftest.md)" = done ] && [ ! -e $SD/mnt/rw/etc/openthinrdp/smb.cred ] && [ "$(stat -c %a $SD/mnt/rw)" = 700 ]'
rm -rf $SD /run/openthinrdp-persist.part /var/lib/bluetooth/pairing /var/log/openthinrdp/selftest.md
ok "persist.sh: the hardware test of the first start is not run again once the test file is there; the kiosk account exists in the image" 'grep -qF "[ -s \"\$OTR_LOG/selftest.md\" ] && return 0" $OTR/lib/kiosk-update.sh && grep -q "useradd -m -s /bin/bash kiosk" /src/image/lb/hook.chroot'
# the hardware test of the first start asks for the state while the boot still makes it: the answer waits for it
PB=$(mktemp -d); printf '#!/bin/sh\n[ -f /run/openthinrdp-persist ] && echo active || echo activating\n' > $PB/systemctl; chmod +x $PB/systemctl
rm -f /run/openthinrdp-persist; ( sleep 2; echo "no room" > /run/openthinrdp-persist ) &
ok "persist.sh status: waits for the boot that writes the state (not \"not a live stick\" of a stick still being looked at)" '[ "$(PATH=$PB:$PATH $OTR/persist.sh status)" = "no room" ]'
wait; rm -rf $PB /run/openthinrdp-persist
# --- site-stick.sh: the site the manager wrote on the stick (a tar after the image, MBR type 0xda)
SS=$IT/site; ssrc(){ rm -rf $SS; mkdir -p $SS/ca; echo 1 > $SS/OPENTHINRDP-SITE; echo "MGMT_SHARE=\\\\fs\\thin" > $SS/site.conf
  printf 'username=svc\npassword=p\n' > $SS/smb.cred; echo key > $SS/update-key.asc; echo ssh-ed25519 AAAA admin > $SS/authorized_keys; echo cert > $SS/ca/Site-CA.crt; }
# as the manager writes it: ustar, the mark first, root/root, padded with zeros to the size of the partition
star(){ ( cd $SS && tar --format=ustar --owner=root --group=root -cf $IT/site.tar OPENTHINRDP-SITE "$@" ) && truncate -s 16M $IT/site.tar; }
ssapply(){ : > $OTR_EVENTS; rm -rf $IT/sroot; mkdir -p $IT/sroot/etc/openthinrdp/sealed; IMP_ROOT=$IT/sroot $OTR/site-stick.sh apply $IT/site.tar; }
ssrc; star site.conf smb.cred update-key.asc authorized_keys ca
ok "site on the stick: the files of the site in their places, the folder password for root only, the SSH keys readable by otradmin (sshd reads them as the user), said" 'ssapply &&
  E=$IT/sroot/etc/openthinrdp && grep -qx "MGMT_SHARE=\\\\\\\\fs\\\\thin" $E/site.conf && [ "$(stat -c %a $E/smb.cred)" = 600 ] && [ "$(stat -c %a $E/authorized_keys)" = 644 ] &&
  [ "$(stat -c %a $E/site.conf)" = 644 ] && [ -f $E/update-key.asc ] && [ "$(cat $E/ca/Site-CA.crt)" = cert ] && [ ! -e $E/OPENTHINRDP-SITE ] &&
  grep -q "site: the settings of the site taken from the stick (5 files)" $OTR_EVENTS'
# a stick that answers differently the second time: the list is checked on one read, the files are taken from the same one
ok "site on the stick: read once; a source that changes after its list was checked gives the files of what was checked" '( ssrc; star site.conf; EV=$IT/evil; rm -rf $EV; mkdir -p $EV; echo 1 > $EV/OPENTHINRDP-SITE; echo "SECRET=1" > $IT/secret; ln -s $IT/secret $EV/site.conf
  ( cd $EV && tar --format=ustar --owner=root --group=root -cf $IT/evil.tar OPENTHINRDP-SITE site.conf ) && truncate -s 16M $IT/evil.tar; mkdir -p $IT/tbin
  printf "#!/bin/bash\n/usr/bin/tar \"\$@\"; r=\$?\n[ \"\$1\" = -tvf ] && [ \"\$2\" != $IT/evil.tar ] && [ ! -e $IT/swapped ] && { touch $IT/swapped; cp $IT/evil.tar $IT/site.tar.next; mv -f $IT/site.tar.next $IT/site.tar; }\nexit \$r\n" > $IT/tbin/tar; chmod +x $IT/tbin/tar; rm -f $IT/swapped
  : > $OTR_EVENTS; rm -rf $IT/sroot; mkdir -p $IT/sroot/etc/openthinrdp; PATH=$IT/tbin:$PATH IMP_ROOT=$IT/sroot $OTR/site-stick.sh apply $IT/site.tar; E=$IT/sroot/etc/openthinrdp
  [ -e $IT/swapped ] && grep -qx "MGMT_SHARE=\\\\\\\\fs\\\\thin" $E/site.conf && ! grep -q SECRET $E/site.conf; r=$?; rm -rf $IT/tbin $IT/swapped $EV; ssrc; star site.conf smb.cred update-key.asc authorized_keys ca; exit $r )'
ok "site on the stick: a folder password in the TPM is replaced by the one of the stick (the secrets seal it next)" 'rm -rf $IT/sroot; mkdir -p $IT/sroot/etc/openthinrdp/sealed; echo old > $IT/sroot/etc/openthinrdp/sealed/smb.cred.cred; ln -s /run/openthinrdp/secrets/smb.cred $IT/sroot/etc/openthinrdp/smb.cred; IMP_ROOT=$IT/sroot $OTR/site-stick.sh apply $IT/site.tar &&
  [ ! -e $IT/sroot/etc/openthinrdp/sealed/smb.cred.cred ] && [ ! -L $IT/sroot/etc/openthinrdp/smb.cred ] && grep -qx username=svc $IT/sroot/etc/openthinrdp/smb.cred'
ssrc; echo x > $SS/passwd; star site.conf passwd
ok "site on the stick: a member with another name, nothing at all taken, said" '! ssapply && [ ! -e $IT/sroot/etc/openthinrdp/site.conf ] && grep -q "holds other files: nothing taken" $OTR_EVENTS'
ssrc; ln -sf /etc/shadow $SS/ca/Evil.crt; star site.conf ca/Evil.crt
ok "site on the stick: a link (even with a good name) is never followed nor taken" '! ssapply && [ ! -e $IT/sroot/etc/openthinrdp/ca/Evil.crt ] && [ ! -e $IT/sroot/etc/openthinrdp/site.conf ]'
ssrc; ( cd $SS && tar --format=ustar -cf $IT/site.tar site.conf OPENTHINRDP-SITE )
ok "site on the stick: without the mark first it is not the site's" '! ssapply && [ ! -e $IT/sroot/etc/openthinrdp/site.conf ]'
truncate -s 0 $IT/disk.img; truncate -s 4M $IT/disk.img; printf '\xda' | dd of=$IT/disk.img bs=1 seek=$((446 + 32 + 4)) conv=notrunc 2>/dev/null; printf '\xef' | dd of=$IT/disk.img bs=1 seek=$((446 + 16 + 4)) conv=notrunc 2>/dev/null
ok "site on the stick: the type of each partition read from the MBR (3 = da, 2 = ef, 1 = none)" '( . $OTR/lib/common.sh; eval "$(grep "^part_type()" $OTR/site-stick.sh)"; [ "$(part_type $IT/disk.img 3)" = da ] &&
  [ "$(part_type $IT/disk.img 2)" = ef ] && [ "$(part_type $IT/disk.img 1)" = 00 ] )'
ok "site on the stick: the live system before the secrets, the boot and the session; taken again only when the stick changed; the installation before the live settings" 'U=/src/rootfs/etc/systemd/system/openthinrdp-site-stick.service; grep -q "^Before=openthinrdp-secrets.service openthinrdp-boot.service openthinrdp-session.service" $U &&
  grep -qx "ConditionPathIsDirectory=/run/live/medium" $U && grep -q "openthinrdp-site-stick.service" $OTR/lib/units.sh &&
  a=$(grep -n "site-stick.sh\" import" $OTR/install-finish.sh | cut -d: -f1) &&
  b=$(grep -n "persist.sh\" import" $OTR/install-finish.sh | cut -d: -f1) && [ "$a" -lt "$b" ]'
# the live system's start: the partition of the site hashed, taken again only when it changed. The copy of the script has only
# the lines that find the stick replaced (the live medium, its device, the partition: a file); the rule under test is its own
SSC=$IT/site-stick-copy.sh; sed -e 's#^\[ -d /run/live/medium \] && ! otr_installed || exit 0#:#' -e 's#^src=\$(findmnt.*#src=/dev/x1#' -e 's#^case "\$src" in /dev/sd.*#:#' -e "s#^p=\$(site_part \"\$(disk_of \"\$src\")\") || exit 0#p=$IT/site.tar#" $OTR/site-stick.sh > $SSC
ssboot(){ rm -rf $IT/sroot; mkdir -p $IT/sroot/etc/openthinrdp/sealed; IMP_ROOT=$IT/sroot bash $SSC >/dev/null 2>&1; }
ssn(){ grep -c "site: the settings of the site taken from the stick" $OTR_EVENTS; }
ssrc; star site.conf; rm -f $OTR_LIB/site-stick; : > $OTR_EVENTS; ssboot; n1=$(ssn); ssboot; n2=$(ssn)
ssrc; echo "X=1" >> $SS/site.conf; star site.conf; ssboot; n3=$(ssn); ssboot; n4=$(ssn); rm -f $OTR_LIB/site-stick
ok "site on the stick: at the start of the live system taken once, not again while the stick is as it was, again when it changed" '[ "$(grep -c "^p=.*site.tar$" $SSC)" = 1 ] && [ "$n1" = 1 ] && [ "$n2" = 1 ] && [ "$n3" = 2 ] && [ "$n4" = 2 ]'
: > $OTR_EVENTS
# --- install.sh (an update): never the Secure Boot chain on a PC started with a legacy BIOS (its installation removed
# it, every update put it back); the restart of the kiosk by the update is not a start of the device
IS=/src/management/publish/install.sh
eval "$(grep '^efi_only(){' $IS)"
ok "update: a BIOS PC does not get shim-signed and grub-efi-amd64-signed back, a UEFI one keeps the list whole" '[ "$(printf "%s\n" zstd shim-signed grub-efi-amd64-signed os-prober | INSTALL_EFI=/nonexistent efi_only | tr "\n" " ")" = "zstd os-prober " ] &&
  mkdir -p $IT/efi && [ "$(printf "%s\n" zstd shim-signed grub-efi-amd64-signed | INSTALL_EFI=$IT/efi efi_only | tr "\n" " ")" = "zstd shim-signed grub-efi-amd64-signed " ] &&
  grep -q "grep -v .\^firmware-. | efi_only | while read -r p" $IS'
# the line of the kiosk that measures the time from power on, run on its own (the uptime file replaced by a test one):
# a kiosk restarted by an update finds the mark of this start (install.sh makes it) and says nothing; a start of the device says
BR=$(sed -n '/^  \[ -e "\$OTR_KRUN\/kiosk.bootready" \] || {/,/^    \[ "\$up" -lt 600 \] && ev /p' $OTR/kiosk.sh | sed "s#/proc/uptime#$IT/uptime#")
brun(){ ( OTR_KRUN=$IT/krun; mkdir -p $OTR_KRUN; rm -f $OTR_KRUN/kiosk.bootready; [ "${2:-}" = mark ] && : > $OTR_KRUN/kiosk.bootready; echo "$1 0" > $IT/uptime; : > $IT/bev
    ev(){ echo "$*" >> $IT/bev; }; eval "$BR"; [ -e $OTR_KRUN/kiosk.bootready ] && echo marked >> $IT/bev; cat $IT/bev ); }
ok "update: install.sh makes the mark of this start before it restarts the kiosk (the behaviour of the kiosk with and without it: the next test)" 'a=$(grep -n "touch \$OTR_KRUN/kiosk.bootready" $IS | cut -d: -f1); b=$(grep -n "otr_session_restart; fi" $IS | cut -d: -f1); [ -n "$a" ] &&
  [ "$a" -lt "$b" ]'
ok "update: the kiosk restarted by an update does not log its start as the time from power on; a start of the device does, within 10 minutes of it" '[ "$(echo "$BR" | wc -l)" = 2 ] && [ "$(brun 42.5)" = "sign-in screen ready 42 s after power on
marked" ] && [ "$(brun 42.5 mark)" = "marked" ] && [ "$(brun 700.1)" = "marked" ]'
rm -rf $IT
# the files step of install.sh, run from a scratch package with the copy of the rootfs replaced: a copy that fails ends the
# package with an error and VERSION is not written (the updater would record the release as installed); a good one writes it last
IP=$(mktemp -d); mkdir -p $IP/pkg/rootfs $IP/otr; echo 9.9.9 > $IP/pkg/VERSION
{ echo 'log(){ echo "$*"; }; set -u; otr_pin_migrate(){ :; }; cp(){ [ "$1" = -a ] && return ${CPRC:-0}; command cp "$@"; }'; echo "OTR=$IP/otr; OTR_KRUN=/nonexistent; OTR_LIB=/nonexistent"
  sed -n '/^must(){/,/^\[ -f VERSION \] && must cp/p' $IS; } > $IP/files.sh
ipkg(){ rm -f $IP/otr/VERSION; ( cd $IP/pkg && CPRC=$1 bash $IP/files.sh ) > $IP/out 2>&1; echo $? > $IP/rc; }
ipkg 1; r1=$(cat $IP/rc); v1=$(cat $IP/otr/VERSION 2>/dev/null); o1=$(cat $IP/out)
ipkg 0; r0=$(cat $IP/rc); v0=$(cat $IP/otr/VERSION 2>/dev/null)
ok "update: a failed copy of the files ends install.sh with an error, said, and VERSION is not written; a good one writes it" '[ "$r1" = 1 ] && [ -z "$v1" ] && grep -q "ERROR: cp -a --no-preserve=ownership rootfs/. / failed" <<< "$o1" && [ "$r0" = 0 ] && [ "$v0" = 9.9.9 ]'
ok "update: VERSION is written after every other file of the package, apply.sh failing is a warning" '( a=$(grep -n "must cp VERSION" $IS | cut -d: -f1); [ "$(grep -c "must cp VERSION" $IS)" = 1 ] &&
  for p in "must cp -a --no-preserve" "must install -m644 site/site.conf" "must install -m644 project-branding" "must install -m644 site/authorized_keys"; do [ "$(grep -n "$p" $IS | head -1 | cut -d: -f1)" -lt "$a" ] || exit 1; done &&
  grep -q "^\$OTR/apply.sh now || log \"WARNING" $IS )'
rm -rf $IP
