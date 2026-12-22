# limit=2400
# An image built with AUTO_INSTALL=no, on a BIOS PC, from the start to the first start: the person answers the usual
# questions, and the end of the installation still writes the boot loader. The ISO under test is changed the way
# image/lb/inside.sh builds such an image (the preseed and the menu from image/lb/preseed.sh).
scenario(){
  local iso=$S/ask.iso
  AUTO_INSTALL=no
  . "$ROOT/image/lb/preseed.sh"
  preseed_write "$ROOT/image/lb/preseed.cfg.in" "$S/preseed.cfg"
  xorriso -osirrox on -indev "$ISO" -extract /boot/grub/install_start.cfg "$S/menu.cfg" 2>/dev/null || notrun "no installer menu in the ISO"
  chmod u+w "$S/menu.cfg"
  sed -i "s|auto=true priority=critical preseed/file=.* keymap=[a-z-]*|$(preseed_append)|" "$S/menu.cfg"
  check "the menu asks the questions" eval '! grep -q "auto=true" "$S/menu.cfg"'
  xorriso -indev "$ISO" -outdev "$iso" -boot_image any replay -update "$S/preseed.cfg" /install/preseed.cfg \
    -update "$S/menu.cfg" /boot/grub/install_start.cfg >/dev/null 2>&1 || notrun "the ISO could not be rewritten"
  qemu-img create -q -f qcow2 "$S/disk.qcow2" 16G
  vm_start --fw bios --disk "$S/disk.qcow2" --stick "$iso" --no-reboot
  need 90 "the boot menu" screen_has 'shows the disk'
  vm_key i
  answer_installer
  wait "$VM_PID" 2>/dev/null; VM_PID=""
  disk_access "$S/disk.qcow2" BROKER=10.0.2.2
  vm_start --fw bios --disk "$S/disk.qcow2"
  need 180 "ssh answers" vm_ssh true
  healthy bios
  vm_off
}
# answer_installer: each question, once it is seen twice in a row: Enter keeps what the installer proposes; where it
# proposes "No" (write the changes to the disk) "Yes" is chosen; a name or a password it wants is typed. Ends when the
# installer restarts.
answer_installer(){
  local end=$((SECONDS + 1500)) t q last=""
  while vm_running; do
    [ $SECONDS -lt $end ] || fail "the installer did not finish: $(vm_text | grep . | tail -5 | paste -sd ' ')"
    t=$(vm_text | tr -s ' \n' ' ')
    case $t in
      *"Write the changes to"*) q=write ;;
      *"Root password"*) q=root ;;
      *"Re-enter password"*) q=again ;;
      *"Full name for"*) q=fullname ;;
      *"Username for your"*) q=username ;;
      *"password for the new user"*) q=password ;;
      *"Select your"*|*"Select a language"*|*"Keymap to use"*|*"Partitioning method"*|*"Select disk"*|*"Partitioning scheme"*|*"Finish partitioning"*|*"<Continue>"*) q=default ;;
      *) q="" ;;
    esac
    if [ -n "$q" ] && [ "$q" = "$last" ]; then
      say "question: $q"
      case $q in
        write) vm_key tab; vm_key ret ;;
        fullname|username) vm_type suite; vm_key ret ;;
        password|again) vm_type 'Prova-0300!'; vm_key ret ;;
        *) vm_key ret ;;
      esac
      q=""
    fi
    last=$q
    waitfor 2 vm_stopped || true
  done
}
