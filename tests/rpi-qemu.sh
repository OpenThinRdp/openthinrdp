#!/bin/bash
# The Raspberry Pi image (image/build-rpi.sh) booted in QEMU, without a board: the same SD card image, kernel of the
# Pi 4, initramfs, device tree and command line (from its firmware partition), on QEMU's "raspi4b" machine, with a
# USB network adapter (the Pi's own Ethernet, HDMI and video engine are not emulated: see docs/arm.md).
# Needs qemu-system-arm (10 or later), mtools, device-tree-compiler, python3. Emulated (TCG) on a PC: the first boot
# takes a few minutes.
#   tests/rpi-qemu.sh start <image.img.gz|image.img> <work folder> [extra GB for the SD card]
#   tests/rpi-qemu.sh shot <work folder> <file.png>       screenshot of the virtual screen
#   tests/rpi-qemu.sh ssh <work folder> <key> [command]   as otradmin (SSH=on and the key in the image)
#   tests/rpi-qemu.sh wait <work folder> <key> [seconds]  until SSH answers (default 900 s), else exit 1
#   tests/rpi-qemu.sh wait-boot <work folder> [seconds]   until serial.log shows the boot marker (900 s), else 1
#                                    (marker: BOOT_MARKER, an extended regex; default: login prompt, multi-user target)
#   tests/rpi-qemu.sh stop <work folder>
# The serial console goes to <work folder>/serial.log; SSH of the guest is on 127.0.0.1:<port in work folder/port>.
set -euo pipefail
cmd=${1:-}
W=${3:-}
[ "$cmd" = start ] || W=${2:-}
usage() {
  cat <<'USAGE'
The Raspberry Pi image (image/build-rpi.sh) booted in QEMU, without a board: the same SD card image, kernel of the
Pi 4, initramfs, device tree and command line (from its firmware partition), on QEMU's "raspi4b" machine, with a
USB network adapter (the Pi's own Ethernet, HDMI and video engine are not emulated: see docs/arm.md).
Needs qemu-system-arm (10 or later), mtools, device-tree-compiler, python3. Emulated (TCG) on a PC: the first boot
takes a few minutes.
  tests/rpi-qemu.sh start <image.img.gz|image.img> <work folder> [extra GB for the SD card]
  tests/rpi-qemu.sh shot <work folder> <file.png>       screenshot of the virtual screen
  tests/rpi-qemu.sh ssh <work folder> <key> [command]   as otradmin (SSH=on and the key in the image)
  tests/rpi-qemu.sh wait <work folder> <key> [seconds]  until SSH answers (default 900 s), else exit 1
  tests/rpi-qemu.sh wait-boot <work folder> [seconds]   until serial.log shows the boot marker (900 s), else 1
                                   (marker: BOOT_MARKER, an extended regex; default: login prompt, multi-user target)
  tests/rpi-qemu.sh stop <work folder>
The serial console goes to <work folder>/serial.log; SSH of the guest is on 127.0.0.1:<port in work folder/port>.
USAGE
  exit 2
}
[ -n "$W" ] || usage
hmp() { python3 - "$W/monitor.sock" "$1" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); time.sleep(0.3); s.recv(65536)
s.sendall((sys.argv[2] + "\n").encode()); time.sleep(1.5); print(s.recv(65536).decode(errors="replace"))
PY
}
case "$cmd" in
  start)
    IMG=$2
    mkdir -p "$W"
    D=$W/disk.img
    # a QEMU of this folder that still runs owns the disk: not started twice on it
    p=$(cat "$W/qemu.pid" 2>/dev/null || true)
    if [ -n "$p" ] && [ "$(cat /proc/$p/comm 2>/dev/null)" = qemu-system-aar ]; then
      echo "already running in $W (pid $p): stop it first" >&2; exit 1
    fi
    case "$IMG" in *.gz) gzip -dc "$IMG" >"$D" ;; *) cp --sparse=always "$IMG" "$D" ;; esac
    # a larger "SD card", its size a power of two as QEMU wants: the first boot grows the root partition to it
    # (openthinrdp-growroot)
    size=$(($(stat -c %s "$D") + ${4:-0} * 1024 * 1024 * 1024))
    card=$((1024 * 1024 * 1024))
    while [ $card -lt $size ]; do card=$((card * 2)); done
    truncate -s $card "$D"
    # kernel, initramfs, device tree and command line from the FAT partition (the first of the table)
    OFF=$(python3 -c 'import struct,sys; d=open(sys.argv[1],"rb").read(512); print(struct.unpack("<I", '\
'd[454:458])[0]*512)' "$D")
    [ "$OFF" -gt 0 ] || {
      echo "no first partition in $D" >&2; exit 1
    }
    for f in kernel8.img initramfs8 bcm2711-rpi-4-b.dtb overlays/disable-bt.dtbo cmdline.txt; do
      mcopy -o -i "$D@@$OFF" "::$f" "$W/" || {
        echo "no $f on the first partition of $D" >&2; exit 1
      }
    done
    # what the firmware of the Pi would do to the device tree: the first serial port to the console (not to
    # Bluetooth), and the USB port of QEMU's machine on
    fdtoverlay -i "$W/bcm2711-rpi-4-b.dtb" -o "$W/qemu.dtb" "$W/disable-bt.dtbo"
    fdtput -t s "$W/qemu.dtb" /soc/usb@7e980000 status okay
    fdtput -t s "$W/qemu.dtb" /soc/usb@7e980000 dr_mode host
    CMD="$(sed -e 's/console=serial0,/console=ttyAMA0,/' "$W/cmdline.txt" | tr -d '\r\n')"
    echo "command line: $CMD"
    PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
    echo "$PORT" >"$W/port"
    # the address of the adapter is a maker's one: the system calls it eth0, as the Ethernet of the Pi
    nice -n 10 qemu-system-aarch64 -M raspi4b -kernel "$W/kernel8.img" -initrd "$W/initramfs8" -dtb "$W/qemu.dtb" \
      -append "$CMD" -drive file="$D",format=raw,if=sd \
      -netdev user,id=n,hostfwd=tcp:127.0.0.1:"$PORT"-:22 -device usb-net,netdev=n,mac=00:16:3e:12:34:56 \
      -device usb-kbd -device usb-tablet \
      -display none -serial file:"$W/serial.log" -monitor unix:"$W/monitor.sock",server,nowait \
      -pidfile "$W/qemu.pid" -daemonize
    echo "started: serial $W/serial.log, ssh port $PORT"
    ;;
  shot)
    rm -f "$3"
    hmp "screendump $3 -f png" >/dev/null
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      [ -s "$3" ] && break
      sleep 1
    done
    [ -s "$3" ] || {
      echo "no screenshot written to $3" >&2; exit 1
    }
    ls -l "$3"
    ;;
  wait)
    K=$3
    N=${4:-900}
    end=$((SECONDS + N))
    while [ $SECONDS -lt $end ]; do
      "$0" ssh "$W" "$K" true 2>/dev/null && {
        echo "up after $((N - end + SECONDS)) s"; exit 0
      }
      sleep 10
    done
    echo "no SSH answer in $N s: see $W/serial.log" >&2; exit 1
    ;;
  wait-boot)
    N=${3:-900}
    end=$((SECONDS + N))
    M=${BOOT_MARKER:-login:|Reached target .*[Mm]ulti-[Uu]ser}
    while [ $SECONDS -lt $end ]; do
      grep -aqE "$M" "$W/serial.log" 2>/dev/null && {
        echo "booted after $((N - end + SECONDS)) s"; exit 0
      }
      sleep "${POLL:-5}"
    done
    echo "no boot marker ($M) in $N s: see $W/serial.log" >&2; exit 1
    ;;
  ssh)
    K=$3; shift 3
    ssh -i "$K" -p "$(cat "$W/port")" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
      -o ConnectTimeout=10 otradmin@127.0.0.1 "$@"
    ;;
  stop)
    hmp quit >/dev/null 2>&1 || true
    sleep 2
    # only this QEMU (its pid file), and only if that pid is still a QEMU
    p=$(cat "$W/qemu.pid" 2>/dev/null || true)
    [ -n "$p" ] && [ "$(cat /proc/$p/comm 2>/dev/null)" = qemu-system-aar ] && kill "$p"
    rm -f "$W/qemu.pid"
    echo stopped
    ;;
  *)
    usage
    ;;
esac
