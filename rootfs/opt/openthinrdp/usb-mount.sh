#!/bin/bash
# Mount USB sticks and disks in /media/<label> (started by udev, 70-openthinrdp-usb-mount.rules) with
# USB_MODE=disks, and with auto when the device is only storage (lib/usb.sh): FreeRDP (/drive:hotplug,*) then
# shows them in Windows, also when plugged in during a session. In "all" mode, and for a device that goes whole
# with auto, the storage goes to Windows with the device and nothing is mounted here.
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/usb.sh
DEV=/dev/$1
grep -q "^$DEV " /proc/mounts && exit 0 # both "add" and "change" arrive: no double mount
TYPE=$(blkid -o value -s TYPE "$DEV" 2>/dev/null)
[ -n "$TYPE" ] || exit 0
usb_mount_here "$(usb_of_block "$1")" || exit 0
# devices passed whole to Windows (USB_REDIRECT): Windows uses them, not mounted here
usb_redirected "$(usb_dev_id "$DEV")" && exit 0
LABEL=$(blkid -o value -s LABEL "$DEV" 2>/dev/null | tr -c 'A-Za-z0-9._-' '_' | sed 's/_*$//')
# a label that is not one safe name for a path ("..", a leading dot) would mount outside /media: the device name instead
otr_name_ok "$LABEL" || LABEL="USB-$1"
MP="/media/$LABEL"
grep -q " $MP " /proc/mounts && MP="/media/$LABEL-$1"
KU=$(id -u "$OTR_KIOSK_USER" 2>/dev/null || echo 1000)
KG=$(id -g "$OTR_KIOSK_USER" 2>/dev/null || echo 1000)
# only the file systems of sticks, disks and discs, and never a program, a device node or a set-user-ID file from them
# (a stick formatted ext4 with a root shell on it would be root for anyone at the device)
SAFE=nosuid,nodev,noexec
case "$TYPE" in
  vfat | exfat) OPT="$SAFE,uid=$KU,gid=$KG,umask=022,utf8,flush" ;;
  # NTFS is read by the kernel driver (ntfs3), a parser of a file system written by anyone: accepted, as sticks from
  # Windows PCs are often NTFS; nosuid,nodev,noexec limit what a bad image can do with the files, not the parser
  ntfs | ntfs3)
    TYPE=ntfs3
    OPT="$SAFE,uid=$KU,gid=$KG,umask=022"
    ;;
  iso9660 | udf) OPT="$SAFE,ro" ;;
  *)
    ev "USB storage $1 ($TYPE, $LABEL) not mounted: only FAT, exFAT, NTFS and discs (ISO 9660, UDF)"
    exit 0
    ;;
esac
mkdir -p "$MP"
# systemd-mount: the mount lives outside udev and goes away by itself when the stick is removed
systemd-mount --no-block --collect -t "$TYPE" ${OPT:+-o "$OPT"} "$DEV" "$MP"
ev "USB storage $1 ($TYPE, $LABEL) mounted on $MP"
