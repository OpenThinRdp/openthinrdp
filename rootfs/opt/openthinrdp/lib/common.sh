# OpenThinRDP: paths, settings and event log shared by every script. Source it: . /opt/openthinrdp/lib/common.sh
OTR=/opt/openthinrdp
OTR_ETC=/etc/openthinrdp
OTR_CONF=$OTR_ETC/openthinrdp.conf
OTR_SITE=$OTR_ETC/site.conf
OTR_DEFAULTS=$OTR/defaults.conf
OTR_LIB=/var/lib/openthinrdp
OTR_LOG=/var/log/openthinrdp
OTR_EVENTS=$OTR_LOG/events.log
# the account that runs the X session and the kiosk (no password, no shell login over the network)
OTR_KIOSK_USER=kiosk
# the files the kiosk writes for root (its FreeRDP log, the quality of the session, an update accepted...): a directory
# of its own, made by root at boot (otr_krun), never /tmp. Root reads them only with kread, as data.
OTR_KRUN=/run/openthinrdp/kiosk
# made by root (boot.sh, and install.sh after an update): /run/openthinrdp of root, the directory of the kiosk in it
otr_krun(){ local u; u=$(id -u "$OTR_KIOSK_USER" 2>/dev/null) || return 0
  install -d -m 755 -o root -g root /run/openthinrdp && install -d -m 700 -o "$u" -g "$(id -g "$OTR_KIOSK_USER")" "$OTR_KRUN"; }
# the X session of the kiosk again, with the files installed now (root: install.sh, kiosk-after-session.sh): its X
# ended, openthinrdp-session.service restarts it (started here too, should it have been stopped)
otr_session_restart(){ local i
  pkill -x Xorg; for i in $(seq 1 50); do pgrep -x Xorg >/dev/null || break; sleep 0.1; done
  systemctl start openthinrdp-session.service; }

# kread <name> <bytes>: a file of OTR_KRUN, at most its last <bytes>, read with the rights of the kiosk account when
# root reads it (a link the kiosk put there in place of its file, to a file of root, gives nothing)
kread(){ local f=$OTR_KRUN/${1##*/} u g
  if [ "$(id -u)" = 0 ]; then
    u=$(id -u "$OTR_KIOSK_USER" 2>/dev/null) && g=$(id -g "$OTR_KIOSK_USER" 2>/dev/null) || return 1
    setpriv --reuid="$u" --regid="$g" --clear-groups -- tail -c "$2" -- "$f" 2>/dev/null
  else tail -c "$2" -- "$f" 2>/dev/null; fi; }
# otr_session: 0 while a remote session is open, its user on stdout (empty if the kiosk did not say it). A session is
# an xfreerdp3 started by the kiosk, which gives it its arguments through a pipe (/args-from:: neither the password
# nor the user is on the command line). The user is the one the kiosk wrote in kiosk.user just before it
# started FreeRDP (connect, in the RDP part of the kiosk), read as data, one line, no control characters. "xfreerdp3 --version"
# and the like are no session. The command line cannot be used to find the user: report.sh and schedule.sh would see no
# session, and the power off hours and the jobs would not wait for a session to end.
otr_session(){ local p u
  for p in $(pgrep -x xfreerdp3); do
    tr '\0' '\n' < "/proc/$p/cmdline" 2>/dev/null | grep -q '^/args-from:' || continue
    u=$(kread kiosk.user 256 | head -1 | tr -d '\000-\037\177'); printf '%s\n' "$u"; return 0
  done
  return 1; }
# the script runs as root for the kiosk account, through sudo (sudo sets SUDO_UID, the kiosk cannot; root's own
# callers, central-apply.sh, boot.sh, have none)
otr_from_kiosk(){ [ "$(id -u)" = 0 ] && [ -n "${SUDO_UID-}" ] && [ "$SUDO_UID" = "$(id -u "$OTR_KIOSK_USER" 2>/dev/null)" ]; }
# The PIN of the settings: its hash is a secret of root. The kiosk account reads the settings files (everything else in them
# is its own business), so the hash is never in them: it lives in $OTR_PIN (the PIN of this device) and $OTR_PIN_SITE (the one
# the site sets, as a default: the file of the device wins, even empty = no PIN), both mode 600. The kiosk only learns that
# a PIN is set (otr_pin_isset: stat does not need the right to read) and asks root to check what was typed
# (settings-pin.sh check, sudo). The value is pbkdf2-sha256:<iterations>:<salt>:<key> (salted and slow). The plain SHA-256 of
# the oldest settings is no longer taken on a save; one already on a device keeps working, and root puts the salted form
# in its place the first time the right PIN is typed (otr_pin_upgrade).
OTR_PIN=$OTR_ETC/settings-pin
OTR_PIN_SITE=$OTR_ETC/settings-pin-site
otr_pin_isset(){ local f
  for f in "$OTR_PIN" "$OTR_PIN_SITE"; do [ -e "$f" ] && { [ -s "$f" ]; return; }; done
  [ -n "$(cfg SETTINGS_PIN_SHA256)" ]; }
# the hash (root): the file of the device, else the one of the site, else a line still in the settings files
# (otr_pin_migrate has not run yet)
otr_pin_hash(){ local f
  for f in "$OTR_PIN" "$OTR_PIN_SITE"; do [ -e "$f" ] && { tr -d '\r\n ' < "$f"; return 0; }; done
  cfg SETTINGS_PIN_SHA256; }
# what the device has when it sets no PIN of its own
otr_pin_base(){ if [ -e "$OTR_PIN_SITE" ]; then tr -d '\r\n ' < "$OTR_PIN_SITE"; else cfg_base SETTINGS_PIN_SHA256; fi; }
# otr_pin_write FILE VALUE: whole or not at all, root only
otr_pin_write(){ local t; t=$(mktemp "$OTR_ETC/.pin.XXXXXX" 2>/dev/null) && chmod 600 "$t" && printf '%s' "$2" > "$t" && mv -f "$t" "$1" || { rm -f "$t"; return 1; }; }
# A hash that came in a settings file (a site.conf of an update or of the site stick, a device file of before this version):
# into its file of root, and the line out of the settings file. Root, idempotent, cheap when there is nothing to do.
otr_pin_migrate(){ local v
  [ "$(id -u)" = 0 ] && grep -qs '^SETTINGS_PIN_SHA256=' "$OTR_CONF" "$OTR_SITE" || return 0
  # (handed back to an older version being installed now, otr_pin_hand_back)
  if [ -e /run/openthinrdp-pin-handback ] && updating; then return 0; fi
  if grep -qs '^SETTINGS_PIN_SHA256=' "$OTR_CONF"; then
    v=$(kv SETTINGS_PIN_SHA256 "$OTR_CONF" | sed 's/^ *//; s/ *$//')
    otr_pin_write "$OTR_PIN" "$v" && sed -i '/^SETTINGS_PIN_SHA256=/d' "$OTR_CONF"
  fi
  if grep -qs '^SETTINGS_PIN_SHA256=' "$OTR_SITE"; then
    v=$(kv SETTINGS_PIN_SHA256 "$OTR_SITE" | sed 's/^ *//; s/ *$//')
    otr_pin_write "$OTR_PIN_SITE" "$v" && sed -i '/^SETTINGS_PIN_SHA256=/d' "$OTR_SITE"
  fi
  return 0; }
# otr_pin_hand_back: going back to a version from before the PIN had files of root (before 0.5.0): it reads the hash from
# the settings, so without this the settings would open with no PIN. The hash goes back there (the one of the device to
# its settings, the one of the site to site.conf, readable by the kiosk as on that version) and the files go: what that
# version changes is what counts at the next update, which takes the line out again (otr_pin_migrate)
otr_pin_hand_back(){ local pair p f
  : > /run/openthinrdp-pin-handback
  for pair in "$OTR_PIN $OTR_CONF" "$OTR_PIN_SITE $OTR_SITE"; do p=${pair% *}; f=${pair#* }
    [ -e "$p" ] || continue
    { grep -v '^SETTINGS_PIN_SHA256=' "$f" 2>/dev/null; printf 'SETTINGS_PIN_SHA256=%s\n' "$(tr -d '\r\n ' < "$p")"; } > "$f.otr-new" \
      && { [ ! -e "$f" ] || chmod --reference="$f" "$f.otr-new"; } && mv -f "$f.otr-new" "$f" && rm -f "$p" || { rm -f "$f.otr-new"; return 1; }
  done; return 0; }
# otr_pin_match <stored value>, the PIN on stdin; compared in constant time
otr_pin_match(){ python3 -c 'import hashlib, hmac, sys
s = sys.argv[1]; p = sys.stdin.buffer.read(256)
if s.startswith("pbkdf2-sha256:"):
    _, it, salt, key = s.split(":"); d = hashlib.pbkdf2_hmac("sha256", p, bytes.fromhex(salt), int(it)).hex()
else:
    key = s; d = hashlib.sha256(p).hexdigest()
sys.exit(0 if hmac.compare_digest(d, key) else 1)' "$1" 2>/dev/null 7>&-; }
# otr_pin_upgrade <plain hash> <PIN>: the right PIN was typed, so the salted form is made now (new salt, 600000 rounds) and
# put where the plain one was: the file of the site if that is the one that has it, else the one of the device
otr_pin_upgrade(){ local n f=$OTR_PIN
  [[ $1 =~ ^[0-9a-fA-F]{64}$ ]] || return 0
  [ -e "$OTR_PIN" ] || [ ! -e "$OTR_PIN_SITE" ] || f=$OTR_PIN_SITE
  n=$(printf '%s' "$2" | python3 -c 'import hashlib, os, sys
p = sys.stdin.buffer.read(256); s = os.urandom(16)
print("pbkdf2-sha256:600000:%s:%s" % (s.hex(), hashlib.pbkdf2_hmac("sha256", p, s, 600000).hex()))' 2>/dev/null 7>&-)
  [[ $n =~ ^pbkdf2-sha256:600000:[0-9a-f]{32}:[0-9a-f]{64}$ ]] && otr_pin_write "$f" "$n" && ev "settings: the PIN hash is in the salted form now"
  return 0; }
# otr_pin_check <PIN typed>: 0 = no PIN set, or the right one; 1 = wrong or missing; 2 = locked (5 wrong in a row: a
# minute without tries, then twice as long at each new round of 5, at most an hour, until the right one). For the
# scripts the kiosk runs through sudo: the dialog asks the PIN, they check it again. The count is read, changed and written
# under a lock (a file in /run, fd 7): sudo calls in parallel would each read the same count and never reach the 5.
# A lock not given in time is "locked" (2).
otr_pin_check(){ ( flock -w "${OTR_LOCK_WAIT:-30}" 7 || exit 2; _otr_pin_check "$@" ) 7>/run/openthinrdp-pin.lock; }
_otr_pin_check(){ local h n=0 t=0 r=0 w now f=$OTR_LIB/pin-fails
  otr_pin_migrate; h=$(otr_pin_hash); [ -n "$h" ] || return 0
  now=$(date +%s); { read -r n t r < "$f"; } 2>/dev/null
  [[ $n =~ ^[0-9]{1,3}$ ]] || n=0; [[ $t =~ ^[0-9]{1,12}$ ]] || t=0; [[ $r =~ ^[0-9]{1,2}$ ]] || r=0
  w=$((60 << (r > 6 ? 6 : r))); [ "$w" -le 3600 ] || w=3600
  [ "$n" -ge 5 ] && [ $((now - t)) -lt "$w" ] && return 2
  if [ -n "${1-}" ] && printf '%s' "$1" | otr_pin_match "$h"; then rm -f "$f"; otr_pin_upgrade "$h" "$1"; return 0; fi
  [ "$n" -ge 5 ] && { n=0; r=$((r + 1)); }
  [ -z "${1-}" ] || { mkdir -p "$OTR_LIB"; echo "$((n + 1)) $now $r" > "$f"; ev "settings: wrong PIN (${0##*/} for the kiosk account)"; }
  return 1; }

# otr_replace_file SRC DEST [MODE]: DEST becomes a copy of SRC with one rename (a lookup never finds it empty or half written,
# a power cut leaves the old or the new file); in place only where it cannot be renamed over (a mount point, as in a container)
otr_replace_file(){ local t; t=$(mktemp "$2.XXXXXX" 2>/dev/null) && cat "$1" > "$t" 2>/dev/null && chmod "${3:-644}" "$t" && mv -f "$t" "$2" 2>/dev/null && return 0
  [ -z "${t:-}" ] || rm -f "$t"; cat "$1" > "$2" 2>/dev/null && chmod "${3:-644}" "$2"; }
# otr_fmt TEXT VALUE...: TEXT with each %s replaced by the next VALUE. Any other % stays as it is: a translation passed to
# printf as the format would lose the message at a stray % (100%)
otr_fmt(){ local t=$1 r="" v; shift; for v; do [[ $t == *%s* ]] || break; r+=${t%%%s*}$v; t=${t#*%s}; done; printf '%s' "$r$t"; }
# otr_bytes TEXT: its length in bytes. ${#x} counts characters in the UTF-8 locale of the image, and the limits of the Wi-Fi
# (a name of 32, a passphrase of 8-63) are bytes.
otr_bytes(){ local LC_ALL=C; echo ${#1}; }
# otr_wifi_psk SSID PASSPHRASE: the 64 hex digits of the key, as wpa_passphrase computes it (PBKDF2-HMAC-SHA1, the name as
# salt, 4096 rounds). The passphrase goes in on standard input: wpa_passphrase takes it as an argument, which any process
# list would show. Nothing on the output when it fails.
otr_wifi_psk(){ printf '%s' "$2" | python3 -c 'import hashlib, os, sys
sys.stdout.write(hashlib.pbkdf2_hmac("sha1", sys.stdin.buffer.read(), os.fsencode(sys.argv[1]), 4096, 32).hex())' "$1" 2>/dev/null; }

# otr_name_ok NAME: a name from outside (a stick label, a group, a file name) is safe to put in a path as one name: not
# empty, no "/", no control character, no leading dot (so never "." or "..", which would walk out of the directory)
otr_name_ok(){ [[ -n ${1-} && $1 != .* && $1 != */* && $1 != *[[:cntrl:]]* ]]; }

# cfg KEY: value of a setting. The first file that defines the key wins (device, then site, then defaults),
# so an empty value in the device file deliberately clears a site default. The spaces around the value are dropped,
# as save-config.sh does: a site.conf edited on Windows ("WIFI=on ") otherwise made [ "$(cfg WIFI)" = on ] false,
# and the setting looked saved while nothing used it.
# Bash alone: grep, sed, head, tr and sed again would be five programs for every value, and the kiosk reads
# dozens before its sign-in screen. The value is the first line of the key, every CR out, the spaces around it
# dropped (LC_ALL=C: a value that is not valid UTF-8 is read byte by byte).
cfg(){ local _cv _cn; _cfg_get "$1" && printf '%s%s' "$_cv" "$_cn"; return 0; }
# cfgv VAR KEY: the same value into VAR (as $(cfg KEY) gives it: without the newline after it), with no subshell: every
# $(cfg ...) is a fork of the shell, and the kiosk asks for dozens of values before each sign-in screen
cfgv(){ local _cv _cn; _cfg_get "$2" || _cv=""; printf -v "$1" '%s' "$_cv"; }
# The three files read once into memory: cfg_load keeps them, and cfg and cfgv read that copy until cfg_load runs
# again; cfg_unload goes back to the files. For a caller that asks for many values in a row and knows when the files
# change (the kiosk: before each sign-in screen and each connection, after it saves). The same values as from the files.
_OTR_CFG=(); _OTR_CFGSET=""
cfg_load(){ local f c i=0 LC_ALL=C; _OTR_CFG=(); _OTR_CFGSET=1
  for f in "$OTR_CONF" "$OTR_SITE" "$OTR_DEFAULTS"; do
    if [ -f "$f" ]; then c=""; { IFS= read -r -d '' c; } 2>/dev/null < "$f"; _OTR_CFG[i]=$c; fi
    i=$((i + 1))
  done; }
cfg_unload(){ _OTR_CFG=(); _OTR_CFGSET=""; }
# KEY -> _cv (the value) and _cn (the newline after it in the file, or nothing), for cfg and cfgv; 1 = no file has it
_cfg_get(){
  local f c i=0 re=$'(^|\n)'"$1"$'=([^\n]*)(\n?)' LC_ALL=C
  [[ $1 =~ ^[A-Za-z0-9_]+$ ]] || return 1
  for f in "$OTR_CONF" "$OTR_SITE" "$OTR_DEFAULTS"; do
    if [ -n "$_OTR_CFGSET" ]; then [ -n "${_OTR_CFG[i]+x}" ] || { i=$((i + 1)); continue; }; c=${_OTR_CFG[i]}
    else [ -f "$f" ] || { i=$((i + 1)); continue; }; c=""; { IFS= read -r -d '' c; } 2>/dev/null < "$f"; fi
    i=$((i + 1))
    [[ $c =~ $re ]] || continue
    c=${BASH_REMATCH[2]//$'\r'/}; c=${c#"${c%%[! ]*}"}
    _cv=${c%"${c##*[! ]}"}; _cn=${BASH_REMATCH[3]}; return 0
  done
  return 1
}
# cfg_num KEY DEFAULT: a number, or DEFAULT when the value is missing or not a number
cfg_num(){ local v; cfgv v "$1"; [[ $v =~ ^[0-9]{1,6}$ ]] && echo $((10#$v)) || echo "$2"; }
# cfg_base KEY: what the device would have if it did not set the key itself (site file, then defaults). save-config.sh
# stores a key only when its value differs from this one, so the device file holds the choices of this device and not a
# copy of every default: a new site.conf still reaches the device for everything it did not change.
cfg_base(){ kv "$1" "$OTR_SITE" "$OTR_DEFAULTS" | sed 's/^ *//; s/ *$//'; }
# kv KEY FILE...: the value of the first KEY= line in the first FILE that has the key, every CR out (a file edited on
# Windows); nothing, and 1, when none has it. KEY is a name (letters, digits, _), anything else is refused, never taken
# as a pattern. For the files of KEY=value lines that are not the settings of the device (cfg reads those): an update's
# LATEST.txt, the account of the folder, the status files
kv(){ local k=$1 f; shift; [[ $k =~ ^[A-Za-z0-9_]+$ ]] || return 1
  for f; do [ -f "$f" ] && grep -q "^$k=" "$f" && { sed -n "s/^$k=//p" "$f" | head -1 | tr -d '\r'; return 0; }; done
  return 1; }
# ver_le A B: version A is not newer than B, by the Debian rule (dpkg): the one comparison of the updater, the notice and
# the installer (management/publish/install.sh, which runs before this file is sourced, calls dpkg the same way)
ver_le(){ dpkg --compare-versions "$1" le "$2" 2>/dev/null; }
# a web page in the settings (web button or kiosk page): the only reason a device has a browser
web_used(){ local w; w=$(cfg WEB_BUTTON); [ -n "$(cfg KIOSK_URL)" ] || { [ -n "$w" ] && [ "$w" != none ]; }; }
# the anonymous data for the project (ANON_STATS, stats.sh): full, errors or off; on and the older words for it are
# full. $1 instead of the setting when given. A word nobody knows (a near miss of "off") is off, the most private level, and
# never full: nothing is sent because of a typing error (anon_known says it, save-config.sh refuses it)
anon_level(){ case "$(echo "${1:-$(cfg ANON_STATS)}" | tr "A-Z" "a-z")" in off|no|0|false|disattivato|spento|uit) echo off ;; errors|errori|error|errors-only|fouten) echo errors ;; ""|full|on|yes|1|true|all|completo|tutto|volledig) echo full ;; *) echo off ;; esac; }
# anon_known VALUE: 0 when VALUE is a word anon_level knows (or empty: the setting as it is)
anon_known(){ case "$(echo "$1" | tr "A-Z" "a-z")" in ""|off|no|0|false|disattivato|spento|uit|errors|errori|error|errors-only|fouten|full|on|yes|1|true|all|completo|tutto|volledig) return 0 ;; esac; return 1; }
# the level the data are sent at now: the setting (or $1), but full while a feature in beta is on (the sign-in with a PIN, a
# badge or a QR card), to help the project find what goes wrong with it (docs/privacy.md)
anon_effective(){ case "$(cfg SIGNIN)" in ""|password) anon_level "$@" ;; *) echo full ;; esac; }
# the stable anonymous id of stats.sh goes with the data, so turning them on again starts from a new one
anon_forget(){ rm -f "$OTR_LIB/anon-id" "$OTR_LIB/anon-id.new" /run/openthinrdp/stats/anon-id; }
# chosen on this device or for the site: a new device that has neither is asked at its first start (kiosk.sh)
anon_decided(){ grep -qs "^ANON_STATS=" "$OTR_CONF" "$OTR_SITE"; }
# The environment: domain (an Active Directory domain: brokers, collections, central management) or workgroup
# (computers not in a domain: one PC or virtual machine). SETUP when set, else guessed from what is there: a device
# with a domain keeps every setting in view, one in a workgroup sees only what applies. Empty = nothing set yet (the
# first start asks).
setup_kind(){ local s d l f m x
  cfgv s SETUP; case "$s" in domain|workgroup) echo "$s"; return ;; esac
  cfgv d DOMAIN; cfgv l LOAD_BALANCE_INFO; cfgv f BROKER_FALLBACK; cfgv m MGMT_SHARE; cfgv x DOT1X
  if [ -n "$d$l$f$m" ] || [ "$x" = peap ] || [ "$x" = tls ]; then echo domain
  elif cfgv s BROKER; [ -n "$s" ]; then echo workgroup
  fi
}
# a device with central settings (a management folder, the manager): the site decides, nothing is asked on the screen
managed(){ [ -s "$OTR_LIB/central-common.conf" ]; }
# The names of the keys the management folder sets, without their values: central-*.conf are root's only (they may hold
# the Wi-Fi key), and the kiosk needs to know what the folder decides (the Screens button). $OTR_LIB/central-keys, one
# name per line, readable by all; written by report.sh after it copies the files of the folder.
# central_conf: the central files (the management folder's settings) as one text, every CR and UTF-8 mark out (they are
# written on Windows), for the scripts that look in them
central_conf(){ local f; for f in "$OTR_LIB"/central-*.conf; do [ -f "$f" ] && sed 's/\r$//; 1s/^\xEF\xBB\xBF//' "$f"; done; return 0; }
central_keys_write(){ cat "$OTR_LIB"/central-*.conf 2>/dev/null | tr -d '\r' | sed 's/^\xEF\xBB\xBF//' |
  sed -n 's/^[[:space:]]*\([A-Z][A-Z0-9_]*\)[[:space:]]*=.*/\1/p' | sort -u > "$OTR_LIB/central-keys.new" &&
  chmod 644 "$OTR_LIB/central-keys.new" && mv -f "$OTR_LIB/central-keys.new" "$OTR_LIB/central-keys"; }
# the live system started from a USB stick (not installed), and one that cannot keep its settings (Ventoy or another
# boot manager, a CD, no room on the stick: persist.sh): everything set on it is lost at power off
live_stick(){ [ -d /run/live/medium ] && ! otr_installed; }
# the live system writes onto its settings partition (persist.sh): what it writes now is still there at the next start
live_kept(){ grep -q ' /run/live/persistence/' /proc/mounts; }
live_unsaved(){ local s=""; live_stick || return 1; { IFS= read -r s < /run/openthinrdp-persist; } 2>/dev/null
  case "$s" in "not a live stick"|"no room") return 0 ;; esac; return 1; }
# every key that a configuration file may contain (the ones documented in defaults.conf + HOSTNAME)
cfg_keys(){ echo HOSTNAME; grep -oE '^[A-Z][A-Z0-9_]*=' "$OTR_DEFAULTS" | tr -d '='; }

# logo and background picture in use: the ones of the management folder (branding.sh) when there, otherwise LOGO and
# the image's own
otr_logo(){ if [ -f "$OTR_LIB/branding/logo.png" ]; then echo "$OTR_LIB/branding/logo.png"; else cfg LOGO; fi; }
otr_splash(){ if [ -f "$OTR_LIB/branding/splash.png" ]; then echo "$OTR_LIB/branding/splash.png"; else otr_image_splash "$(cfg BG_TOP)" "$(cfg BG_BOTTOM)"; fi; }
# bg_light TOP BOTTOM: the two background colours (#rrggbb) are light on average (perceived brightness over half)
bg_light(){ local c s=0 n=0; for c in "$1" "$2"; do [[ $c =~ ^#[0-9a-fA-F]{6}$ ]] || continue
  s=$(( s + 299 * 16#${c:1:2} + 587 * 16#${c:3:2} + 114 * 16#${c:5:2} )); n=$((n + 1)); done
  [ $n -gt 0 ] && [ $(( s / n )) -gt 127500 ]; }
# the image's own boot picture for these colours: the project's logo is white and blue with a glow, transparent for
# the dark backgrounds; on light ones it is washed out, so there the same logo on its dark card. A picture of
# the site has no card next to it and is always used as it is.
otr_image_splash(){ if [ -f "$OTR/branding/splash-card.png" ] && bg_light "$1" "$2"; then echo "$OTR/branding/splash-card.png"; else echo "$OTR/branding/splash.png"; fi; }

# event log: one line per event, English, sent to the management folder by report.sh. Written under a lock of the file
# (flock), which report.sh takes too when it cuts the log: a line written meanwhile is never lost
ev(){ local t; printf -v t '%(%Y-%m-%d %H:%M:%S)T' -1
  { flock -w 5 9; printf '%s %s\n' "$t" "$*" >&9; } 9>>"$OTR_EVENTS" 2>/dev/null; }
# a software update installing now (auto-update.sh install, started as the transient unit openthinrdp-update). Not
# "systemctl is-active": once that unit is collected, every query makes systemd log "Failed to open
# /run/systemd/transient/openthinrdp-update.service" (the kiosk asks every 5 s: 10000 lines a day)
# (root's process only: a command line of another account that names the script is not an update)
updating(){ pgrep -u 0 -f -- "^([^ ]*/(ba)?sh )?$OTR/auto-update.sh install" >/dev/null 2>&1; }

# The name to connect to with Kerberos. The ticket is for TERMSRV/<server name>, and a name shared by several servers
# (a round-robin alias for the brokers) or an IP address is nobody's: the Kerberos library then looks the address up
# by itself and may pick another broker than the one connected to, which cannot open the ticket (KRB_ERROR,
# SEC_E_INTERNAL_ERROR). So the device picks one of the addresses and uses that server's own name, when its address
# leads back to it; otherwise the name stays as it is. A :port stays on the result.
krb_host(){
  local h p ip n
  read -r h p <<< "$(host_port "$1" "")"; p=${p:+:$p}
  # each question to DNS 5 s at most: with the DNS servers down a lookup waits for the resolver's own
  # timeouts, 20 s and more each, before the connection even started
  ip=$(timeout 5 getent ahostsv4 "$h" 2>/dev/null | awk '{print $1}' | sort -u | shuf -n 1)
  [ -n "$ip" ] || { echo "$1"; return; }
  n=$(timeout 5 getent hosts "$ip" 2>/dev/null | awk '{print $2; exit}')
  if [[ $n == *.* ]] && timeout 5 getent ahostsv4 "$n" 2>/dev/null | awk '{print $1}' | grep -qx "$ip"; then echo "$n$p"; else echo "$1"; fi
}
# host and port of a "name[:port]" setting, separated by a space (3389 when there is no port, or the port given second:
# 443 for an RD Gateway, "" for none); nothing for an empty one. An IPv6 address as save-config.sh takes it: in brackets
# with a port ([fd00::1]:3389) or without, or bare (more than one colon: the address alone)
host_port(){ [ -n "$1" ] || return 0; local h=$1 p=${2-3389}
  case "$h" in
    \[*\]:*) p=${h##*\]:}; h=${h%%\]:*}; h=${h#\[} ;;
    \[*\])   h=${h#\[}; h=${h%\]} ;;
    *:*:*)   ;;
    *:*)     p=${h##*:}; h=${h%:*} ;;
  esac
  echo "$h $p"; }

# the texts and the keyboard: lib/lang.sh (next to this file, also inside an update package)
. "${BASH_SOURCE[0]%/*}/lang.sh"

# never switch off in the middle of a software update (an interrupted install is only retried 10 minutes later):
# wait for it, 15 minutes at most. The same test as updating (not systemctl, which logs a line for every
# question about the unit once it is collected, see there)
wait_update(){ local i; for ((i = 0; i < 180; i++)); do updating || return 0; sleep 5; done; }

# an installed system that boots its own initramfs (not the live system of the ISO): GRUB on a PC, the firmware
# partition of the Raspberry Pi image (raspi-firmware copies every new initramfs there)
otr_installed(){ { [ -f /etc/default/grub ] && [ -d /boot/grub ]; } || [ -f /boot/firmware/config.txt ]; }
# Secure Boot on (UEFI's variable SecureBoot is 1): the kernel then loads only signed modules (Broadcom's wl is not)
secure_boot(){ [ "$(od -An -t u1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | awk '{print $NF}')" = 1 ]; }
# cifs_mount SHARE DIR CREDENTIALS [ro]: a folder of the site mounted as every script does it (report.sh, share-test.sh):
# SMB 3 with NTLMv2, the files root's alone, 20 s at most; the error of mount.cifs on stderr
cifs_mount(){ timeout 20 mount -t cifs "$1" "$2" -o "${4:+$4,}credentials=$3,vers=3.0,sec=ntlmssp,uid=0,gid=0,file_mode=0600,dir_mode=0700,iocharset=utf8"; }
# ca_trust [NOTE]: the certificate authorities of the site ($OTR_ETC/ca/*.crt: of the image, of an update, the manager's)
# in the system trust store too, not only in Chromium, so FreeRDP (RDP_CERT=verify), curl and Python trust them. Only
# when they changed (apply.sh, report.sh); NOTE goes into the event
ca_trust(){ local d=/usr/local/share/ca-certificates/openthinrdp n
  [ "$(cat "$OTR_ETC"/ca/*.crt 2>/dev/null | sha256sum)" != "$(cat "$d"/*.crt 2>/dev/null | sha256sum)" ] || return 0
  # the new set is made in a folder of its own and put in place only when every file was copied: a failed copy leaves the
  # trust store as it was, not empty (no certificate files at all in $OTR_ETC/ca is a real, empty set)
  n="$d.new"; rm -rf "$n"; mkdir -p "$n" || return 1
  if compgen -G "$OTR_ETC/ca/*.crt" >/dev/null && ! cp "$OTR_ETC"/ca/*.crt "$n"/ 2>/dev/null; then
    rm -rf "$n"; ev "certificate authorities of the site: not copied, the system trust store is as it was"; return 1; fi
  rm -rf "$d.old"
  if { [ ! -e "$d" ] || mv "$d" "$d.old"; } && mv "$n" "$d"; then rm -rf "$d.old"
  else [ -e "$d.old" ] && [ ! -e "$d" ] && mv "$d.old" "$d"; rm -rf "$n"; ev "certificate authorities of the site: not put in place, the system trust store is as it was"; return 1; fi
  update-ca-certificates --fresh >/dev/null 2>&1 && ev "certificate authorities of the site: $(find "$d" -name '*.crt' 2>/dev/null | wc -l) in the system trust store${1:+ ($1)}"
}
# grub_setup: the boot menu of a PC installed from the ISO, once. Direct and silent: no menu, no kernel or systemd
# messages, the splash until the sign-in screen. Installed alongside Windows (the installer's entry of that name, the
# mark $OTR_LIB/.dualboot): the menu stays, 5 s, with Windows in it. One update-grub for both; a failed one is tried
# again at the next start. At the end of the installation (install-finish.sh: the first start is silent
# too, no messages of systemd) and at boot (boot.sh: a PC installed before). OTR_GRUB: the tests.
grub_setup(){ local g=${OTR_GRUB:-/etc/default/grub} m="" k
  [ -f "$g" ] && [ -d "${OTR_GRUB_DIR:-/boot/grub}" ] || return 0
  if [ ! -f "$OTR_LIB/.grub-silent" ]; then
    sed -i 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=0/' "$g"
    grep -q '^GRUB_TIMEOUT_STYLE' "$g" || echo 'GRUB_TIMEOUT_STYLE=hidden' >> "$g"
    sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT="quiet splash loglevel=3 rd.udev.log_level=3 systemd.show_status=false vt.global_cursor_default=0"/' "$g"
    m=.grub-silent
  fi
  if [ -f "$OTR_LIB/.dualboot" ] && [ ! -f "$OTR_LIB/.grub-dualboot" ]; then
    sed -i 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=5/; s/^GRUB_TIMEOUT_STYLE=.*/GRUB_TIMEOUT_STYLE=menu/; s/^GRUB_DISTRIBUTOR=.*/GRUB_DISTRIBUTOR=OpenThinRDP/; /^#*GRUB_DISABLE_OS_PROBER=/d' "$g"
    echo 'GRUB_DISABLE_OS_PROBER=false' >> "$g"
    m="$m .grub-dualboot"
  fi
  [ -n "$m" ] || return 0
  update-grub >/dev/null 2>&1 || return 1
  for k in $m; do touch "$OTR_LIB/$k"; done; }
# architecture of this device: amd64 on a PC, arm64 on a Raspberry Pi (OTR_ARCH: the tests)
otr_arch(){ echo "${OTR_ARCH:-$(dpkg --print-architecture 2>/dev/null)}"; }
# the packages of a package list (image/lb/packages.list) for one architecture: what is between "#if ARCHITECTURES
# <arch>..." (or "#nif") and "#endif" only when it applies (live-build's syntax), no comments, no empty lines
pkg_list(){ awk -v a="$1" '/^#if ARCHITECTURES /{s=1; for(i=3;i<=NF;i++) if($i==a) s=0; next}
  /^#nif ARCHITECTURES /{s=0; for(i=3;i<=NF;i++) if($i==a) s=1; next} /^#endif/{s=0; next}
  /^[[:space:]]*(#|$)/{next} !s{print $1}' "$2"; }
# the .deb files of an unpacked update package ($1) for this device: debs/*.deb and debs/<architecture>/*.deb, and of
# those only the ones built for its architecture or for all: an arm64 device never gets the amd64 FreeRDP
pkg_debs(){ local a d x; a=$(otr_arch)
  for d in "$1"/debs/*.deb "$1/debs/$a"/*.deb; do
    [ -f "$d" ] || continue; x=$(dpkg-deb -f "$d" Architecture 2>/dev/null)
    if [ "$x" = all ] || [ "$x" = "$a" ]; then echo "$d"; fi
  done; }

# fingerprints and post-quantum signatures: lib/signatures.sh (next to this file, also inside an update package)
. "${BASH_SOURCE[0]%/*}/signatures.sh"

# What a stuck FreeRDP was doing, before it is killed: its threads (state, where they sleep, the system call they
# wait in), with eu-stack their stacks when it is installed, and the end of its log. Kept across a restart in
# session-hang.log (prepared by boot.sh, at most 1 MB), read over SSH. The whole log of the session is in OTR_KRUN, and
# kept at shutdown as last-session.log (keep-session-log.sh). From the kiosk watchdog, and at shutdown.
hang_report(){ local f=$OTR_LOG/session-hang.log t
  {
    echo "=== $(date '+%Y-%m-%d %H:%M:%S') FreeRDP $1 ($(xfreerdp3 --version 2>/dev/null | head -1)), sockets:"
    ss -tunpH 2>/dev/null | grep "pid=$1," | awk '{print "  " $1, $2, "unread", $3, "unsent", $4}'
    for t in /proc/"$1"/task/*; do
      printf '  %-16s %s wchan=%s syscall=%s\n' "$(cat "$t/comm" 2>/dev/null)" "$(awk '{print $3}' "$t/stat" 2>/dev/null)" \
        "$(cat "$t/wchan" 2>/dev/null)" "$(cut -d' ' -f1 "$t/syscall" 2>/dev/null)"
    done
    command -v eu-stack >/dev/null && timeout 20 eu-stack -p "$1" 2>&1 | head -400
    echo "--- end of the FreeRDP log"; kread kiosk.log 200000 | tail -80
  } >> "$f" 2>/dev/null
  if [ "$(stat -c %s "$f" 2>/dev/null || echo 0)" -gt 1000000 ]; then tail -c 500000 "$f" > "$f.tmp" 2>/dev/null && cat "$f.tmp" > "$f"; rm -f "$f.tmp"; fi
  # and the whole diagnostics for the administrator, a few seconds later (FreeRDP gone, its log complete); not at
  # shutdown (keep-session-log.sh collects them itself, OTR_NO_DIAG)
  [ -n "${OTR_NO_DIAG:-}" ] || { ( sleep 5; sudo -n "$OTR/diag-bundle.sh" watchdog ) >/dev/null 2>&1 < /dev/null & }
}
# udp_countsv: the UDP datagrams this device received and sent so far, into UDP_IN and UDP_OUT; all sockets: on a thin
# client nearly all are the UDP transport of FreeRDP, the rest (DNS, time) is a few datagrams now and then. Read by the
# shell itself, without a subshell: the watchdog asks every 5 s for as long as a session lasts
udp_countsv(){ local k a b c d n=0; UDP_IN=""; UDP_OUT=""
  while read -r k a b c d _; do [ "$k" = Udp: ] && { n=$((n + 1)); [ $n = 2 ] && { UDP_IN=$a; UDP_OUT=$d; return 0; }; }; done < /proc/net/snmp
  return 1; }
