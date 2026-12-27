# Two scripts that run as root before anything else: the copy of a live stick into memory (image/live-toram.sh, in
# the initramfs) and the growth of the Raspberry Pi's root partition at its first start
# (image/rpi/openthinrdp-growroot). Both run here with stand-ins for the commands that mount and write. Sourced by
# run-tests.sh (ok).
BI=$(mktemp -d)
mkdir -p "$BI/lb" "$BI/medium/live" "$BI/bin"
printf '# live-boot\nVerify_checksums ()\n{\n\techo "checksums $1" >> "$CALLS"; return ${CKRC:-0}\n}\n' \
  >$BI/lb/0030-verify-checksums
head -c 4194304 /dev/zero >$BI/medium/live/filesystem.squashfs
echo fw >$BI/medium/live/firmware.squashfs
# toram MEMTOTAL-KB [CMDLINE] : live-boot's step as the initramfs runs it (sh), then where the images are read from
# the copies under test, their places changed to stand-ins
cp /src/image/live-toram.sh /src/image/rpi/openthinrdp-growroot "$BI/"
const "$BI/live-toram.sh" OTR_LIVE_BOOT "$BI/lb"
const "$BI/live-toram.sh" OTR_MEMINFO "$BI/meminfo"
const "$BI/live-toram.sh" OTR_RAM "$BI/ram"
const "$BI/openthinrdp-growroot" SYS "$BI/sys"
const "$BI/openthinrdp-growroot" GROWFS "$BI/bin/growfs"
cat >$BI/toram.sh <<'S'
mount(){ echo "mount $*" >> "$CALLS"; return ${MOUNTRC:-0}; }
umount(){ echo "umount $*" >> "$CALLS"; }
cp(){ echo "cp $*" >> "$CALLS"; [ -n "${CPFAIL:-}" ] && return 1; command cp "$@"; }
ln(){ [ -n "${LNFAIL:-}" ] && return 1; command ln "$@"; }
. ${0%/*}/live-toram.sh
livefs_root=before
Verify_checksums "$MEDIUM"; rc=$?
echo "rc=$rc root=$livefs_root"
S
toram() {
  rm -rf "$BI/ram"
  : >$BI/calls
  echo "MemTotal:        $1 kB" >$BI/meminfo
  TR=$(CALLS=$BI/calls MEDIUM=$BI/medium LIVE_BOOT_CMDLINE="boot=live ${2:-}" sh "$BI/toram.sh" 2>$BI/err)
}
# the system is 4096 KiB: 2625536 is the least memory that copies it (2.5 GiB left for the session)
toram 2625536
ok "toram: enough memory: system copied, other images linked, live-boot reads from the copy; its own check first" \
  '[ "$TR" = "rc=0 root=$BI/ram" ] && [ "$(head -1 $BI/calls)" = "checksums $BI/medium" ] &&
  grep -qx "mount -t tmpfs -o size=20480k,mode=0755 tmpfs $BI/ram" $BI/calls &&
    cmp -s $BI/ram/live/filesystem.squashfs $BI/medium/live/filesystem.squashfs &&
    [ ! -L $BI/ram/live/filesystem.squashfs ] &&
  [ "$(readlink $BI/ram/live/firmware.squashfs)" = "$BI/medium/live/firmware.squashfs" ]'
toram 2625535
ok "toram: not memory enough: nothing mounted or copied, the stick is read" '[ "$TR" = "rc=0 root=before" ] &&
  none "^mount\|^cp" $BI/calls'
for c in otr.toram=off toram toram=filesystem.squashfs; do
  toram 8000000 "$c"
  ok "toram: off with $c on the kernel line" '[ "$TR" = "rc=0 root=before" ] && none "^mount\|^cp" $BI/calls'
done
CPFAIL=1
export CPFAIL
toram 8000000
unset CPFAIL
ok "toram: a copy that fails leaves the stick as the source, the memory freed, said" '[ "$TR" = "rc=0 root=before" ] &&
  grep -qx "umount $BI/ram" $BI/calls && grep -q "it starts from the stick" $BI/err'
LNFAIL=1
export LNFAIL
toram 8000000
unset LNFAIL
ok "toram: an image of the stick that cannot be linked: not a copy without it, the stick is read" \
  '[ "$TR" = "rc=0 root=before" ] && grep -qx "umount $BI/ram" $BI/calls'
MOUNTRC=1
export MOUNTRC
toram 8000000
unset MOUNTRC
ok "toram: no memory file system: the stick is read, nothing copied" '[ "$TR" = "rc=0 root=before" ] &&
  none "^cp" $BI/calls'
CKRC=3
export CKRC
toram 8000000
unset CKRC
ok "toram: live-boot'\''s check failing is passed on, nothing copied" '[ "$TR" = "rc=3 root=before" ] &&
  none "^mount" $BI/calls'
rm "$BI/lb/0030-verify-checksums"
printf 'mount(){ :; }\n. ${0%%/*}/live-toram.sh\ntype Verify_checksums >/dev/null 2>&1 && echo wrapped\necho end\n' \
  >$BI/nofn.sh
ok "toram: a live-boot without that step: left alone and said, nothing defined in its place" \
  '[ "$(sh $BI/nofn.sh 2>$BI/err)" = end ] && grep -q "Verify_checksums not found" $BI/err'

# --- openthinrdp-growroot: the root on mmcblk0p2, the card larger
printf '#!/bin/sh\necho /dev/mmcblk0p2\n' >$BI/bin/findmnt
printf '#!/bin/sh\necho mmcblk0\n' >$BI/bin/lsblk
printf '#!/bin/sh\necho "sfdisk $* < $(cat)" >> "$CALLS"; exit ${SFRC:-0}\n' >$BI/bin/sfdisk
printf '#!/bin/sh\necho "partx $*" >> "$CALLS"; [ -n "$PXRC" ] && exit 1; echo $GROWN > '\
'"'"$BI"'/sys/class/block/mmcblk0p2/size"\n' >$BI/bin/partx
printf '#!/bin/sh\necho "growfs $*" >> "$CALLS"; exit ${RSRC:-0}\n' >$BI/bin/growfs
printf '#!/bin/sh\necho "systemctl $*" >> "$CALLS"\n' >$BI/bin/systemctl
chmod +x "$BI"/bin/*
# card CARD-SECTORS: partition 1 at 2048, partition 2 (the root) from 1050624 with 4194304 sectors
card() {
  rm -rf "$BI/sys"
  local p node start size
  for p in "mmcblk0 0 $1" "mmcblk0/mmcblk0p1 2048 1048576" "mmcblk0/mmcblk0p2 1050624 4194304"; do
    read -r node start size <<<"$p"
    mkdir -p "$BI/sys/class/block/$node"
    echo "$start" >"$BI/sys/class/block/$node/start"
    echo "$size" >"$BI/sys/class/block/$node/size"
  done
  rm "$BI/sys/class/block/mmcblk0/start"
  echo 2 >$BI/sys/class/block/mmcblk0/mmcblk0p2/partition
  ln -s mmcblk0/mmcblk0p2 "$BI/sys/class/block/mmcblk0p2"
}
grow() {
  : >$BI/calls
  CALLS=$BI/calls PATH=$BI/bin:$PATH SFRC=${SFRC:-0} PXRC=${PXRC:-} RSRC=${RSRC:-0} GROWN=14000000 bash \
    "$BI/openthinrdp-growroot" >$BI/out 2>&1
  GRC=$?
}
groff() { grep -qx "systemctl disable openthinrdp-growroot.service" "$BI/calls"; }
card 15523840
grow
ok "growroot: the last partition grows to the end of the card, then its file system, and the service turns itself off" \
  '[ $GRC = 0 ] &&
  [ "$(sed "s/^systemctl.*/off/" $BI/calls)" = "sfdisk -q --no-reread --no-tell-kernel -N 2 /dev/mmcblk0 < , +
partx -u --nr 2 /dev/mmcblk0
growfs /
off" ]'
card 15523840
mkdir -p "$BI/sys/class/block/mmcblk0/mmcblk0p3"
echo 6000000 >$BI/sys/class/block/mmcblk0/mmcblk0p3/start
grow
ok "growroot: a partition after the root: the table is not touched" '[ $GRC = 0 ] &&
  none "sfdisk\|partx\|growfs" $BI/calls && grep -q "not the last partition" $BI/out && groff'
card 5300000
grow
ok "growroot: under 64 MB left: table not written, file system grown in case a power loss cut it short, turned off" \
  '[ $GRC = 0 ] && none "sfdisk\|partx" $BI/calls && grep -qx "growfs /" $BI/calls && groff'
card 15523840
SFRC=1
grow
SFRC=0
ok "growroot: sfdisk fails: an error, nothing more done, tried again at the next start" '[ $GRC = 1 ] &&
  none "partx\|growfs\|systemctl" $BI/calls'
card 15523840
PXRC=1
grow
PXRC=
ok "growroot: partx fails: the file system waits for the next start, the service stays on" '[ $GRC = 1 ] &&
  none "growfs\|systemctl" $BI/calls'
card 15523840
RSRC=1
grow
RSRC=0
ok "growroot: growing the file system fails: an error, the service stays on" '[ $GRC = 1 ] &&
  none systemctl $BI/calls'
card 15523840
rm "$BI/sys/class/block/mmcblk0/size"
grow
ok "growroot: a size that cannot be read: an error, tried again at the next start, the service stays on" \
  '[ $GRC = 1 ] && none "^sfdisk\|^systemctl" $BI/calls'
printf '#!/bin/sh\nexit 32\n' >$BI/bin/lsblk
grow
ok "growroot: lsblk fails: an error, tried again at the next start, the service stays on" '[ $GRC = 1 ] &&
  exits 1 groff && none "^sfdisk\|^growfs" $BI/calls'
printf '#!/bin/sh\necho ""\n' >$BI/bin/lsblk
card 15523840
grow
ok "growroot: a root that is not a partition of a disk: nothing written, turned off" '[ $GRC = 0 ] &&
  none "sfdisk\|partx\|growfs" $BI/calls && groff'
rm -rf "$BI"

# rpi-qemu.sh wait-boot (the Raspberry Pi image booted in QEMU needs the built image: no CI runner has it, so the
# waiting is tested against a serial.log written here): the marker found ends it with 0, no marker in the time given is
# 1, a missing log too
RQ=$(mktemp -d)
printf 'kernel messages\nDebian GNU/Linux 13 openthinrdp ttyAMA0\n\nopenthinrdp login: ' >$RQ/serial.log
ok "rpi-qemu.sh wait-boot: a login prompt on the serial log is a boot" \
  'POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 10 | grep -q "^booted after"'
printf 'kernel messages\nstill starting\n' >$RQ/serial.log
ok "rpi-qemu.sh wait-boot: no boot marker in the time given is a failure, said" \
  'POLL=1 exits 1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 2 2>$RQ/err && grep -q "no boot marker" $RQ/err'
ok "rpi-qemu.sh wait-boot: a missing serial log is a failure, a marker of the caller is used" 'rm $RQ/serial.log;
  POLL=1 exits 1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 1 2>/dev/null && echo "up now" > $RQ/serial.log &&
  BOOT_MARKER="up now" POLL=1 bash /src/tests/rpi-qemu.sh wait-boot $RQ 5 >/dev/null'
rm -rf "$RQ"
