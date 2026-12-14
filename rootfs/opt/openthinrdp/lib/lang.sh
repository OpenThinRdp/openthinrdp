# The texts of the screens in the language of the device, and its keyboard. Part of lib/common.sh (moved out of it as it
# was, 0.4.5), sourced by it: whoever sources common.sh has these too.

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
