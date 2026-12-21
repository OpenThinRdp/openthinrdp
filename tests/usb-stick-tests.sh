# --- the stick of a site written on a USB stick of a device by the manager over SSH (usb-stick.sh): a stand-in
# lsblk (a USB stick, a disk inside, the live stick this device starts from), a file in place of the stick
(
  S=/tmp/stk; rm -rf $S; mkdir -p $S/bin
  truncate -s 8M $S/sdb; truncate -s 8M $S/sde; truncate -s 8M $S/sdc; truncate -s 8M $S/sda; truncate -s 1M $S/sdd
  cat > $S/bin/lsblk <<'EOS'
#!/bin/bash
case "$*" in
  "-dnbpPo NAME,TRAN,TYPE,SIZE,MODEL")
    echo 'NAME="/tmp/stk/sdb" TRAN="usb" TYPE="disk" SIZE="8388608" MODEL="Ultra Fit  "'
    echo 'NAME="/tmp/stk/sda" TRAN="sata" TYPE="disk" SIZE="8388608" MODEL="SSD"'
    echo 'NAME="/tmp/stk/sdc" TRAN="usb" TYPE="disk" SIZE="8388608" MODEL="Live"'
    echo 'NAME="/tmp/stk/sdd" TRAN="usb" TYPE="disk" SIZE="1048576" MODEL="Tiny"'
    echo 'NAME="/tmp/stk/sde" TRAN="usb" TYPE="disk" SIZE="8388608" MODEL="Lvm"'
    echo 'NAME="/tmp/stk/sr0" TRAN="usb" TYPE="rom" SIZE="1048576" MODEL="DVD"' ;;
  "-nrpo NAME,PKNAME,MOUNTPOINT")
    echo '/tmp/stk/sdb ' ; echo '/tmp/stk/sdb1 /tmp/stk/sdb /media/DATA'
    echo '/tmp/stk/sde ' ; echo '/tmp/stk/sde3 /tmp/stk/sde ' ; echo '/dev/mapper/vg-root /tmp/stk/sde3 /'   # the system on LVM: its disk is two levels up
    echo '/tmp/stk/sdc ' ; echo '/tmp/stk/sdc1 /tmp/stk/sdc /run/live/medium' ; echo '/tmp/stk/sda1 /tmp/stk/sda /' ;;
  *) echo "$3" ;;
esac
EOS
  chmod +x $S/bin/lsblk
  cat > $S/bin/udevadm <<'EOS2'
#!/bin/bash
case "$5" in */sdd) echo ID_VENDOR_ID=1234; echo ID_MODEL_ID=5678 ;; *) echo ID_VENDOR_ID=aaaa; echo ID_MODEL_ID=bbbb ;; esac
EOS2
  printf '#!/bin/bash\n[ -f /tmp/stk/busy ] && echo /media/DATA\n' > $S/bin/findmnt; printf '#!/bin/bash\nexit 1\n' > $S/bin/umount
  chmod +x $S/bin/udevadm $S/bin/findmnt $S/bin/umount
  export PATH=$S/bin:$PATH
  $OTR/usb-stick.sh list > $S/list
  head -c 1048576 /dev/urandom > $S/body; head -c 512 /dev/urandom > $S/mbr
  : > $OTR_EVENTS
  : > $OTR_EVENTS
  cat $S/body $S/mbr | $OTR/usb-stick.sh write /tmp/stk/sdb 1048576 > $S/w.out 2>&1; echo $? > $S/w.rc
  $OTR/usb-stick.sh sum /tmp/stk/sdb $((1048576 + 512)) > $S/sum
  cat $S/mbr $S/body | sha256sum | cut -d' ' -f1 > $S/want
  head -c 512 $S/sdb | cmp -s - $S/mbr && tail -c +513 $S/sdb | head -c 1048576 | cmp -s - $S/body && echo same > $S/same
  for d in sda sdc; do echo | $OTR/usb-stick.sh write /tmp/stk/$d 512 >> $S/refused; echo "rc $?" >> $S/refused; done
  echo | $OTR/usb-stick.sh write /tmp/stk/sdd 1048576 > $S/small
  echo | $OTR/usb-stick.sh write /tmp/stk/sdb 1000 > $S/odd
  # a disk passed whole to Windows (USB_REDIRECT) is not listed nor written; USB_LOCAL keeps it here again
  cp -a "$OTR_CONF" $S/conf.keep 2>/dev/null
  printf 'USB_REDIRECT=1234:5678\n' > "$OTR_CONF"; $OTR/usb-stick.sh list > $S/list-redir
  echo | $OTR/usb-stick.sh write /tmp/stk/sdd 512 > $S/redir-write 2>&1; echo $? >> $S/redir-write
  printf 'USB_REDIRECT=1234:5678\nUSB_LOCAL=1234:5678\n' > "$OTR_CONF"; $OTR/usb-stick.sh list > $S/list-local
  if [ -f $S/conf.keep ]; then cp -a $S/conf.keep "$OTR_CONF"; else : > "$OTR_CONF"; fi
  # an input that stops early: an error, and no table written
  head -c 1000 /dev/urandom | $OTR/usb-stick.sh write /tmp/stk/sdb 1048576 > $S/short 2>&1; echo $? >> $S/short
  # something of the stick that cannot be unmounted: nothing is written
  cp $S/sdb $S/sdb.before; touch $S/busy
  head -c 1048576 /dev/urandom | cat - $S/mbr | $OTR/usb-stick.sh write /tmp/stk/sdb 1048576 > $S/busy-write 2>&1; echo $? >> $S/busy-write
  # an umount that says yes while the partition is still mounted: looked at again, refused all the same
  printf '#!/bin/bash\nexit 0\n' > $S/bin/umount; touch $S/busy
  head -c 1048576 /dev/urandom | cat - $S/mbr | $OTR/usb-stick.sh write /tmp/stk/sdb 1048576 > $S/lie-write 2>&1; echo $? >> $S/lie-write
  rm -f $S/busy
)
ok "USB stick of a device: only its USB disks, never one with something mounted outside /media (the live stick, a system on LVM through its mapper device) nor a disc" '[ "$(cat /tmp/stk/list)" = "$(printf "/tmp/stk/sdb\t8388608\tUltra Fit\n/tmp/stk/sdd\t1048576\tTiny")" ]'
ok "USB stick of a device: written from its second sector, its first sector last, read back the same; OK at the end" '[ "$(cat /tmp/stk/w.rc)" = 0 ] && grep -qx OK /tmp/stk/w.out &&
  [ -f /tmp/stk/same ] && [ "$(cat /tmp/stk/sum)" = "$(cat /tmp/stk/want)" ] && grep -q "OpenThinRDP stick: /tmp/stk/sdb (8388608 bytes) written by the manager" $OTR_EVENTS'
ok "USB stick of a device: the disk inside and the live stick refused, a stick too small or a size not in sectors too" '[ "$(grep -c "is not a USB disk this device may write" /tmp/stk/refused)" = 2 ] &&
  grep -q "rc 3" /tmp/stk/refused && grep -qx "ERROR=the stick is too small" /tmp/stk/small && grep -qx "ERROR=a size in sectors" /tmp/stk/odd'
ok "USB stick of a device: a disk passed whole to Windows (USB_REDIRECT) is not listed and not written; kept here by USB_LOCAL it is" '[ "$(cat /tmp/stk/list-redir)" = "$(printf "/tmp/stk/sdb\t8388608\tUltra Fit")" ] &&
  grep -q "is not a USB disk this device may write" /tmp/stk/redir-write && tail -1 /tmp/stk/redir-write | grep -qx 3 && [ "$(cat /tmp/stk/list-local)" = "$(cat /tmp/stk/list)" ]'
ok "USB stick of a device: an input that stops early is an error naming the bytes that arrived, never an OK" 'grep -qx "ERROR=only 1000 of 1048576 bytes arrived for /tmp/stk/sdb" /tmp/stk/short && ! grep -qx OK /tmp/stk/short && tail -1 /tmp/stk/short | grep -qx 5'
ok "USB stick of a device: something of the stick that cannot be unmounted stops the write before anything is written" 'grep -q "ERROR=/tmp/stk/sdb is in use and cannot be unmounted" /tmp/stk/busy-write &&
  tail -1 /tmp/stk/busy-write | grep -qx 6 && cmp -s /tmp/stk/sdb /tmp/stk/sdb.before &&
  grep -q "cannot be unmounted" /tmp/stk/lie-write && tail -1 /tmp/stk/lie-write | grep -qx 6 && cmp -s /tmp/stk/sdb /tmp/stk/sdb.before'
rm -rf /tmp/stk
