#!/bin/bash
# The preseed of the ISO's installer and the options of its boot menu (AUTO_INSTALL, build.conf). Sourced by
# image/lb/inside.sh and by the tests. Uses LOCALE, KEYBOARD, TIMEZONE, AUTO_INSTALL.
# Every image passes a preseed: with AUTO_INSTALL=no the usual questions are asked, but the commands before the
# partitioning and after the installation run all the same. Without them the disk would get the system without its
# firmware (it is in a squashfs of its own, live/firmware.squashfs) and, on a BIOS PC, without a boot loader.

# preseed_append: the kernel options of the installer's menu entries
preseed_append(){
  local L KKEY
  if [ "${AUTO_INSTALL:-yes}" != yes ]; then echo "preseed/file=/cdrom/install/preseed.cfg"; return 0; fi
  L=${LOCALE%%.*}
  # keymap= is the CONSOLE keymap of the installer, not the X11 layout of KEYBOARD (that one reaches the installed
  # system through /etc/default/keyboard, image/lb/hook.chroot): the console has no Chinese keymap, a Chinese keyboard
  # is a US one (XKB "cn" includes "us(basic)"), so it asks for us and does not fail on a name kbd does not have.
  KKEY=$KEYBOARD; case "$KKEY" in zh|cn) KKEY=us ;; esac
  echo "auto=true priority=critical preseed/file=/cdrom/install/preseed.cfg language=${L%%_*} country=${L#*_} locale=$LOCALE keymap=$KKEY"
}

# preseed_write TEMPLATE OUT: preseed.cfg from preseed.cfg.in; with AUTO_INSTALL=no only the lines the installed system
# depends on, none of the answers
preseed_write(){
  if [ "${AUTO_INSTALL:-yes}" = yes ]; then
    sed -e "s|@LOCALE@|$LOCALE|" -e "s|@KEYBOARD@|$KEYBOARD|" -e "s|@TIMEZONE@|$TIMEZONE|" "$1" > "$2"
  else
    grep -E '^d-i (hw-detect/load_firmware|hw-detect/firmware-lookup|partman/early_command|preseed/late_command) ' "$1" |
      sed 's|/install-early\.sh$|/install-early.sh ask|' > "$2"
  fi
}
