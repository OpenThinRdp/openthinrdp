# The scripts of the ISO's installer (image/lb: preseed.sh, install-disk.sh, install-early.sh, install-late.sh), run
# with sh and stand-ins for the installer's commands, a fake /sys and /proc and a fake /target: which disk may be
# erased, where the boot loader goes, what stops the installation. Sourced by run-tests.sh (ok).
ER=$(mktemp -d); mkdir -p $ER/medium $ER/bin
# the scripts on the medium: copied by the very line of the build
( B=/src; cd $ER/medium; mkdir -p config/includes.binary/install; eval "$(xsed -n '/^cp \$B\/image\/lb\/install-disk.sh /p' /src/image/lb/inside.sh)" )
ERM=$ER/medium/config/includes.binary/install
printf '#!/bin/sh\nfor d in $DEVS; do echo /dev/$d; done\n' > $ER/bin/list-devices
printf '#!/bin/sh\necho "set $1=$2" >> "$CALLS"\n' > $ER/bin/debconf-set
printf '#!/bin/sh\n[ "$1" = grub-installer/bootdev ] && echo "$BOOTDEV"\n' > $ER/bin/debconf-get
printf '#!/bin/sh\necho "log $*" >> "$CALLS"\n' > $ER/bin/logger
cat > $ER/bin/in-target <<'S'
#!/bin/sh
echo "$(basename "$0") $*" >> "$CALLS"
case "$*" in *debconf-set-selections*) cat "$OTR_TARGET/tmp/grub-pc.seed" >> "$CALLS" ;; esac
[ -n "$FAILON" ] && case "$(basename "$0") $*" in *"$FAILON"*) exit 1 ;; esac
exit 0
S
cp $ER/bin/in-target $ER/bin/apt-install; cp $ER/bin/in-target $ER/bin/mount; cp $ER/bin/in-target $ER/bin/umount
chmod +x $ER/bin/*
echo 'db_fset(){ echo "fset $1 $2 $3" >> "$CALLS"; }' > $ER/confmodule
# a machine: erdisk NAME BUS(sata|nvme|usb|mmc|virtual) [removable 0|1] [card type MMC|SD]
ernew(){ rm -rf $ER/sys $ER/proc; mkdir -p $ER/sys/class/block $ER/sys/firmware $ER/proc; echo "BOOT_IMAGE=/vmlinuz ${1:-}" > $ER/proc/cmdline; : > $ER/proc/mounts; DEVS=""; }
erdisk(){ local d=$ER/sys/devices/pci0000:00/$2/block/$1; mkdir -p $d/device; echo ${3:-0} > $d/removable; [ -n "${4:-}" ] && echo $4 > $d/device/type
  ln -s $d $ER/sys/class/block/$1; DEVS="$DEVS $1"; }
erpart(){ local d; d=$(readlink -f $ER/sys/class/block/$1); mkdir -p $d/$2; echo 1 > $d/$2/partition; ln -s $d/$2 $ER/sys/class/block/$2; }
# erearly [ask]: the calls of install-early.sh in $ER/calls, its status in ERC
erearly(){ : > $ER/calls; DEVS="$DEVS" CALLS=$ER/calls OTR_SYS=$ER/sys OTR_PROC=$ER/proc OTR_CONFMODULE=$ER/confmodule PATH=$ER/bin:$PATH sh $ERM/install-early.sh "$@"; ERC=$?; }
erhas(){ grep -qxF -- "$1" $ER/calls; }
erdisks(){ sed -n 's/^set \(partman-auto\/disk\|grub-installer\/bootdev\)=//p' $ER/calls | tr '\n' ' '; }
# what a case must give: the disk erased and given the boot loader, or "" = nothing erased by itself
erpick(){ erearly; if [ -n "$1" ]; then [ "$(erdisks)" = "/dev/$1 /dev/$1 " ] && ! grep -q "^fset" $ER/calls
  else [ -z "$(erdisks)" ] && erhas 'set partman-auto/method=' && erhas 'set partman/confirm=false' && erhas 'set partman/confirm_nooverwrite=false' &&
    erhas 'fset partman/confirm seen false' && erhas 'fset partman/choose_partition seen false' && erhas 'fset partman-lvm/device_remove_lvm seen false' && erhas 'fset partman-md/device_remove_md seen false'; fi; }

ernew; erdisk sda usb; erdisk sdb sata; erpart sda sda1; echo "/dev/sda1 /cdrom iso9660 ro 0 0" > $ER/proc/mounts
ok "installer disk: the USB stick listed first is left alone, the SATA disk is taken" 'erpick sdb && [ $ERC = 0 ]'
ernew; erdisk sda sata 1; erdisk nvme0n1 nvme
ok "installer disk: a removable disk is never taken" 'erpick nvme0n1'
ernew; erdisk sda sata; erdisk sdb sata; erpart sda sda1; echo "/dev/sda1 /cdrom iso9660 ro 0 0" > $ER/proc/mounts
ok "installer disk: never the installation medium, also when it looks like an internal disk" 'erpick sdb'
ernew; erdisk mmcblk0boot0 mmc 0 MMC; erdisk mmcblk0rpmb mmc 0 MMC; erdisk mmcblk0 mmc 0 MMC
ok "installer disk: eMMC is taken, not its boot and RPMB areas" 'erpick mmcblk0'
ernew; erdisk mmcblk0 mmc 0 SD; erdisk nvme0n1 nvme
ok "installer disk: an SD card listed before an NVMe disk is not the one erased" 'erpick nvme0n1'
ernew; erdisk mmcblk0 mmc 0 SD; erdisk sda sata
ok "installer disk: an SD card listed before a SATA disk is not the one erased" 'erpick sda'
ernew; erdisk mmcblk0 mmc 0 SD
ok "installer disk: an SD card that is all there is, is taken" 'erpick mmcblk0'
ernew; erdisk mmcblk0 mmc 0 SD; erdisk sda usb
ok "installer disk: an SD card and a USB disk: not sure, nothing erased by itself" 'erpick ""'
ernew; erdisk sda usb; erdisk sdb usb; erpart sda sda1; echo "/dev/sda1 /cdrom iso9660 ro 0 0" > $ER/proc/mounts
ok "installer disk: only USB disks (one of them the medium): no disk, the confirmations taken back, the partition menu shown" 'erpick "" && [ $ERC = 0 ]'
ernew; DEVS=sda
ok "installer disk: a disk /sys says nothing about is not taken" 'erpick ""'
ernew otr.dualboot=1; erdisk sda sata
erearly
ok "installer disk: alongside Windows no disk to partition whole, the free space only, the boot loader disk set" '! grep -q "partman-auto/disk=" $ER/calls && erhas "set grub-installer/bootdev=/dev/sda" &&
  erhas "set partman-auto/method=" && erhas "set partman-auto/init_automatically_partition=biggest_free"'
ernew; erdisk sda sata; erearly
ok "installer: BIOS skips grub-installer and makes the BIOS boot partition, no EFI one" 'erhas "set grub-installer/skip=true" && grep -q "^set partman-auto/expert_recipe=otr :: 1 1 1 free .*method{ biosgrub } .*ext4 .bootable{ }" $ER/calls && ! grep -q "method{ efi }\|swap" $ER/calls'
ernew; erdisk sda sata; mkdir $ER/sys/firmware/efi; erearly
ok "installer: UEFI makes a 300 MB EFI partition (Windows' own reused) and runs grub-installer" '! grep -q "grub-installer/skip" $ER/calls && grep -q "^set partman-auto/expert_recipe=otr :: 300 300 300 free .*reusemethod{ } method{ efi } .*mountpoint{ / }" $ER/calls && ! grep -q "swap" $ER/calls'
ernew; erdisk sda sata; erearly ask
ok "installer with AUTO_INSTALL=no: no disk, recipe or confirmation chosen; BIOS still skips grub-installer" '[ $ERC = 0 ] && [ "$(cat $ER/calls)" = "set grub-installer/skip=true" ]'
ernew otr.dualboot=1; erdisk sda sata; mkdir $ER/sys/firmware/efi; erearly ask
ok "installer with AUTO_INSTALL=no, alongside Windows: still the free space only" 'erhas "set partman-auto/init_automatically_partition=biggest_free" && ! grep -q "bootdev\|expert_recipe\|partman-auto/disk=" $ER/calls'

# --- the end of the installation (install-late.sh)
# erlate: /target/... lines of /proc/mounts in $ER/proc/mounts, BOOTDEV and FAILON as set; calls in $ER/calls
erlate(){ : > $ER/calls; rm -rf $ER/target; mkdir -p $ER/target/tmp; echo medium > $ER/install-cd.id
  CALLS=$ER/calls OTR_SYS=$ER/sys OTR_PROC=$ER/proc OTR_TARGET=$ER/target OTR_CDROM=$ER/cdrom OTR_CDID=$ER/install-cd.id PATH=$ER/bin:$PATH FAILON=${FAILON:-} BOOTDEV=${BOOTDEV:-default} sh $ERM/install-late.sh >/dev/null 2>$ER/err; ERC=$?; }
ermounts(){ { echo "/dev/sr0 $ER/cdrom iso9660 ro 0 0"; for m in "$@"; do echo "${m%%:*} $ER/target${m#*:} ext4 rw 0 0"; done; } > $ER/proc/mounts; }
ergrub(){ grep -qxF "in-target grub-install --target=i386-pc /dev/$1" $ER/calls && grep -qxF "grub-pc grub-pc/install_devices multiselect /dev/$1" $ER/calls && [ $ERC = 0 ]; }
ernone(){ [ $ERC = 1 ] && ! grep -q "grub-install\|apt-install" $ER/calls && grep -q "no boot loader written" $ER/err; }
FAILON=; BOOTDEV=default; rm -rf $ER/cdrom; mkdir -p $ER/cdrom/live
ernew; erdisk sda usb; erdisk sdb sata; erpart sdb sdb2; ermounts /dev/sdb2:; erlate
ok "boot loader (BIOS): no disk chosen before the partitioning (\"default\"): the disk the system was installed on" 'ergrub sdb && ! grep -q "default" $ER/calls'
ok "end of the installation: the installer asks for the medium no more (no guest tools question for ever in a VM)" '[ $ERC = 0 ] && [ ! -e $ER/install-cd.id ]'
ok "boot loader (BIOS): the EFI packages removed, then grub-pc, grub-install, update-grub, then install-finish.sh" '[ "$(grep -v "^grub-pc " $ER/calls | awk "{print \$1\" \"\$2}" | tr "\n" ";")" = "in-target dpkg;in-target debconf-set-selections;apt-install grub-pc;in-target grub-install;in-target update-grub;in-target /opt/openthinrdp/install-finish.sh;" ]'
BOOTDEV=/dev/sda; erlate
ok "boot loader (BIOS): another disk chosen in the partitioner than before it: that one gets it" 'ergrub sdb'
BOOTDEV=default; ernew; erdisk nvme0n1 nvme; erpart nvme0n1 nvme0n1p2; ermounts /dev/nvme0n1p2:; erlate
ok "boot loader (BIOS): the disk of an NVMe partition" 'ergrub nvme0n1'
ernew; erdisk sda sata; erdisk sdb usb; erpart sda sda1; erpart sdb sdb1; ermounts /dev/sdb1: /dev/sda1:/boot; erlate
ok "boot loader (BIOS): a separate /boot decides the disk" 'ergrub sda'
ernew otr.dualboot=1; erdisk sda sata; erdisk sdb sata; erpart sdb sdb3; ermounts /dev/sdb3:; BOOTDEV=/dev/sda; erlate
ok "boot loader (BIOS), alongside Windows with the free space on a second disk: on the first internal disk, where the PC starts" 'ergrub sda'
BOOTDEV=default; erlate
ok "boot loader (BIOS), alongside Windows with no disk chosen before: the disk installed on" 'ergrub sdb'
# LVM: /dev/mapper/vg-root is dm-0, over partitions of one disk or of two
erdm(){ local p; mkdir -p $ER/sys/devices/virtual/block/dm-0/dm $ER/sys/devices/virtual/block/dm-0/slaves; echo vg-root > $ER/sys/devices/virtual/block/dm-0/dm/name
  ln -s $ER/sys/devices/virtual/block/dm-0 $ER/sys/class/block/dm-0; for p in "$@"; do ln -s $(readlink -f $ER/sys/class/block/$p) $ER/sys/devices/virtual/block/dm-0/slaves/$p; done; ermounts /dev/mapper/vg-root:; }
ernew; erdisk sda sata; erpart sda sda2; erpart sda sda3; erdm sda2 sda3; erlate
ok "boot loader (BIOS): LVM on one disk: that disk" 'ergrub sda'
ernew; erdisk sda sata; erdisk sdb sata; erpart sda sda2; erpart sdb sdb2; erdm sda2 sdb2
BOOTDEV=/dev/sdb; erlate
ok "boot loader (BIOS): LVM over two disks: the one chosen before, when it is one of them" 'ergrub sdb'
BOOTDEV=default; erlate
ok "boot loader (BIOS): LVM over two disks and none chosen: nothing written, the installation says it failed" 'ernone'
ernew; erdisk sda sata; ermounts; erlate
ok "boot loader (BIOS): the disk of the new system unknown: nothing written, the installation says it failed" 'ernone'
ernew; erdisk sda sata; erpart sda sda1; ermounts /dev/sda1:
for f in "apt-install grub-pc" "grub-install" "update-grub"; do FAILON=$f; erlate
  ok "boot loader (BIOS): $f fails: the installation says it failed, the end of it not run" '[ $ERC = 1 ] && grep -q "the boot loader was not installed on /dev/sda" $ER/err && ! grep -q "install-finish" $ER/calls'
done
FAILON="dpkg --purge"; erlate
ok "boot loader (BIOS): EFI packages not all removed is logged, the boot loader still installed" 'ergrub sda && grep -q "^log .*EFI packages were not all removed" $ER/calls'
FAILON=; mkdir $ER/sys/firmware/efi; erlate
ok "end of the installation (UEFI): no grub-pc; without firmware.squashfs install-finish.sh gets the medium and no firmware" '[ $ERC = 0 ] && [ "$(cat $ER/calls)" = "in-target /opt/openthinrdp/install-finish.sh /dev/sr0 " ]'
: > $ER/cdrom/live/firmware.squashfs; erlate
ok "end of the installation: firmware.squashfs mounted on the new disk, given to install-finish.sh, unmounted, its folder removed" '[ $ERC = 0 ] && [ "$(cat $ER/calls)" = "mount -t squashfs -o loop,ro $ER/cdrom/live/firmware.squashfs $ER/target/mnt/otr-firmware
in-target /opt/openthinrdp/install-finish.sh /dev/sr0 /mnt/otr-firmware
umount $ER/target/mnt/otr-firmware" ] && [ ! -d $ER/target/mnt/otr-firmware ]'
FAILON="mount -t"; erlate
ok "end of the installation: firmware.squashfs that cannot be mounted stops it" '[ $ERC = 1 ] && grep -q "firmware.squashfs could not be mounted" $ER/err && ! grep -q "install-finish" $ER/calls'
FAILON="install-finish"; erlate
ok "end of the installation: a failed install-finish.sh fails it" '[ $ERC = 1 ] && grep -q "the end of the installation failed" $ER/err'
FAILON=

# --- the preseed and the options of the boot menu (preseed.sh)
erps(){ ( AUTO_INSTALL=$1 LOCALE=zh_CN.UTF-8 KEYBOARD=cn TIMEZONE=Asia/Shanghai; . /src/image/lb/preseed.sh; preseed_write /src/image/lb/preseed.cfg.in $ER/preseed-$1; preseed_append ); }
A=$(erps yes); N=$(erps no)
ok "build: the automatic installation's menu options, US console keymap for a Chinese keyboard; the preseed with its values" '[ "$A" = "auto=true priority=critical preseed/file=/cdrom/install/preseed.cfg language=zh country=CN locale=zh_CN.UTF-8 keymap=us" ] &&
  grep -qx "d-i time/zone string Asia/Shanghai" $ER/preseed-yes && ! grep -q "@[A-Z]*@" $ER/preseed-yes'
ok "build with AUTO_INSTALL=no: a preseed all the same, with what the installed system needs and no answer" '[ "$N" = "preseed/file=/cdrom/install/preseed.cfg" ] && [ "$(cat $ER/preseed-no)" = "d-i hw-detect/load_firmware boolean false
d-i hw-detect/firmware-lookup string never
d-i partman/early_command string sh /cdrom/install/install-early.sh ask
d-i preseed/late_command string cp /cdrom/install/install-late.sh /cdrom/install/install-disk.sh /tmp && sh /tmp/install-late.sh" ]'
# the build itself (live-build, minutes and the network) cannot run here: it is only checked to use these two
ok "build: inside.sh takes the options and the preseed from preseed.sh" 'grep -qxF "CFG+=(--bootappend-install \"\$(preseed_append)\")" /src/image/lb/inside.sh &&
  grep -qx "preseed_write \$B/image/lb/preseed.cfg.in config/includes.binary/install/preseed.cfg" /src/image/lb/inside.sh'
# (read, not run: the build of the image needs live-build, root and hours; the ISO is tried by hand before a release)
rm -rf $ER
