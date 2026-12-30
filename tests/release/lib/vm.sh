# The virtual machine of a scenario (one at a time, so that run.sh's -j is the number of VMs), its screen, its ssh
# and its disks while it is off. Sourced after common.sh. Uses S (folder of the scenario), KEY (throw-away ssh key).
# Only what was started here is stopped: the QEMU of $S/vm.pid, the nbd device of $NBD.
OVMF=/usr/share/OVMF
QSOCK=$(mktemp -u /tmp/otrrt.XXXXXX)
VM_PID=""
SSH_PORT=""
NBD=""
# what a scenario gives the device besides the forwards of the test machine: "ADDRESS:PORT=PORT of the test machine",
# the only places it reaches with OFFLINE set (lib/update.sh, offline_update)
GUEST_FWD=()

# vm_start [--fw bios|uefi|secureboot] [--vars FILE] [--disk FILE]... [--stick FILE] [--live-stick FILE] [--cdrom ISO]
#          [--no-reboot] [--usb FILE]... [--tpm]
# Disks are virtio, in the order given, before the CD. --stick: an image as a USB stick (read only), which starts
# first; --live-stick: the same, written to. A start from the ISO reaches no network but the test machine's forwards:
# nothing of it is sent to the project.
# Secure Boot runs without KVM: nested KVM hangs with the SMM it needs.
vm_start() {
  local fw=bios vars="" n=1 out=""
  local a=(-name otr-release -display none -vga std) accel=(-enable-kvm -cpu host -smp 4)
  vm_running && fail "a VM of this scenario is already running"
  while [ $# -gt 0 ]; do
    case $1 in
      --fw)
        fw=$2; shift
        ;;
      --vars)
        vars=$2; shift
        ;;
      --disk)
        a+=(-drive "if=none,id=d$n,file=$2,format=$(disk_format "$2")" -device "virtio-blk-pci,drive=d$n,bootindex=$n")
        n=$((n + 1)); shift
        ;;
      --usb)
        a+=(-device "qemu-xhci,id=x$n" -drive "if=none,id=u$n,file=$2,format=$(disk_format "$2")"
          -device "usb-storage,bus=x$n.0,drive=u$n,removable=on")
        n=$((n + 1)); shift
        ;;
      --tpm)
        tpm_start
        a+=(-chardev "socket,id=tpm,path=$QSOCK.tpm" -tpmdev emulator,id=t0,chardev=tpm -device tpm-tis,tpmdev=t0)
        ;;
      --stick | --live-stick)
        out=",restrict=on"
        a+=(-device qemu-xhci
          -drive "if=none,id=stick,readonly=$([ "$1" = --stick ] && echo on || echo off),file=$2,format=raw"
          -device "usb-storage,drive=stick,removable=on,bootindex=0"); shift
        ;;
      --cdrom)
        out=",restrict=on"
        a+=(-drive "if=none,id=cd,media=cdrom,readonly=on,file=$2" -device "ide-cd,drive=cd,bootindex=8"); shift
        ;;
      --no-reboot) a+=(-no-reboot) ;;
      --tablet) a+=(-device qemu-xhci,id=tab -device usb-tablet,bus=tab.0) ;; # a pointer that goes where told
      *) fail "vm_start: unknown option $1" ;;
    esac
    shift
  done
  [ "$fw" = bios ] || vm_firmware "$fw" "$vars"
  [ -z "${OFFLINE-}" ] || out=",restrict=on"
  SSH_PORT=$(free_port)
  local forward="user,id=n0$out,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22"
  # github.com of a scenario with a web server of its own (lib/update.sh)
  [ -z "${GITHUB_PORT-}" ] || forward+=",guestfwd=tcp:10.0.2.100:443-cmd:nc 127.0.0.1 $GITHUB_PORT"
  local f
  for f in "${GUEST_FWD[@]}"; do forward+=",guestfwd=tcp:${f%=*}-cmd:nc 127.0.0.1 ${f#*=}"; done
  a+=(-netdev "$forward" -device e1000,netdev=n0,id=nic0)
  vm_launch 2048
  say "VM started ($fw, pid $VM_PID)"
}
# vm_firmware FW VARS: UEFI or Secure Boot added to the arguments of vm_start (its a and accel)
vm_firmware() {
  local fw=$1 vars=$2 code=OVMF_CODE_4M.fd empty=OVMF_VARS_4M.fd
  if [ "$fw" = secureboot ]; then
    code=OVMF_CODE_4M.secboot.fd
    empty=OVMF_VARS_4M.ms.fd
    accel=(-accel tcg,thread=multi -cpu max -smp 4)
    a+=(-machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on)
  else a+=(-machine q35); fi
  [ -n "$vars" ] || fail "vm_start: --vars needed with $fw"
  [ -f "$vars" ] || cp "$OVMF/$empty" "$vars"
  a+=(-drive "if=pflash,format=raw,unit=0,readonly=on,file=$OVMF/$code"
    -drive "if=pflash,format=raw,unit=1,file=$vars")
}
# vm_launch MEMORY_MB: QEMU started with those arguments, its control socket waited for
vm_launch() {
  rm -f "$QSOCK"
  qemu-system-x86_64 "${accel[@]}" -m "$1" "${a[@]}" -qmp "unix:$QSOCK,server,nowait" -serial "file:$S/serial.log" \
    </dev/null >>"$S/qemu.log" 2>&1 &
  VM_PID=$!
  echo "$VM_PID" >"$S/vm.pid"
  waitfor 20 test -S "$QSOCK" || fail "QEMU did not start: $(tail -3 "$S/qemu.log")"
}

disk_format() { case $1 in *.raw | *.img) echo raw ;; *) echo qcow2 ;; esac; }
# tpm_start: a TPM 2.0 of this scenario, its state kept in $S from one start to the next
tpm_start() {
  mkdir -p "$S/tpm"
  rm -f "${QSOCK:?}.tpm"
  swtpm socket --tpm2 --tpmstate "dir=$S/tpm" --ctrl "type=unixio,path=$QSOCK.tpm" --terminate >>"$S/swtpm.log" 2>&1 &
  BG+=($!)
  waitfor 20 test -S "$QSOCK.tpm" || notrun "swtpm did not start"
}
vm_running() { [ -n "$VM_PID" ] && kill -0 "$VM_PID" 2>/dev/null; }
vm_stopped() { ! vm_running; }
qmp() { python3 "$LIB/qmp.py" "$QSOCK" "$@"; }
# vm_cut: the power goes, nothing is flushed by the guest
vm_cut() {
  vm_running && kill -9 "$VM_PID"
  wait "$VM_PID" 2>/dev/null
  VM_PID=""
  ssh_drop
  say "power cut"
}
# slow_stop: what held the shutdown, from the journal on the disk: systemd says it when it gives up, after 90 seconds
slow_stop() {
  waitfor 60 vm_stopped || vm_cut
  # a scenario without an installed disk (the live stick) has no journal to read
  if [ -n "${DISK:-}" ]; then
    disk_mount "$DISK"
    sudo -n journalctl -D "$S/mnt/var/log/journal" -n 200 -o short-precise --no-pager >"$S/stop.log" 2>&1
    disk_umount
  fi
  fail "the VM did not shut down in time: $(grep -sE 'timed out|Killing|SIGKILL' "$S/stop.log" | tail -3)"
}
# vm_off [LIMIT]: the guest shuts itself down (the power button when ssh does not answer)
vm_off() {
  vm_running || return 0
  vm_ssh sudo -n systemctl poweroff >/dev/null 2>&1 || qmp system_powerdown >/dev/null 2>&1
  waitfor "${1:-90}" vm_stopped || slow_stop
  wait "$VM_PID" 2>/dev/null
  VM_PID=""
  ssh_drop
}
vm_link() { qmp set_link "{\"name\":\"nic0\",\"up\":$([ "$1" = on ] && echo true || echo false)}" >/dev/null; }
# vm_click_blue: a click in the middle of the blue (primary) button on the screen, for a VM with --tablet
vm_click_blue() {
  local at
  vm_shot button || return 1
  convert "$S/button.png" "$S/button.ppm" || return 1
  at=$(python3 "$LIB/blue.py" "$S/button.ppm") || return 1
  qmp input-send-event "{\"events\":[{\"type\":\"abs\",\"data\":{\"axis\":\"x\",\"value\":${at% *}}},
    {\"type\":\"abs\",\"data\":{\"axis\":\"y\",\"value\":${at#* }}}]}" >/dev/null || return 1
  sleep 1
  for down in true false; do
    qmp input-send-event "{\"events\":[{\"type\":\"btn\",\"data\":{\"button\":\"left\",\"down\":$down}}]}" >/dev/null ||
      return 1
    sleep 0.2
  done
}
# vm_key KEY...: QEMU key names; "ctrl-alt-f2" presses them together
vm_key() {
  local k keys pressed
  for k in "$@"; do
    read -ra pressed <<<"${k//-/ }"
    keys=$(printf '{"type":"qcode","data":"%s"},' "${pressed[@]}")
    qmp send-key "{\"keys\":[${keys%,}]}" >/dev/null
    sleep 0.1
  done
}
# vm_type TEXT
vm_type() {
  local i c
  for ((i = 0; i < ${#1}; i++)); do
    c=${1:i:1}
    case $c in
      [a-z0-9]) vm_key "$c" ;;
      [A-Z]) vm_key "shift-${c,}" ;;
      " ") vm_key spc ;;
      -) vm_key minus ;;
      .) vm_key dot ;;
      !) vm_key shift-1 ;;
      @) vm_key shift-2 ;;
      _) vm_key shift-minus ;;
      :) vm_key shift-semicolon ;;
      /) vm_key slash ;;
      *) fail "vm_type: no key for '$c'" ;;
    esac
  done
}
# vm_shot [NAME]: the screen as $S/NAME.png
vm_shot() {
  local f=$S/${1:-screen}
  qmp screendump "{\"filename\":\"$f.ppm\"}" >/dev/null && convert "$f.ppm" "$f.png" && rm -f "$f.ppm"
}
# vm_text: what is written on the screen (OCR of the picture enlarged, which reads the small fonts), read as scattered
# words and as one block: the first loses the menus of the installer, the second the texts of a picture
vm_text() { vm_shot ocr && convert "$S/ocr.png" -colorspace gray -resize 200% "$S/ocr2.png" &&
  for m in 11 6; do tesseract "$S/ocr2.png" - --psm "$m" 2>/dev/null; done; }
screen_has() { grep -qiE -- "$1" <<<"$(vm_text)"; } # not a pipe: grep -q would end the reading, a failure with pipefail

# ssh into the device as its administrator, one connection kept open (the firewall limits new ones)
ssh_opts() { SSH_OPTS=(-o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR
  -o ConnectTimeout=5 -o ServerAliveInterval=5 -o ControlMaster=auto -o ControlPath="$QSOCK".ssh
  -o ControlPersist=60 -i "$KEY"); }
vm_ssh() { ssh_opts && ssh "${SSH_OPTS[@]}" -p "$SSH_PORT" otradmin@127.0.0.1 "$@"; }
# vm_put LOCAL REMOTE
vm_put() { vm_ssh "cat > '$2'" <"$1"; }
ssh_drop() {
  [ -S "$QSOCK.ssh" ] && ssh -o ControlPath="$QSOCK.ssh" -O exit x >/dev/null 2>&1
  rm -f "$QSOCK.ssh"
}

# disk_mount FILE: the Linux system of the disk on $S/mnt (the VM must be off)
disk_mount() {
  local n d p
  vm_running && fail "disk_mount with the VM running"
  echo "$1" >>"$S/nbd.files"
  exec 8>/tmp/otrrt-nbd.lock
  flock 8
  sudo -n modprobe nbd max_part=8
  for n in /sys/block/nbd*; do
    [ -e "$n/pid" ] && continue
    d=/dev/${n##*/}
    # one free device is tried once: what failed on one fails on all, and each try may leave a device connected.
    # (8>&-: the server qemu-nbd leaves behind must not hold the lock)
    if sudo -n qemu-nbd -f "$(disk_format "$1")" -c "$d" "$1" 8>&- 2>"$S/nbd.err"; then
      NBD=$d
    elif [ -e "$n/pid" ]; then sudo -n qemu-nbd -d "$d" >/dev/null; fi
    break
  done
  flock -u 8
  [ -n "$NBD" ] || fail "no nbd device for $1: $(head -1 "$S/nbd.err" 2>/dev/null || echo "none is free")"
  waitfor 20 root_part || fail "no Linux partition on $1"
  p=$(root_part)
  mkdir -p "$S/mnt"
  sudo -n mount "$p" "$S/mnt" || fail "cannot mount $p"
}
root_part() {
  local p
  for p in "$NBD"p*; do
    [ "$(sudo -n blkid -o value -s TYPE "$p" 2>/dev/null)" = ext4 ] && {
      echo "$p"; return 0
    }
  done; return 1
}
disk_umount() {
  mountpoint -q "$S/mnt" && sudo -n umount "$S/mnt"
  [ -z "$NBD" ] || {
    sudo -n qemu-nbd -d "$NBD" >/dev/null
    waitfor 20 test ! -e "/sys/block/${NBD##*/}/pid"
    NBD=""
  }
}
# disk_access FILE [SETTING=VALUE]...: ssh with the throw-away key, and these settings, written while the VM is off
# (in the place of those of the image's own site file: the first line of a setting is the one that counts)
disk_access() {
  local f=$1; shift
  disk_mount "$f"
  sudo -n install -m 644 "$KEY.pub" "$S/mnt/etc/openthinrdp/authorized_keys"
  local site=$S/mnt/etc/openthinrdp/site.conf
  [ ! -f "$site" ] || sudo -n sed -i -E "/^($(printf '%s\n' SSH=on "$@" | cut -d= -f1 | paste -sd '|'))=/d" "$site"
  printf '%s\n' SSH=on ANON_STATS=off "$@" | sudo -n tee -a "$site" >/dev/null
  no_stats "$S/mnt"
  disk_umount
}
# no_stats ROOT: the system of a test disk sends nothing to the real project, whatever its settings (SIGNIN=pin and
# older versions send also with ANON_STATS=off): PostHog's name leads to the VM itself
no_stats() { echo '127.0.0.1 eu.i.posthog.com' | sudo -n tee -a "$1/etc/hosts" >/dev/null; }
# overlay BASE FILE: a disk of this scenario over an installed one
overlay() { qemu-img create -q -f qcow2 -b "$1" -F qcow2 "$2"; }
