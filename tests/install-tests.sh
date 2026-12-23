# The end of an installation from the ISO (install-finish.sh; the installer before it: tests/python/test_install.py)
# and the settings of the live stick brought onto the disk (persist.sh import). Sourced by run-tests.sh (ok, $OTR).
IT=$(mktemp -d); chmod 755 $IT; mkdir -p $IT/repo $IT/build
PL=/src/image/packages.list
ok "install-finish.sh is executable in the image" '[ -x /src/rootfs/opt/openthinrdp/install-finish.sh ]'
ok "image: zstd for the initramfs and zram instead of a swap partition, on every architecture; xinit no more" 'pkg_list amd64 $PL | grep -qx zstd && pkg_list arm64 $PL | grep -qx zstd &&
  pkg_list amd64 $PL | grep -qx systemd-zram-generator && ! pkg_list amd64 $PL | grep -qx xinit &&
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
  printf 'processor : 0\nvendor_id : GenuineIntel\n' > $IT/cpuinfo
  printf '%s\n' 'GRUB_DEFAULT=0' 'GRUB_TIMEOUT=5' 'GRUB_DISTRIBUTOR=Debian' 'GRUB_CMDLINE_LINUX_DEFAULT="quiet"' '#GRUB_DISABLE_OS_PROBER=false' > $IT/grub
  mkdir -p $IT/grubdir $IT/bin; printf '#!/bin/sh\necho ran >> %s/update-grub.ran\n' $IT > $IT/bin/update-grub; chmod +x $IT/bin/update-grub; rm -f $IT/update-grub.ran
  rm -f $OTR_LIB/.dualboot $OTR_LIB/.grub-silent $OTR_LIB/.grub-dualboot; : > $OTR_EVENTS; }
firun(){ PATH=$IT/bin:$PATH OTR_GRUB=$IT/grub OTR_GRUB_DIR=$IT/grubdir FI_IRCONF=$IT/ir.conf FI_CPUINFO=$IT/cpuinfo FI_NO_INITRAMFS=1 $OTR/install-finish.sh "" "" >/dev/null 2>&1; }
dpkg -i $IT/repo/live-boot_1_all.deb $IT/repo/live-config_1_all.deb $IT/repo/live-config-systemd_1_all.deb $IT/repo/intel-microcode_1_all.deb $IT/repo/amd64-microcode_1_all.deb >/dev/null 2>&1
for p in live-boot live-config live-config-systemd intel-microcode amd64-microcode; do dpkg -s $p >/dev/null 2>&1 || echo "ERROR: $p was not installed before install-finish.sh" >&2; done   # the removals below start from them
fi_env; mkdir -p $OTR_LIB; : > $OTR_LIB/.dualboot; firun     # alongside Windows: the installer's mark
ok "install-finish: the live packages gone all at once, the microcode of the other maker (Intel CPU: the AMD one) gone, its own kept" '! dpkg -s live-boot >/dev/null 2>&1 &&
  ! dpkg -s live-config >/dev/null 2>&1 && ! dpkg -s live-config-systemd >/dev/null 2>&1 && ! dpkg -s amd64-microcode >/dev/null 2>&1 && dpkg -s intel-microcode >/dev/null 2>&1'
ok "install-finish: the initramfs setting back, said" 'grep -qx "update_initramfs=yes" $IT/ir.conf && grep -qx "MODULES=dep" $IT/ir.conf &&
  grep -q "installation: finished in" $OTR_EVENTS'
ok "install-finish: the boot menu set at the installation (the first start silent too); alongside Windows the menu with Windows, one update-grub" 'grep -qx "GRUB_TIMEOUT=5" $IT/grub &&
  grep -qx "GRUB_TIMEOUT_STYLE=menu" $IT/grub && grep -qx "GRUB_DISTRIBUTOR=OpenThinRDP" $IT/grub && grep -qx "GRUB_DISABLE_OS_PROBER=false" $IT/grub &&
  grep -q "^GRUB_CMDLINE_LINUX_DEFAULT=.quiet splash " $IT/grub && [ -f $OTR_LIB/.grub-silent ] && [ -f $OTR_LIB/.grub-dualboot ] && [ $(wc -l < $IT/update-grub.ran) = 1 ]'
# a package of the system needs a live one: nothing removed (apt would take it along), said
dpkg -i $IT/repo/live-config_1_all.deb $IT/repo/otr-needs-live-config_1_all.deb >/dev/null 2>&1
fi_env; printf 'vendor_id : AuthenticAMD\n' > $IT/cpuinfo; firun
ok "install-finish: never what apt would take along (a package needing a live one), said; AMD CPU: the Intel microcode goes" 'dpkg -s live-config >/dev/null 2>&1 &&
  dpkg -s otr-needs-live-config >/dev/null 2>&1 && grep -q "not removed, apt would take otr-needs-live-config" $OTR_EVENTS && ! dpkg -s intel-microcode >/dev/null 2>&1'
ok "install-finish: without Windows the boot menu hidden, no time to wait; boot.sh then has nothing left to do" 'grep -qx "GRUB_TIMEOUT=0" $IT/grub && grep -qx "GRUB_TIMEOUT_STYLE=hidden" $IT/grub &&
  ! grep -q "^GRUB_DISABLE_OS_PROBER=false" $IT/grub && [ ! -f $OTR_LIB/.grub-dualboot ] && ( . $OTR/lib/common.sh; PATH=$IT/bin:$PATH OTR_GRUB=$IT/grub OTR_GRUB_DIR=$IT/grubdir grub_setup ) &&
  [ $(wc -l < $IT/update-grub.ran) = 1 ]'
# a live package whose removal records the initramfs setting of that moment; update-initramfs records its calls
dpkg --purge otr-needs-live-config live-config >/dev/null 2>&1
itpkg live-tools; printf '#!/bin/sh\nsed -n "s/^update_initramfs=//p" %s/ir.conf >> %s/ir.during\n' $IT $IT > $IT/build/live-tools/DEBIAN/postrm
chmod 755 $IT/build/live-tools/DEBIAN/postrm; dpkg-deb -b -Zgzip $IT/build/live-tools $IT/repo/live-tools_1_all.deb >/dev/null; dpkg -i $IT/repo/live-tools_1_all.deb >/dev/null 2>&1
printf '#!/bin/sh\necho "$* ir=$(sed -n "s/^update_initramfs=//p" %s/ir.conf)" >> %s/ir.calls\n' $IT $IT > $IT/bin/update-initramfs; chmod +x $IT/bin/update-initramfs
fi_env; rm -f $IT/ir.during $IT/ir.calls
PATH=$IT/bin:$PATH OTR_GRUB=$IT/grub OTR_GRUB_DIR=$IT/grubdir FI_IRCONF=$IT/ir.conf FI_CPUINFO=$IT/cpuinfo $OTR/install-finish.sh "" "" >/dev/null 2>&1
ok "install-finish: the initramfs held while the packages go (update_initramfs=no), made once at the end with the setting back" '! dpkg -s live-tools >/dev/null 2>&1 &&
  [ "$(sort -u $IT/ir.during)" = no ] && [ "$(cat $IT/ir.calls)" = "-u -k all ir=yes" ] && grep -qx "update_initramfs=yes" $IT/ir.conf'
rm -f $IT/bin/update-initramfs
dpkg --purge otr-needs-live-config live-config live-boot live-config-systemd intel-microcode amd64-microcode >/dev/null 2>&1
rm -f $OTR_LIB/.dualboot $OTR_LIB/.grub-silent $OTR_LIB/.grub-dualboot

ok "the kiosk account exists in the image" 'grep -q "useradd -m -s /bin/bash kiosk" /src/image/chroot.sh'
# (the build of the image cannot run here)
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
rm -rf $IT
