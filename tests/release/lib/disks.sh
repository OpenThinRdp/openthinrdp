# Which disk the installer takes (image/lb/install-early.sh). Sourced after install.sh.

# other_system FILE: a disk with a pretend other system on it (a partition, a file system, files)
other_system(){
  truncate -s 4G "$1"
  echo 'label: dos
,,83,*' | /usr/sbin/sfdisk -q "$1" || fail "no pretend disk"
  disk_mount "$1" 2>/dev/null && disk_umount
  local d=$S/other; mkdir -p "$d/Windows"; head -c 8M /dev/urandom > "$d/Windows/system.bin"
  /usr/sbin/mkfs.ext4 -q -F -E offset=1048576 -d "$d" "$1" 3000M || fail "no pretend file system"
}
sum_of(){ sha256sum "$1" | cut -c1-64; }
# installed_here FILE: an OpenThinRDP system is on the disk
installed_here(){ disk_mount "$1"; local v; v=$(cat "$S/mnt/opt/openthinrdp/VERSION" 2>/dev/null); disk_umount; [ -n "$v" ]; }
