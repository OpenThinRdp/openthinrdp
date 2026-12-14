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
# the X session of the kiosk again, with the files installed now (root: install.sh, kiosk-after-session.sh). The screen
# is openthinrdp-session.service since 0.4.3; the first time after an update from an older version the session running
# came from the automatic login on tty1 (getty, already disabled by the update): stopped, its X ended, then the
# service started (Conflicts= keeps the two apart). With the service already running, X ending is enough: it restarts.
otr_session_restart(){ local i
  systemctl -q is-active getty@tty1.service && systemctl stop getty@tty1.service
  pkill -x Xorg; for i in $(seq 1 50); do pgrep -x Xorg >/dev/null || break; sleep 0.1; done
  rm -f /etc/systemd/system/getty@tty1.service.d/autologin.conf
  systemctl start openthinrdp-session.service; }

# kread <name> <bytes>: a file of OTR_KRUN, at most its last <bytes>, read with the rights of the kiosk account when
# root reads it (a link the kiosk put there in place of its file, to a file of root, gives nothing)
kread(){ local f=$OTR_KRUN/${1##*/} u g
  if [ "$(id -u)" = 0 ]; then
    u=$(id -u "$OTR_KIOSK_USER" 2>/dev/null) && g=$(id -g "$OTR_KIOSK_USER" 2>/dev/null) || return 1
    setpriv --reuid="$u" --regid="$g" --clear-groups -- tail -c "$2" -- "$f" 2>/dev/null
  else tail -c "$2" -- "$f" 2>/dev/null; fi; }
# otr_session: 0 while a remote session is open, its user on stdout (empty if the kiosk did not say it). A session is
# an xfreerdp3 started by the kiosk, which gives it its arguments through a pipe (/args-from:, since 0.4.3: the password
# is no longer on the command line, the user neither). The user is the one the kiosk wrote in kiosk.user just before it
# started FreeRDP (connect, in the RDP part of the kiosk), read as data, one line, no control characters. "xfreerdp3 --version"
# and the like are no session. Before 0.4.4 report.sh and schedule.sh looked for /u: on the command line: since 0.4.3
# the report said no session and the power off hours and the jobs did not wait for a session to end (manager #12).
otr_session(){ local p u
  for p in $(pgrep -x xfreerdp3); do
    tr '\0' '\n' < "/proc/$p/cmdline" 2>/dev/null | grep -q '^/args-from:' || continue
    u=$(kread kiosk.user 256 | head -1 | tr -d '\000-\037\177'); printf '%s\n' "$u"; return 0
  done
  return 1; }
# the script runs as root for the kiosk account, through sudo (sudo sets SUDO_UID, the kiosk cannot; root's own
# callers, central-apply.sh, boot.sh, have none)
otr_from_kiosk(){ [ "$(id -u)" = 0 ] && [ -n "${SUDO_UID-}" ] && [ "$SUDO_UID" = "$(id -u "$OTR_KIOSK_USER" 2>/dev/null)" ]; }
# the PIN of the settings (SETTINGS_PIN_SHA256): pbkdf2-sha256:<iterations>:<salt>:<key>, or the plain SHA-256 of
# 0.1.4 and earlier. otr_pin_match <stored value>, the PIN on stdin; compared in constant time
otr_pin_match(){ python3 -c 'import hashlib, hmac, sys
s = sys.argv[1]; p = sys.stdin.buffer.read(256)
if s.startswith("pbkdf2-sha256:"):
    _, it, salt, key = s.split(":"); d = hashlib.pbkdf2_hmac("sha256", p, bytes.fromhex(salt), int(it)).hex()
else:
    key = s; d = hashlib.sha256(p).hexdigest()
sys.exit(0 if hmac.compare_digest(d, key) else 1)' "$1" 2>/dev/null; }
# otr_pin_check <PIN typed>: 0 = no PIN set, or the right one; 1 = wrong or missing; 2 = locked (5 wrong in a row: a
# minute without tries, then twice as long at each new round of 5, at most an hour, until the right one). For the
# scripts the kiosk runs through sudo: the dialog asks the PIN, they check it again
otr_pin_check(){ local h n=0 t=0 r=0 w now f=$OTR_LIB/pin-fails
  h=$(cfg SETTINGS_PIN_SHA256); [ -n "$h" ] || return 0
  now=$(date +%s); { read -r n t r < "$f"; } 2>/dev/null
  [[ $n =~ ^[0-9]{1,3}$ ]] || n=0; [[ $t =~ ^[0-9]{1,12}$ ]] || t=0; [[ $r =~ ^[0-9]{1,2}$ ]] || r=0
  w=$((60 << (r > 6 ? 6 : r))); [ "$w" -le 3600 ] || w=3600
  [ "$n" -ge 5 ] && [ $((now - t)) -lt "$w" ] && return 2
  if [ -n "${1-}" ] && printf '%s' "$1" | otr_pin_match "$h"; then rm -f "$f"; return 0; fi
  [ "$n" -ge 5 ] && { n=0; r=$((r + 1)); }
  [ -z "${1-}" ] || { mkdir -p "$OTR_LIB"; echo "$((n + 1)) $now $r" > "$f"; ev "settings: wrong PIN (${0##*/} for the kiosk account)"; }
  return 1; }

# cfg KEY: value of a setting. The first file that defines the key wins (device, then site, then defaults),
# so an empty value in the device file deliberately clears a site default. The spaces around the value are dropped,
# as save-config.sh does: a site.conf edited on Windows ("WIFI=on ") otherwise made [ "$(cfg WIFI)" = on ] false,
# and the setting looked saved while nothing used it.
# Bash alone (0.4.3): it was grep, sed, head, tr and sed again, five programs for every value, and the kiosk reads
# dozens before its sign-in screen; the same result (the first line of the key, every CR out, the spaces around it
# dropped), byte for byte (LC_ALL=C: a value that is not valid UTF-8 is read as sed read it).
cfg(){ local _cv _cn; _cfg_get "$1" && printf '%s%s' "$_cv" "$_cn"; return 0; }
# cfgv VAR KEY: the same value into VAR (as $(cfg KEY) gives it: without the newline after it), with no subshell: every
# $(cfg ...) is a fork of the shell, and the kiosk asks for dozens of values before each sign-in screen (0.4.3)
cfgv(){ local _cv _cn; _cfg_get "$2" || _cv=""; printf -v "$1" '%s' "$_cv"; }
# The three files read once into memory (0.4.3): cfg_load keeps them, and cfg and cfgv read that copy until cfg_load runs
# again; cfg_unload goes back to the files. For a caller that asks for many values in a row and knows when the files
# change (the kiosk: before each sign-in screen and each connection, after it saves). The same values byte for byte.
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
# cfgsrc KEY: the file a setting comes from (device, site or defaults), for a message that has to say where a value that
# the validator refuses was set; empty when no file defines it
cfgsrc(){
  local f
  for f in "$OTR_CONF" "$OTR_SITE" "$OTR_DEFAULTS"; do
    [ -f "$f" ] && grep -q "^$1=" "$f" && { echo "$f"; return; }
  done
}
# cfg_base KEY: what the device would have if it did not set the key itself (site file, then defaults). save-config.sh
# stores a key only when its value differs from this one, so the device file holds the choices of this device and not a
# copy of every default: a new site.conf still reaches the device for everything it did not change.
cfg_base(){
  local f
  for f in "$OTR_SITE" "$OTR_DEFAULTS"; do
    [ -f "$f" ] && grep -q "^$1=" "$f" && { sed -n "s/^$1=//p" "$f" | head -1 | tr -d '\r' | sed 's/^ *//; s/ *$//'; return; }
  done
}
# The environment (0.3.0): domain (an Active Directory domain: brokers, collections, central management) or workgroup
# (computers not in a domain: one PC or virtual machine). SETUP when set, else guessed from what is there: a device
# with a domain keeps every setting in view, one in a workgroup sees only what applies. Empty = nothing set yet (the
# first start asks).
# a web page in the settings (web button or kiosk page): the only reason a device has a browser (0.3.1)
web_used(){ local w; w=$(cfg WEB_BUTTON); [ -n "$(cfg KIOSK_URL)" ] || { [ -n "$w" ] && [ "$w" != none ]; }; }
# the anonymous data for the project (ANON_STATS, stats.sh): full, errors or off; on and the words of before 0.3.3 are
# full. $1 instead of the setting when given
anon_level(){ case "$(echo "${1:-$(cfg ANON_STATS)}" | tr "A-Z" "a-z")" in off|no|0|false|disattivato|spento|uit) echo off ;; errors|errori|error|errors-only|fouten) echo errors ;; *) echo full ;; esac; }
# chosen on this device or for the site: a new device that has neither is asked at its first start (kiosk.sh)
anon_decided(){ grep -qs "^ANON_STATS=" "$OTR_CONF" "$OTR_SITE"; }
setup_kind(){ local s d l f m x
  cfgv s SETUP; case "$s" in domain|workgroup) echo "$s"; return ;; esac
  cfgv d DOMAIN; cfgv l LOAD_BALANCE_INFO; cfgv f BROKER_FALLBACK; cfgv m MGMT_SHARE; cfgv x DOT1X
  if [ -n "$d$l$f$m" ] || [ "$x" = peap ] || [ "$x" = tls ]; then echo domain
  elif cfgv s BROKER; [ -n "$s" ]; then echo workgroup
  fi
}
# a device with central settings (a management folder, the manager): the site decides, nothing is asked on the screen
managed(){ [ -s "$OTR_LIB/central-common.conf" ]; }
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
# the dark backgrounds; on light ones it is washed out, so there the same logo on its dark card (0.3.6). A picture of
# the site has no card next to it and is always used as it is.
otr_image_splash(){ if [ -f "$OTR/branding/splash-card.png" ] && bg_light "$1" "$2"; then echo "$OTR/branding/splash-card.png"; else echo "$OTR/branding/splash.png"; fi; }

# event log: one line per event, English, sent to the management folder by report.sh
ev(){ echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$OTR_EVENTS" 2>/dev/null; }
# a software update installing now (auto-update.sh install, started as the transient unit openthinrdp-update). Not
# "systemctl is-active": once that unit is collected, every query makes systemd log "Failed to open
# /run/systemd/transient/openthinrdp-update.service" (the kiosk asks every 5 s: 10000 lines a day)
# (root's process only: a command line of another account that names the script is not an update)
updating(){ pgrep -u 0 -f -- "$OTR/auto-update.sh install" >/dev/null 2>&1; }

# The name to connect to with Kerberos. The ticket is for TERMSRV/<server name>, and a name shared by several servers
# (a round-robin alias for the brokers) or an IP address is nobody's: the Kerberos library then looks the address up
# by itself and may pick another broker than the one connected to, which cannot open the ticket (KRB_ERROR,
# SEC_E_INTERNAL_ERROR). So the device picks one of the addresses and uses that server's own name, when its address
# leads back to it; otherwise the name stays as it is. A :port stays on the result.
krb_host(){
  local h=${1%:*} p="" ip n
  [ "$h" = "$1" ] || p=":${1##*:}"
  # each question to DNS 5 s at most (0.4.3): with the DNS servers down a lookup waited for the resolver's own
  # timeouts, 20 s and more each, before the connection even started
  ip=$(timeout 5 getent ahostsv4 "$h" 2>/dev/null | awk '{print $1}' | sort -u | shuf -n 1)
  [ -n "$ip" ] || { echo "$1"; return; }
  n=$(timeout 5 getent hosts "$ip" 2>/dev/null | awk '{print $2; exit}')
  if [[ $n == *.* ]] && timeout 5 getent ahostsv4 "$n" 2>/dev/null | awk '{print $1}' | grep -qx "$ip"; then echo "$n$p"; else echo "$1"; fi
}
# host and port of a "name[:port]" setting, separated by a space (3389 when there is no port, or the port given second:
# 443 for an RD Gateway); nothing for an empty one
host_port(){ [ -n "$1" ] || return 0; local h=${1%:*}; [ "$h" = "$1" ] && echo "$1 ${2:-3389}" || echo "$h ${1##*:}"; }

# Interface language: English first, so a text missing from a translation stays readable. The texts are the one file
# of each language (translations/<code>.txt of the project, the same file for every program of OpenThinRDP), in the
# image as lang/<code>.txt; config\lang\<code>.txt of the management folder may add a language or improve one (checked
# by otr_lang_check before report.sh copies it to $OTR_LIB/lang). "key = text" a line, a text on more lines goes on
# with the next lines starting with |, # a comment. Read as text, never run: each text becomes the variable L_<key>,
# only for the keys of English. A translated text stays English when it would print something else: printf directives
# (%s, %d) not as many as in English (a missing %s would print the wrong value); one used as a printf format (English
# has a %s or %d) with any other % in it (a %b, %q or %n would print something else or nothing; such a text writes a
# literal % as %%); a <...> that is not the markup the screens take (<b>, <small>, <code>) where English has none.
OTR_LANG_USER=$OTR_LIB/lang
# the rules of a text, in awk: the program that reads the files (otr_lang_texts) and the one that checks one
# (otr_lang_check) share them
OTR_LANG_AWK='
function dirs(v,  t) { t = v; gsub(/%%/, "", t); return gsub(/%[sd]/, "", t) }
function pct(v,  t) { t = v; gsub(/%%/, "", t); gsub(/%[sd]/, "", t); return index(t, "%") > 0 }
# the <...> of a text that are not the markup the screens take (<b>, <small>, <code>): placeholders as <host>, which a
# translation translates, as many as in English
function odd(v,  t, g, n) {
  t = v
  while (match(t, /<[^>]*>?/)) {
    g = substr(t, RSTART, RLENGTH); t = substr(t, RSTART + RLENGTH)
    if (g != "<b>" && g != "</b>" && g != "<small>" && g != "</small>" && g != "<code>" && g != "</code>") n++
  }
  return n + 0
}
function same(v, e,  n) { n = dirs(e); return dirs(v) == n && (n == 0 || !pct(v)) && odd(v) == odd(e) }
# one line of a file: E = an entry (K key, V text), C = a continuation (V its text), B = blank or a comment, X = not
# a line of the file, Z = a control character
function line(l) {
  if (l ~ /^[ \t]*(#|$)/) return "B"
  if (l ~ /[\001-\010\013\014\016-\037\177]/) return "Z"
  if (match(l, /^[ \t]*\|/)) { V = substr(l, RLENGTH + 1); sub(/^ /, "", V); return "C" }
  if (match(l, /^[ \t]*[A-Za-z][A-Za-z0-9_]*[ \t]*=/)) {
    K = substr(l, 1, RLENGTH - 1); gsub(/[ \t]/, "", K); V = substr(l, RLENGTH + 1); sub(/^ /, "", V); return "E"
  }
  if (l ~ /^[ \t]*\[[A-Za-z]+\][ \t]*$/) return "B"
  return "X"
}
function clean(l) { if (FNR == 1 && substr(l, 1, 3) == "\357\273\277") l = substr(l, 4); sub(/\r$/, "", l); return l }'
# otr_lang_texts <English> [<language>]: key \1 text \1 ..., every key of English, with the text of the language
# where it has one that keeps the rules
otr_lang_texts(){ LC_ALL=C awk "$OTR_LANG_AWK"'
  FNR == 1 { f++; k = "" }
  { y = line(clean($0)) }
  y == "E" { k = K; if (f == 1) { if (!(k in E)) O[++n] = k; E[k] = V } else T[k] = V; next }
  y == "C" && k != "" { if (f == 1) E[k] = E[k] "\n" V; else T[k] = T[k] "\n" V; next }
  { k = "" }
  END { for (i = 1; i <= n; i++) { k = O[i]; v = E[k]; if ((k in T) && T[k] != "" && same(T[k], E[k])) v = T[k]; printf "%s\001%s\001", k, v } }
  ' "$@"; }
# otr_lang_load <English> [<language>]: the texts as L_<key>. Through a here-string, not a pipe: bash reads a pipe for
# mapfile one byte at a time (0.4 s for the 300 KB of texts), a here-string this long from a file of its own, in blocks
otr_lang_load(){ local -a a; local i
  mapfile -d $'\x01' -t a <<< "$(otr_lang_texts "$@")"
  for ((i = 0; i + 1 < ${#a[@]}; i += 2)); do printf -v "L_${a[i]}" '%s' "${a[i + 1]}"; done; }
# The rules of a language file that does not come with the image (config\lang\xx.txt of the management folder; the
# manager checks the same before it puts one there). Refused = the whole file is not taken: the reason on stdout,
# return 1. Otherwise the notes (keys this version does not have, texts kept in English), one per line, return 0.
#   <file> [code]   code = the name it will have (two letters, not en)
otr_lang_check(){
  local f=$1 c=${2-}
  if [ -n "$c" ]; then [[ $c =~ ^[a-z]{2}$ ]] && [ "$c" != en ] || { echo "the name must be the two letters of the language, as pt.txt (en is the image's)"; return 1; }; fi
  [ -f "$f" ] || { echo "no such file"; return 1; }
  [ "$(stat -c %s "$f")" -le 2097152 ] || { echo "larger than 2 MB"; return 1; }
  iconv -f UTF-8 -t UTF-8 "$f" >/dev/null 2>&1 || { echo "not UTF-8 text"; return 1; }
  LC_ALL=C awk "$OTR_LANG_AWK"'
  function no(why) { print why; bad = 1; exit 1 }
  function list(what, a, m,  i, s) { for (i = 1; i <= m && i <= 10; i++) s = s (i > 1 ? " " : "") a[i]; if (m > 10) s = s " and " (m - 10) " more"; if (m) print what ": " s }
  FNR == 1 { f++; k = "" }
  f == 1 { y = line(clean($0)); if (y == "E") { k = K; E[k] = V } else if (y == "C" && k != "") E[k] = E[k] "\n" V; else k = ""; next }
  {
    l = clean($0)
    if (length(l) > 4096) no("line " FNR " is longer than 4096 bytes")
    y = line(l)
    if (y == "Z") no("line " FNR ": a control character")
    if (y == "X") no("line " FNR " is not key = text")
    if (y == "C") { if (k == "") no("line " FNR " goes on a text (|) with no text before it"); T[k] = T[k] "\n" V; next }
    k = ""
    if (y == "E") { k = K; if (!(k in T)) O[++n] = k; T[k] = V }
  }
  END {
    if (bad) exit 1
    if (T["LANG_NAME"] == "") { print "the line LANG_NAME = ... with the name of the language is missing"; exit 1 }
    for (i = 1; i <= n; i++) { k = O[i]; if (!(k in E)) U[++u] = k; else if (T[k] != "" && !same(T[k], E[k])) G[++g] = k }
    list("keys this version does not have, ignored", U, u)
    list("texts kept in English (not the same %s as English, a % that is not %s, %d or %%, or a <...> English does not have)", G, g)
  }' "$OTR/lang/en.txt" "$f"; }
# the file of a language: the management folder's (it may improve one of the image), else the image's
otr_lang_file(){ [[ $1 =~ ^[a-z]{2}$ ]] || return 1
  if [ "$1" != en ] && [ -f "$OTR_LANG_USER/$1.txt" ]; then echo "$OTR_LANG_USER/$1.txt"; elif [ -f "$OTR/lang/$1.txt" ]; then echo "$OTR/lang/$1.txt"; else return 1; fi; }
# signed = the file in use is the image's, or the same bytes
otr_lang_signed(){ local f; f=$(otr_lang_file "$1") || return 1; [ "$f" = "$OTR/lang/$1.txt" ] || cmp -s "$f" "$OTR/lang/$1.txt"; }
# every language there is a file for: en first, then the others by code
otr_langs(){ { echo en; for f in "$OTR"/lang/*.txt "$OTR_LANG_USER"/*.txt; do [ -f "$f" ] && basename "$f" .txt; done | grep -xE '[a-z]{2}' | grep -vx en | sort -u; }; }
# the name a language gives itself (LANG_NAME of its file), else its code
otr_lang_name(){ local f n; f=$(otr_lang_file "$1") || { echo "$1"; return; }
  n=$(sed -n 's/^[ \t]*LANG_NAME[ \t]*= \{0,1\}\(.*\)\r\{0,1\}$/\1/p' "$f" | head -1); echo "${n:-$1}"; }
# The keyboard layout of the device (X and console): KEYBOARD, or when it is not set the usual one of the language
# (#269: with a French interface the keyboard stayed American, typing the PIN was hard and a layout set by hand with
# setxkbmap was gone after an update). Dutch and Chinese keyboards are American ones.
otr_lang_kbd(){ case "$1" in it|de|fr|es) echo "$1" ;; *) echo us ;; esac; }
otr_keyboard(){ local k; k=$(cfg KEYBOARD); [ -n "$k" ] && { echo "$k"; return; }
  otr_lang_kbd "$(cfg LANGUAGE)"; }
# the keyboards offered on the screens (settings, first start): "code<TAB>name", the name in its own language
otr_kbds(){ printf '%s\t%s\n' us "English (US)" gb "English (UK)" it Italiano de Deutsch fr Français es Español \
  pt Português br "Português (Brasil)" ch "Schweiz / Suisse" be "Belgique / België" nl Nederlands dk Dansk se Svenska \
  no Norsk fi Suomi pl Polski cz Čeština hu Magyar tr Türkçe latam "Español (Latinoamérica)"; }
# The question of the language and the keyboard at the first start is open (kiosk.sh region_question; save-config.sh
# takes its answer without the PIN): a new device (no broker, no kind of setup chosen) without a management folder,
# whose language neither the device nor its site file set
region_open(){ [ -z "$(cfg BROKER)" ] && [ -z "$(setup_kind)" ] && ! managed &&
  ! grep -qs "^LANGUAGE=" "$OTR_CONF" "$OTR_SITE"; }
otr_lang(){ local l f; l=$(cfg LANGUAGE)
  if [ "$l" != en ] && f=$(otr_lang_file "$l"); then otr_lang_load "$OTR/lang/en.txt" "$f"; else otr_lang_load "$OTR/lang/en.txt"; fi; }

# never switch off in the middle of a software update (an interrupted install is only retried 10 minutes later):
# wait for it, 15 minutes at most. The same test as updating (0.4.3: it asked systemctl, which logs a line for every
# question about the unit once it is collected, see there)
wait_update(){ local i; for ((i = 0; i < 180; i++)); do updating || return 0; sleep 5; done; }

# an installed system that boots its own initramfs (not the live system of the ISO): GRUB on a PC, the firmware
# partition of the Raspberry Pi image (raspi-firmware copies every new initramfs there)
otr_installed(){ { [ -f /etc/default/grub ] && [ -d /boot/grub ]; } || [ -f /boot/firmware/config.txt ]; }
# grub_setup: the boot menu of a PC installed from the ISO, once. Direct and silent: no menu, no kernel or systemd
# messages, the splash until the sign-in screen. Installed alongside Windows (the installer's entry of that name, the
# mark $OTR_LIB/.dualboot): the menu stays, 5 s, with Windows in it. One update-grub for both; a failed one is tried
# again at the next start. Since 0.4.3 at the end of the installation (install-finish.sh: the first start is silent
# too, before it showed the messages of systemd) and at boot (boot.sh: a PC installed before). OTR_GRUB: the tests.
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

# the fingerprint of the first key in an OpenPGP public key file (armored or binary), upper case, as the manager
# shows it; fails when the file is missing or holds no version 4 key
key_fingerprint(){
  [ -s "$1" ] || return 1
  python3 - "$1" <<'PY'
import sys, base64, hashlib
d = open(sys.argv[1], 'rb').read()
if b'-----BEGIN PGP' in d:
    t = d.decode('ascii', 'replace').replace('\r', '').split('\n')
    i = next(n for n, l in enumerate(t) if l.startswith('-----BEGIN PGP'))
    while t[i].strip(): i += 1
    b = ''
    for l in t[i + 1:]:
        if l.startswith('-----END') or (l.startswith('=') and len(l.strip()) == 5): break
        b += l.strip()
    d = base64.b64decode(b)
c = d[0]
if c & 0x40:
    tag, o = c & 0x3f, d[1]
    if o < 192: n, s = o, 2
    elif o < 224: n, s = ((o - 192) << 8) + d[2] + 192, 3
    else: n, s = int.from_bytes(d[2:6], 'big'), 6
else:
    tag, lt = (c >> 2) & 0xf, c & 3
    w = [1, 2, 4][lt]; n, s = int.from_bytes(d[1:1 + w], 'big'), 1 + w
body = d[s:s + n]
if tag != 6 or body[0] != 4: sys.exit(1)
print(hashlib.sha1(b'\x99' + len(body).to_bytes(2, 'big') + body).hexdigest().upper())
PY
}

# ---- Post-quantum signatures: ML-DSA-65 (FIPS 204) next to the OpenPGP Ed25519 ones, so that a forgery needs both
# broken. <file>.mldsa holds two lines: "OTR-MLDSA65 1", then the signature of the exact bytes of <file> (pure
# ML-DSA-65, empty context, 3309 bytes) in base64 on one line. The public keys are PEM files (SubjectPublicKeyInfo,
# what "openssl pkey -pubout" writes): the project one in the image, the one of the site sent by the manager over SSH
# (site-key.sh install-pq) or built into the image. Without a key here a .mldsa is not checked: the device works on
# the OpenPGP signature alone, as before. OpenSSL 3.5 (Debian 13) checks them.
OTR_PQ_PROJECT=$OTR/keys/openthinrdp-release-mldsa.pem
OTR_PQ_SITE=$OTR_ETC/update-key-mldsa.pem
# pq_key_ok <PEM>: an ML-DSA-65 public key (its DER: the 22 bytes of the header with the OID 2.16.840.1.101.3.4.3.18,
# then 1952 bytes of key)
pq_key_ok(){ local d
  [ -s "$1" ] || return 1
  d=$(openssl pkey -pubin -in "$1" -outform DER 2>/dev/null | od -An -tx1 -v | tr -d ' \n')
  [ ${#d} = 3948 ] && [ "${d:0:44}" = 308207b2300b0609608648016503040312038207a100 ]; }
# pq_fingerprint <PEM>: the SHA-256 of the DER of the key, upper case (the manager shows the same)
pq_fingerprint(){ pq_key_ok "$1" || return 1
  openssl pkey -pubin -in "$1" -outform DER 2>/dev/null | sha256sum | cut -c1-64 | tr 'a-f' 'A-F'; }
# pq_verify <file> <file.mldsa> <PEM>...: 0 = a good signature of the file by one of the keys
pq_verify(){ local f=$1 s=$2 h="" b="" k t rc=1; shift 2
  [ -f "$f" ] && [ -f "$s" ] && [ "$(stat -c %s "$s")" -le 8192 ] || return 1
  { IFS= read -r h; IFS= read -r b; } < "$s"; h=${h%$'\r'}; b=${b%$'\r'}
  [ "$h" = "OTR-MLDSA65 1" ] && [[ $b =~ ^[A-Za-z0-9+/]{4412}$ ]] || return 1
  t=$(mktemp) || return 1
  if printf '%s' "$b" | base64 -d > "$t" 2>/dev/null && [ "$(stat -c %s "$t")" = 3309 ]; then
    for k; do
      pq_key_ok "$k" || continue
      openssl pkeyutl -verify -pubin -inkey "$k" -rawin -in "$f" -sigfile "$t" >/dev/null 2>&1 && { rc=0; break; }
    done
  fi
  rm -f "$t"; return $rc; }
# pq_check <channel> <file> <PEM>...: whether the file may be taken as far as ML-DSA goes, after its OpenPGP
# signature was found good (PQWHY says why not). Channels: github, share (the updates), config (the central
# configuration). With none of the keys on this device: yes, as before (SIGN_PQ=required: no). A .mldsa next to the
# file must be good. Without one: yes only while this channel never brought a good one (SIGN_PQ=auto); a good one makes
# it required from then on ($OTR_LIB/pq-required.<channel>, sticky: taking the .mldsa files away is no way back to
# the OpenPGP signature alone); SIGN_PQ=required asks for it always.
pq_check(){ local ch=$1 f=$2 k n=0 m; shift 2; PQWHY=""
  m=$(cfg SIGN_PQ); [ "$m" = required ] || m=auto
  for k; do pq_key_ok "$k" && n=$((n + 1)); done
  if [ $n = 0 ]; then
    [ $m = required ] && { PQWHY="SIGN_PQ=required but this device has no post-quantum key"; return 1; }
    return 0
  fi
  if [ -f "$f.mldsa" ]; then
    pq_verify "$f" "$f.mldsa" "$@" || { PQWHY="its post-quantum signature (.mldsa) is not good"; return 1; }
    [ -f "$OTR_LIB/pq-required.$ch" ] || { mkdir -p "$OTR_LIB"; touch "$OTR_LIB/pq-required.$ch"
      ev "post-quantum signature ($ch): a good one found, required from now on"; }
    return 0
  fi
  [ $m = required ] && { PQWHY="no post-quantum signature (.mldsa), SIGN_PQ=required"; return 1; }
  [ -f "$OTR_LIB/pq-required.$ch" ] && { PQWHY="no post-quantum signature (.mldsa), and this device has had good ones"; return 1; }
  return 0; }
# the channels whose post-quantum signature is required now (for the status file)
pq_required(){ local c r=""; for c in github share config; do [ -f "$OTR_LIB/pq-required.$c" ] && r="$r $c"; done; echo "${r# }"; }

# bytes waiting, unread, in the sockets of a process (TCP and UDP)
recvq(){ ss -tunpH 2>/dev/null | grep "pid=$1," | awk '{s += $3} END {print s + 0}'; }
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
# UDP datagrams this device received and sent so far ("in out"), all sockets: on a thin client nearly all are the
# UDP transport of FreeRDP; the rest (DNS, time) is a few datagrams now and then
# (read by the shell itself: the watchdog asks every 5 s for as long as a session lasts)
# udp_countsv: the same into UDP_IN and UDP_OUT, without a subshell
udp_countsv(){ local k a b c d n=0; UDP_IN=""; UDP_OUT=""
  while read -r k a b c d _; do [ "$k" = Udp: ] && { n=$((n + 1)); [ $n = 2 ] && { UDP_IN=$a; UDP_OUT=$d; return 0; }; }; done < /proc/net/snmp
  return 1; }
udp_counts(){ local UDP_IN UDP_OUT; udp_countsv && echo "$UDP_IN $UDP_OUT"; }
