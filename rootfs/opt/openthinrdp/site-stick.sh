#!/bin/bash
# The site on the stick: the manager writes the ISO onto a USB stick and puts the files of its site after the image,
# on a small partition of their own (MBR type 0xda, no file system: Windows offers neither to open nor to format it),
# as a tar whose first member is OPENTHINRDP-SITE. The files are those of image/site, the same names: site.conf,
# smb.cred, ca/*.crt, update-key.asc, update-key-mldsa.pem, authorized_keys. Nothing else is ever taken from it.
# The live system takes them at its start when they changed (the stick written again), before the secrets and the
# settings are read; the installation takes them onto the disk. The settings partition (persist.sh) keeps them after.
# The card of a Raspberry Pi has that partition too (image/rpi/inside.sh), and its system takes them the same way.
# Trust: the stick is trusted like whoever holds it: nothing on it is signed, and it can replace the update keys and
# the SSH keys allowed in (authorized_keys). That is the purpose of a site stick (a new device takes its site, and its
# keys, from the stick it starts from). Whoever can write this stick, or plug one into the device, can therefore decide
# what the device trusts: keep the stick as the key of the site. The event log says how many files were taken.
#   site-stick.sh              at boot (openthinrdp-site-stick.service), live system and Raspberry Pi only
#   site-stick.sh import DEV   at the end of the installation (install-finish.sh): DEV = the device the installer read
#                              the image from; onto IMP_ROOT (the tests) or /
#   site-stick.sh apply FILE   a tar (or a partition) given by hand, onto IMP_ROOT or / (the tests)
. /opt/openthinrdp/lib/common.sh
R=${IMP_ROOT:-}
MAGIC=OPENTHINRDP-SITE
# the names taken, and nothing else: no path out of /etc/openthinrdp, no link, no device
NAMES="^($MAGIC|site\\.conf|smb\\.cred|update-key\\.asc|update-key-mldsa\\.pem|authorized_keys"
NAMES+="|ca/|ca/[A-Za-z0-9._-]{1,80}\\.crt)\$"

# part_type DISK N: the type of partition N (1-4) in the MBR of DISK, two hex digits
part_type() { od -An -tx1 -j $((446 + 16 * ($2 - 1) + 4)) -N1 "$1" 2>/dev/null | tr -d ' \n'; }
# is_site FILE: FILE (a partition or a tar) starts with the tar member OPENTHINRDP-SITE
is_site() { [ "$(head -c 100 "$1" 2>/dev/null | tr -d '\0')" = "$MAGIC" ]; }
# site_part DISK: the partition of the site on DISK (type da, starting with the mark), if there is one
site_part() {
  local p n
  for p in $(lsblk -lnpo NAME "$1" 2>/dev/null | tail -n +2); do
    n=${p##*[!0-9]}
    [ -n "$n" ] && [ "$n" -le 4 ] && [ "$(part_type "$1" "$n")" = da ] && is_site "$p" && {
      echo "$p"
      return 0
    }
  done
  return 1
}
# disk_of DEV: the disk a partition belongs to (an ISO written to a stick may also be mounted from the disk itself)
disk_of() {
  local pk
  pk=$(lsblk -no PKNAME "$1" 2>/dev/null | head -1)
  echo "/dev/${pk:-${1#/dev/}}"
}

# started_from: the device of the stick a live system started from, or of the card of a Raspberry Pi, whose image is
# the installed system (it alone has openthinrdp-growroot); nothing on an installed PC
started_from() {
  if [ -e /usr/local/sbin/openthinrdp-growroot ]; then
    findmnt -no SOURCE /
  elif [ -d /run/live/medium ] && ! otr_installed; then
    findmnt -no SOURCE /run/live/medium
  fi 2>/dev/null
}

# extract SRC DIR: the files of the site out of SRC (a partition or a tar) into DIR, only when every member is a regular
# file (or the folder ca) with a name of the list. SRC is read once, into a file of root: the list that is checked and
# the files that are taken come from the same bytes (a stick that answered otherwise the second time gives nothing)
extract() {
  local copy r
  copy=$(mktemp -p /run openthinrdp-site.XXXXXX) || return 1
  extract_copy "$1" "$2" "$copy"
  r=$?
  rm -f "$copy"
  return $r
}
# extract_copy SRC DIR COPY: the same, COPY being the file of root SRC is read into
extract_copy() {
  local l c=$3
  # at most 32 MiB (the partition of the manager is 16): a longer one is not read into memory
  head -c 33554433 "$1" >"$c" 2>/dev/null || return 1
  [ "$(stat -c %s "$c")" -le 33554432 ] || return 1
  is_site "$c" || return 1
  l=$(tar -tvf "$c" 2>/dev/null) || return 1
  [ -n "$l" ] || return 1
  # "-rw-r--r-- root/root 12 2026-12-12 10:00 site.conf": the type is the first letter, the name the last field
  awk '{print substr($1, 1, 1), $NF}' <<<"$l" | while read -r t n; do
    case "$t" in -) [[ $n =~ $NAMES ]] && [ "$n" != ca/ ] ;; d) [ "$n" = ca/ ] ;; *) false ;; esac || {
      echo "$n"
      break
    }
  done | grep -q . && return 1
  tar -xf "$c" -C "$2" --no-same-owner --no-same-permissions 2>/dev/null
}

# apply_dir DIR: the files of the site onto the system (or IMP_ROOT). The folder password replaces the one there: the
# one in the TPM goes, and the secrets (secrets.sh, next) put the new one there.
apply_dir() {
  local d=$1 f n=0 e=$R/etc/openthinrdp
  [ -f "$d/$MAGIC" ] || return 1
  install -d -m 755 "$e"
  for f in site.conf update-key.asc update-key-mldsa.pem; do
    [ -f "$d/$f" ] && install -m 644 "$d/$f" "$e/$f" && n=$((n + 1))
  done
  # a PIN hash in the new site.conf is moved to its file of root at the next start (boot.sh); the one of the old site
  # goes now
  [ -f "$d/site.conf" ] && rm -f "$e/settings-pin-site"
  # the keys of the administrators are public, and sshd reads them as otradmin (AuthorizedKeysFile): 644 as in the image
  [ -f "$d/authorized_keys" ] && install -m 644 "$d/authorized_keys" "$e/authorized_keys" && n=$((n + 1))
  if [ -f "$d/smb.cred" ]; then
    rm -f "$e/sealed/smb.cred.cred" "$e/smb.cred"
    install -m 600 "$d/smb.cred" "$e/smb.cred" && n=$((n + 1))
  fi
  for f in "$d"/ca/*.crt; do
    [ -f "$f" ] || continue
    install -d -m 755 "$e/ca"
    install -m 644 "$f" "$e/ca/${f##*/}" && n=$((n + 1))
  done
  ev "site: the settings of the site taken from the stick ($n files)"
}

# take SRC: SRC extracted and applied; the mark of what was taken in $OTR_LIB/site-stick (the live system: not again)
take() {
  local t r=1
  t=$(mktemp -d)
  if extract "$1" "$t"; then
    apply_dir "$t" && r=0
  else ev "site: the partition of the site on the stick holds other files: nothing taken"; fi
  rm -rf "$t"
  return $r
}

case "${1:-}" in
  import)
    [ -b "${2:-}" ] || exit 0
    p=$(site_part "$(disk_of "$2")") || exit 0
    take "$p"
    exit 0
    ;;
  apply)
    take "${2:-}"
    exit $?
    ;;
esac
src=$(started_from)
case "$src" in /dev/sd* | /dev/nvme* | /dev/mmcblk* | /dev/vd*) ;; *) exit 0 ;; esac
udevadm settle -t 5 >/dev/null 2>&1
p=$(site_part "$(disk_of "$src")") || exit 0
# the partition is small (16 MiB, read up to 32): its hash says whether the stick was written again since the last start
h=$(head -c 33554433 "$p" | sha256sum | cut -d' ' -f1)
[ "$(cat "$OTR_LIB/site-stick" 2>/dev/null)" = "$h" ] && exit 0
mkdir -p "$OTR_LIB"
take "$p" && echo "$h" >"$OTR_LIB/site-stick"
exit 0
