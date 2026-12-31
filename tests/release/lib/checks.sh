# What a healthy thin client looks like, checked in the running VM. Sourced after vm.sh.

gssh() { vm_ssh "$@" 2>/dev/null; }
booted() { case "$(gssh systemctl is-system-running)" in running | degraded) true ;; *) false ;; esac; }

# signin_screen [LIMIT WORDS]: the sign-in screen is really there: a picture with its words, in any language unless said
# (judged from outside, not by what runs)
signin_screen() {
  local words=${2:-'sign.?in|remote desktop|desktop remoto|accedi'}
  need "${1:-270}" "the sign-in screen drawn (picture and words)" screen_has "$words"
}

# journal_clean: no error in the journal of this start that is not in the list, each with its reason
journal_clean() {
  local out
  gssh sudo -n journalctl -b -p err --no-pager -o short -q >"$S/journal-err.txt" || fail "the journal could not be read"
  out=$(grep -vE -f <(
    grep -vE '^(#|$)' "$REL/journal-allowed.txt"
    echo "${JOURNAL_ALSO:-^$}"
  ) "$S/journal-err.txt")
  [ $? -le 1 ] || fail "the journal could not be compared with journal-allowed.txt"
  [ -z "$out" ] || {
    echo "$out" | head -30
    echo "--- who said it:"
    gssh sudo -n journalctl -b -p err --no-pager -o verbose -q | grep -E "^ +(MESSAGE|_CMDLINE|_SYSTEMD_CGROUP)=" |
      head -18
    echo "--- what came before:"
    gssh sudo -n journalctl -b --no-pager -q |
      grep -m1 -B8 -F -- "$(echo "$out" | head -1 | sed 's/^.* [^ ]*\[[0-9]*\]: //')"
    fail "errors in the journal not in journal-allowed.txt: $(echo "$out" | head -1 | cut -c1-160)"
  }
  say "ok: no unexpected error in the journal"
}

# no_failed_units [COMMAND]: asked over COMMAND, the ssh of the VM of the scenario unless said
no_failed_units() {
  local failed unit
  failed=$("${1:-gssh}" systemctl --failed --no-legend --plain) || fail "the units could not be asked"
  [ -z "$failed" ] || {
    # why, in the log of the scenario
    for unit in $(echo "$failed" | awk '{print $1}'); do "${1:-gssh}" sudo -n journalctl -b --no-pager -n 40 -u "$unit"; done
    fail "failed units: $(echo "$failed" | awk '{print $1}' | paste -sd ' ')"
  }
  say "ok: no failed unit"
}

# healthy FW: after a start: sign-in screen, no failed unit, clean journal, firmware and boot loader where they must be
healthy() {
  local fw=$1
  signin_screen
  need 180 "the start finished" booted
  no_failed_units
  journal_clean
  # by name, as a broker or a mirror is: addresses alone would not show a device that resolves nothing
  # (a scenario with no way to the Internet has no public name to resolve)
  [ -n "${OFFLINE-}" ] || need 60 "a public name resolves" gssh "getent ahosts deb.debian.org"
  case $fw in
    bios)
      check "started by the BIOS" gssh "test ! -d /sys/firmware/efi"
      check "grub-pc installed" gssh "dpkg -s grub-pc | grep -q 'ok installed'"
      check "the EFI chain removed" absent "dpkg -s shim-signed | grep -q 'ok installed'" gssh
      ;;
    *)
      check "started by UEFI" gssh "test -d /sys/firmware/efi"
      check "the signed boot chain on the EFI partition" \
        gssh "sudo -n ls /boot/efi/EFI/debian/shimx64.efi /boot/efi/EFI/debian/grubx64.efi"
      if [ "$fw" = secureboot ]; then
        check "Secure Boot is on" gssh "mokutil --sb-state | grep -qi 'SecureBoot enabled'"
      fi
      ;;
  esac
}
