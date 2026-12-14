# --- the stick of a site written on a USB stick of a device by the manager over SSH (usb-stick.sh, 0.4.5): a stand-in
# lsblk (a USB stick, a disk inside, the live stick this device starts from), a file in place of the stick
(
  S=/tmp/stk; rm -rf $S; mkdir -p $S/bin
  truncate -s 8M $S/sdb; truncate -s 8M $S/sdc; truncate -s 8M $S/sda; truncate -s 1M $S/sdd
  cat > $S/bin/lsblk <<'EOS'
#!/bin/bash
case "$*" in
  "-dnbpPo NAME,TRAN,TYPE,SIZE,MODEL")
    echo 'NAME="/tmp/stk/sdb" TRAN="usb" TYPE="disk" SIZE="8388608" MODEL="Ultra Fit  "'
    echo 'NAME="/tmp/stk/sda" TRAN="sata" TYPE="disk" SIZE="8388608" MODEL="SSD"'
    echo 'NAME="/tmp/stk/sdc" TRAN="usb" TYPE="disk" SIZE="8388608" MODEL="Live"'
    echo 'NAME="/tmp/stk/sdd" TRAN="usb" TYPE="disk" SIZE="1048576" MODEL="Tiny"'
    echo 'NAME="/tmp/stk/sr0" TRAN="usb" TYPE="rom" SIZE="1048576" MODEL="DVD"' ;;
  "-nrpo NAME,PKNAME,MOUNTPOINT")
    echo '/tmp/stk/sdb ' ; echo '/tmp/stk/sdb1 /tmp/stk/sdb /media/DATA'
    echo '/tmp/stk/sdc ' ; echo '/tmp/stk/sdc1 /tmp/stk/sdc /run/live/medium' ; echo '/tmp/stk/sda1 /tmp/stk/sda /' ;;
  *) echo "$4" ;;
esac
EOS
  chmod +x $S/bin/lsblk
  export PATH=$S/bin:$PATH
  $OTR/usb-stick.sh list > $S/list
  head -c 1048576 /dev/urandom > $S/body; head -c 512 /dev/urandom > $S/mbr
  cat $S/body $S/mbr | $OTR/usb-stick.sh write /tmp/stk/sdb 1048576 > $S/w.out 2>&1; echo $? > $S/w.rc
  $OTR/usb-stick.sh sum /tmp/stk/sdb $((1048576 + 512)) > $S/sum
  cat $S/mbr $S/body | sha256sum | cut -d' ' -f1 > $S/want
  head -c 512 $S/sdb | cmp -s - $S/mbr && tail -c +513 $S/sdb | head -c 1048576 | cmp -s - $S/body && echo same > $S/same
  for d in sda sdc; do echo | $OTR/usb-stick.sh write /tmp/stk/$d 512 >> $S/refused; echo "rc $?" >> $S/refused; done
  echo | $OTR/usb-stick.sh write /tmp/stk/sdd 1048576 > $S/small
  echo | $OTR/usb-stick.sh write /tmp/stk/sdb 1000 > $S/odd
)
ok "USB stick of a device: only its USB disks, never one with something mounted outside /media (the live stick) nor a disc" '[ "$(cat /tmp/stk/list)" = "$(printf "/tmp/stk/sdb\t8388608\tUltra Fit\n/tmp/stk/sdd\t1048576\tTiny")" ]'
ok "USB stick of a device: written from its second sector, its first sector last, read back the same; OK at the end" '[ "$(cat /tmp/stk/w.rc)" = 0 ] && grep -qx OK /tmp/stk/w.out && [ -f /tmp/stk/same ] && [ "$(cat /tmp/stk/sum)" = "$(cat /tmp/stk/want)" ] && grep -q "OpenThinRDP stick: /tmp/stk/sdb (8388608 bytes) written by the manager" /var/log/openthinrdp/events.log'
ok "USB stick of a device: the disk inside and the live stick refused, a stick too small or a size not in sectors too" '[ "$(grep -c "is not a USB disk this device may write" /tmp/stk/refused)" = 2 ] && grep -q "rc 3" /tmp/stk/refused && grep -qx "ERROR=the stick is too small" /tmp/stk/small && grep -qx "ERROR=a size in sectors" /tmp/stk/odd'
rm -rf /tmp/stk
