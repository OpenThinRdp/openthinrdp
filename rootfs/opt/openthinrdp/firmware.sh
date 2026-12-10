#!/bin/bash
# The firmware of THIS device's hardware on its disk, and no more (0.4.3, #271).
#
# The ISO carries every firmware package of Debian (1.1 GB unpacked, half of the system), so the live system runs on
# any PC. Copied as it was to a 4 GB flash disk it left little room, and the updates filled the rest (#271). So:
#   - the ISO keeps the firmware files in a squashfs of their own (live/firmware.squashfs, image/lb/inside.sh), which
#     the installer does not copy; at the end of the installation (preseed late_command) "install" takes from it the
#     packages the hardware of that device uses, plus the network and USB adapter firmware of FW_KEEP (an adapter
#     plugged in later needs its firmware to reach the network that would bring it), and removes the others from
#     dpkg's records;
#   - a device installed before 0.4.3 removes, once, the firmware packages of hardware it does not have (trim);
#   - from then on, when the kernel asks for firmware the disk does not have (hardware added later, a disk moved to
#     another PC, a device installed from the 0.4.1 ISO whose installer removed the firmware, #266) its package comes
#     from the Debian mirror, when there is a network and room on the disk;
#   - firmware removed by hand (apt purge by an administrator) never comes back by itself.
# Only packages called firmware-*, nothing else of the system.
#
# What the hardware uses: the firmware files its drivers declare (modinfo -F firmware, the same list initramfs-tools
# uses to put firmware in the initramfs), the files the kernel looked for and did not find since the start
# (journal), and the families whose drivers declare nothing (FW_RULES). Its drivers: on a running system the modules
# loaded; in the installer (whose own kernel loads few drivers, none for graphics) those the kernel of the installed
# system would load for the devices present, from their modalias. A file maps to its package through $FW_MAP, written
# when the image is built (image/lb/hook.chroot, every firmware package installed) and brought up to date here from
# dpkg: once a package is removed, dpkg forgets its files, the map does not.
#
#   firmware.sh check         openthinrdp-firmware.timer: 5 minutes after the start (the drivers of what is plugged
#                             in are loaded by then), then every hour while something is missing
#   firmware.sh missing       only what is missing (install.sh of an update)
#   firmware.sh install DIR   the end of the installation, in the installed system: DIR is firmware.squashfs mounted
#   firmware.sh map           the map from the packages installed (the image build)
#   firmware.sh needed        the packages this hardware needs, one per line (diagnostics, the tests)
. /opt/openthinrdp/lib/common.sh
. "$OTR/lib/apt.sh"

FW_MAP=${FW_MAP:-$OTR_LIB/firmware.map}
FW_BYHAND=${FW_BYHAND:-$OTR_LIB/firmware-by-hand}
FW_TRIMMED=${FW_TRIMMED:-$OTR_LIB/firmware-trimmed}
FW_MODULES=${FW_MODULES:-/proc/modules}
FW_SYS=${FW_SYS:-/sys}
FW_APT_HISTORY=${FW_APT_HISTORY:-/var/log/apt}
# FW_KVER: the kernel whose drivers count (install: the one of the installed system, not the installer's); empty =
# the modules loaded now
FW_KVER=${FW_KVER:-}
# never removed: wired and Wi-Fi adapters on USB (Realtek, MediaTek, the old Atheros sticks) and the small odds and
# ends of firmware-misc-nonfree (USB serial adapters, card readers)
FW_KEEP=${FW_KEEP:-"firmware-realtek firmware-mediatek firmware-misc-nonfree firmware-ath9k-htc firmware-carl9170 firmware-linux-free"}
# drivers that load firmware without declaring it (checked against Debian 13's kernel 6.12: none of the 494 files of
# firmware-sof-signed, of the 32 of firmware-intel-sound or of the 21 of firmware-ti-connectivity is declared by any
# module, 1 of the 1161 of firmware-cirrus): "module pattern  package"
FW_RULES='snd_sof*                      firmware-sof-signed
snd_soc_avs snd_soc_skl snd_soc_catpt snd_intel_sst_core snd_soc_sst_*  firmware-intel-sound
snd_soc_cs35l* snd_hda_scodec_cs35l* cs_dsp snd_soc_cs42l43 snd_soc_wm_adsp  firmware-cirrus
wlcore wl12xx wl18xx           firmware-ti-connectivity
nouveau                       firmware-nvidia-gsp'
# a second look at the same problem within the hour says nothing new: once per start
FW_SAID=/run/openthinrdp-firmware-said

# the firmware packages installed (the b43 "installers" are no firmware: they download it, image/lb/patch-chroot-firmware.sh)
fw_installed(){ dpkg-query -W -f '${db:Status-Status} ${Package}\n' 'firmware-*' 2>/dev/null | awk '$1 == "installed" && $2 !~ /-installer$/ {print $2}'; }
fw_is_installed(){ [ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" = installed ]; }

# fw_map_update [force]: "file<TAB>package" (a tab: some file names hold spaces) for every file of the firmware
# packages installed now, over what the map knew: a file now in another package (linux-firmware moves them between
# packages) takes its new one, files of packages removed since stay. Only when dpkg changed since.
fw_map_update(){
  [ "${1:-}" != force ] && [ -s "$FW_MAP" ] && [ "$FW_MAP" -nt /var/lib/dpkg/status ] && return 0
  local p f t; t=$(mktemp "$FW_MAP.XXXXXX") || return 1
  { for p in $(fw_installed); do
      # (the names only: in the installer the files are not on the disk yet)
      dpkg-query -L "$p" 2>/dev/null | while IFS= read -r f; do
        [[ $f == */lib/firmware/?* ]] && [ ! -d "$f" ] || continue
        f=${f#*/lib/firmware/}; f=${f%.zst}; printf 'n\t%s\t%s\n' "${f%.xz}" "$p"
      done
    done
    [ -f "$FW_MAP" ] && sed 's/^/o\t/' "$FW_MAP"; } \
  | awk -F '\t' -v OFS='\t' '$1 == "n" {print $2, $3; seen[$2] = 1; next} !($2 in seen) {print $2, $3}' | LC_ALL=C sort -u > "$t" \
  && chmod 644 "$t" && mv -f "$t" "$FW_MAP" || { rm -f "$t"; return 1; }
}

# fw_modules: the drivers of this hardware, one per line. With FW_KVER: every module that kernel would load for the
# devices present (their modalias, as udev does it) and the modules those need; else the modules loaded now
fw_modules(){
  if [ -n "$FW_KVER" ]; then
    find "$FW_SYS/devices" -name modalias -type f -exec cat {} + 2>/dev/null | sort -u \
    | while IFS= read -r a; do modprobe -S "$FW_KVER" -R "$a" 2>/dev/null; done | sort -u \
    | while IFS= read -r m; do echo "$m"; modprobe -S "$FW_KVER" --show-depends "$m" 2>/dev/null | sed -n 's|^insmod .*/\([^/]*\)\.ko.*|\1|p'; done \
    | tr - _ | sort -u
  else awk '{print $1}' "$FW_MODULES" 2>/dev/null; fi
}

# fw_needed [MODULES]: the firmware packages the hardware of this device uses, one per line (MODULES: what fw_modules
# gave, when it was already asked: in the installer that takes a modprobe per device)
fw_needed(){
  local mods m w i
  mods=$(if [ -n "${1:-}" ]; then printf '%s\n' "$1"; else fw_modules; fi | tr '\n' ' ')
  { [ -n "${mods// /}" ] && modinfo ${FW_KVER:+-k "$FW_KVER"} -F firmware $mods 2>/dev/null | sed 's/^/f\t/'
    [ -n "$FW_KVER" ] || journalctl -k -b -q --no-pager -o cat 2>/dev/null | sed -nE \
      -e 's/.*Direct firmware load for ([^ ]+) failed.*/f\t\1/p' -e 's/.*firmware: failed to load ([^ ]+).*/f\t\1/p'
    # (read -a: a pattern of FW_RULES is never expanded against the files of the current folder)
    while read -r -a w; do
      for m in $mods; do
        for (( i = 0; i < ${#w[@]} - 1; i++ )); do [[ $m == ${w[i]} ]] && { printf 'p\t%s\n' "${w[-1]}"; break 2; }; done
      done
    done <<< "$FW_RULES"
    [ -f "$FW_MAP" ] && sed 's/^/m\t/' "$FW_MAP"; } \
  | awk -F '\t' '
      # a declared name can be a pattern (brcm/brcmfmac*-pcie.*.bin): as a regular expression, * and ? within a folder
      function re(g,  i, c, o) { o = ""
        for (i = 1; i <= length(g); i++) { c = substr(g, i, 1)
          if (c == "*") o = o "[^/]*"; else if (c == "?") o = o "[^/]"; else if (index("\\^$.+()|{}[]", c)) o = o "\\" c; else o = o c }
        return "^" o "$" }
      $1 == "f" { f = $2; sub(/\.(zst|xz)$/, "", f); if (f ~ /[*?]/) glob[re(f)] = 1; else want[f] = 1; next }
      $1 == "p" { print $2; next }
      $1 == "m" { if ($2 in want) { print $3; next } for (g in glob) if ($2 ~ g) { print $3; next } }' | sort -u
}

# fw_split: KEEP and DROP, the firmware packages installed that this hardware uses (or FW_KEEP has) and the others.
# No driver found at all means something is wrong (no module list, no device seen): then everything is kept. Drivers
# found and none of them using firmware is a real answer: a virtual machine (e1000, virtio, bochs, hyperv_fb), which
# keeps FW_KEEP only (before 0.4.3 counted as "cannot be told": all of the 1.1 GB copied onto its disk).
fw_split(){
  local mods need p
  KEEP=""; DROP=""; mods=$(fw_modules)
  [ -n "$mods" ] || { for p in $(fw_installed); do KEEP="$KEEP $p"; done; return 1; }
  need=$(fw_needed "$mods")
  for p in $(fw_installed); do
    if grep -qxF "$p" <<< "$need" || [[ " $FW_KEEP " == *" $p "* ]]; then KEEP="$KEEP $p"; else DROP="$DROP $p"; fi
  done
}

# fw_purge PACKAGES: removed with apt, which takes with them what depends on them (the firmware-linux* metapackages),
# never anything else: checked first in apt's simulation
fw_purge(){
  local sim; sim=$(LC_ALL=C apt-get -s purge "$@" 2>/dev/null | awk '/^Purg /{print $2}' | grep -v '^firmware-')
  [ -z "$sim" ] || { echo "apt would take more than firmware: $(echo $sim)"; return 1; }
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 purge -y -q "$@" >/dev/null 2>&1 || { echo "the removal failed"; return 1; }
}

# fw_byhand_update: the firmware packages an administrator removed by hand (apt with "Requested-By:" in its history,
# that is through sudo; ours run as root from systemd or the installer) and did not install again since. Kept in a
# file of its own: apt's history is rotated away after a year.
fw_byhand_update(){
  local f t; t=$(mktemp "$FW_BYHAND.XXXXXX") || return 1
  { [ -f "$FW_BYHAND" ] && sed 's/^/k /' "$FW_BYHAND"
    # oldest first: history.log.12.gz ... history.log.1.gz, history.log
    for f in $(ls -1v "$FW_APT_HISTORY"/history.log* 2>/dev/null | tac); do zcat -f "$f" 2>/dev/null; done \
    | awk '/^Start-Date:/ {by = 0; n = 0} /^Requested-By:/ {by = 1}
           /^(Install|Reinstall|Upgrade|Purge|Remove):/ { l[++n] = $0 }
           /^End-Date:/ && by { for (i = 1; i <= n; i++) { a = l[i]; sub(/:.*/, "", a); s = l[i]; sub(/^[A-Za-z]+: /, "", s)
               while (match(s, /firmware-[a-z0-9.+-]+:[a-z0-9]+/)) { p = substr(s, RSTART, RLENGTH); sub(/:.*/, "", p)
                 print (a == "Purge" || a == "Remove" ? "- " : "+ ") p; s = substr(s, RSTART + RLENGTH) } } }'; } \
  | awk '$1 == "k" {k[$2] = 1; next} $1 == "-" {k[$2] = 1} $1 == "+" {delete k[$2]} END {for (p in k) print p}' | sort > "$t" \
  && mv -f "$t" "$FW_BYHAND" || { rm -f "$t"; return 1; }
}

# fw_say KEY MESSAGE: an event, once per start for the same KEY and message (the check runs every hour)
fw_say(){ grep -qxF "$1 $2" "$FW_SAID" 2>/dev/null && return 0; echo "$1 $2" >> "$FW_SAID"; ev "firmware: $2"; }

# fw_missing: the firmware the hardware uses and the disk lacks, from the Debian mirror. From trixie-backports where
# it is there, as the image takes the firmware of the newest hardware (image/lb/hook.chroot): its linux-firmware has
# files the one of trixie does not (Wi-Fi 7 of Intel). Two of them refuse to install without their license
# accepted: the image accepted it when it was built (live-build's chroot_firmware), a removal took the answer away.
fw_missing(){
  local p need miss="" hand="" kb
  need=$(fw_needed) || return 0
  fw_byhand_update
  for p in $need; do
    fw_is_installed "$p" && continue
    if grep -qxF "$p" "$FW_BYHAND" 2>/dev/null; then hand="$hand $p"; else miss="$miss $p"; fi
  done
  [ -n "$hand" ] && fw_say hand "used by this hardware but removed by hand, not installed again:$hand (apt-get install$hand)"
  [ -n "$miss" ] || return 0
  apt_update || { fw_say mirror "missing:$miss, waiting for the Debian mirror"; return 1; }
  # names the mirror does not have (a package renamed since the map was made) are left out, not the whole install
  local have=""; for p in $miss; do [ -n "$(apt-cache policy "$p" 2>/dev/null | sed -n 's/^ *Candidate: *//p' | grep -v '(none)')" ] && have="$have $p"; done
  local gone=""; for p in $miss; do [[ " $have " == *" $p "* ]] || gone="$gone $p"; done
  [ -n "$gone" ] && fw_say unknown "not in the Debian mirror:$gone"
  [ -n "$have" ] || return 0
  printf '%s\n' 'firmware-ivtv firmware-ivtv/license/accepted boolean true' \
    'firmware-ipw2x00 firmware-ipw2x00/license/accepted boolean true' | debconf-set-selections 2>/dev/null
  # (-t only when the sources have backports: a mirror of the site may not, and apt refuses an unknown release)
  local bpo=() c; c=$(. /etc/os-release 2>/dev/null; echo "${VERSION_CODENAME:-trixie}")-backports
  apt-cache policy 2>/dev/null | grep -q ",n=$c," && bpo=(-t "$c")
  kb=$(apt_need_kb install "${bpo[@]}" --no-install-recommends $have)
  [ -n "$kb" ] || { fw_say refused "apt refuses to install$have"; return 1; }
  disk_room "$kb" || { fw_say room "missing:$have, $(disk_short "$kb")"; return 1; }
  if apt_install "${bpo[@]}" $have >/dev/null 2>&1; then
    ev "firmware: installed for this hardware:$have (in use from the next start)"
  else fw_say failed "could not be installed:$have"; return 1; fi
}

# fw_trim: once, on a PC installed before 0.4.3 (with every firmware on its disk), the firmware packages of hardware
# it does not have go. Only on a PC installed from the ISO: the live system keeps everything (it starts on any PC),
# the Raspberry Pi image has only the firmware of the Pi. A disk installed by 0.4.3 or later did it at "install".
fw_trim(){
  [ -f "$FW_TRIMMED" ] && return 0
  [ -f /etc/default/grub ] && [ -d /boot/grub ] || return 0
  local before r
  fw_split || { fw_say trim "no driver found, nothing removed"; return 0; }
  if [ -n "$DROP" ]; then
    before=$(disk_free_kb /)
    r=$(fw_purge $DROP) || { fw_say trim "nothing removed, $r:$DROP"; return 1; }
    ev "firmware: only what this hardware uses is kept:$KEEP; removed:$DROP ($(( ($(disk_free_kb /) - before) / 1024 )) MB freed)"
  fi
  { date '+%Y-%m-%d %H:%M:%S'; echo "kept:$KEEP"; echo "removed:$DROP"; } > "$FW_TRIMMED"
}

# fw_install DIR: the end of the installation, in the installed system (in-target). The disk has dpkg's records of
# every firmware package, but none of their files (they stayed in firmware.squashfs, mounted at DIR): the files of
# the packages this hardware uses come from there, the other packages are removed from the records. When the
# hardware cannot be told (no device seen), every firmware file is copied, as before 0.4.3: a device that starts
# without its firmware is worse than a full disk.
fw_install(){
  local src=$1 r
  [ -d "$src/usr/lib/firmware" ] || { echo "firmware.sh install: no firmware in $src"; return 1; }
  FW_KVER=$(ls -1 /lib/modules 2>/dev/null | sort -V | tail -1)
  fw_map_update force
  if ! fw_split; then KEEP="$KEEP$DROP"; DROP=""; ev "firmware: the hardware could not be told at the installation, every firmware copied"; fi
  # dpkg's file names of the packages kept, as they are in the squashfs (/usr/lib/firmware, the image made them so)
  dpkg-query -L $KEEP 2>/dev/null | sed -n 's|^/\(usr/\)\{0,1\}lib/firmware/|usr/lib/firmware/|p' | LC_ALL=C sort -u \
    | while IFS= read -r f; do if [ -L "$src/$f" ] || [ -f "$src/$f" ]; then printf '%s\n' "$f"; fi; done > "$OTR_LIB/firmware.copy"
  tar -C "$src" -cf - --verbatim-files-from -T "$OTR_LIB/firmware.copy" | tar -C / -xf - \
    || { rm -f "$OTR_LIB/firmware.copy"; echo "firmware.sh install: the copy failed"; return 1; }
  rm -f "$OTR_LIB/firmware.copy"
  if [ -n "$DROP" ]; then r=$(fw_purge $DROP) || ev "firmware: at the installation, $r:$DROP"; fi
  { date '+%Y-%m-%d %H:%M:%S'; echo "kept:$KEEP"; echo "removed:$DROP"; echo "at the installation"; } > "$FW_TRIMMED"
  ev "firmware: installed for this hardware:$KEEP; left out:$DROP"
}

case "${1:-}" in
  map)     fw_map_update force ;;
  needed)  fw_map_update; fw_needed ;;
  install) [ -n "${2:-}" ] || { echo "usage: $0 install <mounted firmware.squashfs>"; exit 2; }; fw_install "$2" ;;
  missing) otr_installed || exit 0; fw_map_update; fw_missing ;;
  check)   otr_installed || exit 0; fw_map_update; fw_missing; fw_trim ;;
  *) echo "usage: $0 check | missing | install DIR | map | needed"; exit 2 ;;
esac
