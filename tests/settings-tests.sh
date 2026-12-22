# Tests of the settings: layers, validation, texts, USB devices by interface, saving, the central configuration, status.
# Sourced by run-tests.sh (ok, $OTR and what the parts before set up), in its order.
# --- layers: device > site > defaults
ok "default when nothing set" '[ "$(cfg TRANSPORT)" = auto ]'
printf 'TRANSPORT=udp\nTITLE=Site title\n' > /etc/openthinrdp/site.conf
ok "site overrides default" '[ "$(cfg TRANSPORT)" = udp ]'
printf 'TRANSPORT=tcp\n' > /etc/openthinrdp/openthinrdp.conf
ok "device overrides site" '[ "$(cfg TRANSPORT)" = tcp ]'
printf 'TITLE=\n' >> /etc/openthinrdp/openthinrdp.conf
ok "empty device value clears the site value" '[ -z "$(cfg TITLE)" ]'
: > /etc/openthinrdp/openthinrdp.conf; : > /etc/openthinrdp/site.conf
ok "cfg_num falls back on garbage" '[ "$(printf "SHUTDOWN_SECS=abc\n" > /etc/openthinrdp/openthinrdp.conf; cfg_num SHUTDOWN_SECS 10)" = 10 ]'
ok "kv: the first line of the key in the first file that has it, CR out; a key is no pattern; nothing and 1 when none has it" '( printf "version=0.4.8\r\nversion=0.1\nfile=a.tgz\n" > /tmp/kv1; printf "file=b.tgz\nmajor=1\n" > /tmp/kv2; [ "$(kv version /tmp/kv1 /tmp/kv2)" = 0.4.8 ] &&
  [ "$(kv major /tmp/none /tmp/kv1 /tmp/kv2)" = 1 ] && [ "$(kv file /tmp/kv1 /tmp/kv2)" = a.tgz ] && [ -z "$(kv "vers.*" /tmp/kv1)" ] &&
  ! kv nothing /tmp/kv1 /tmp/kv2; r=$?; rm -f /tmp/kv1 /tmp/kv2; exit $r )'
: > /etc/openthinrdp/openthinrdp.conf

# --- validation (save-config.sh --print changes nothing)
ok "empty input is valid with defaults" 'check x ""'
ok "hostname only digits refused" '! check x "HOSTNAME=12345"'
ok "good hostname" 'check x "HOSTNAME=reception-1"'
ok "static without DNS refused" '! check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=192.0.2.1")"'
ok "static gateway in another network refused" '! check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=198.51.100.1\nDNS1=192.0.2.53")"'
ok "good static" 'check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=192.0.2.1\nDNS1=192.0.2.53")"'
ok "bad netmask refused" '! check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.0.255.0\nGATEWAY=192.0.2.1\nDNS1=192.0.2.53")"'
ok "share with one backslash refused" '! check x "MGMT_SHARE=\\fileserver\\thinclients"'
ok "salted PIN hash accepted" 'check x "SETTINGS_PIN_SHA256=pbkdf2-sha256:600000:$(printf %032d 0):$(printf 1234 | sha256sum | cut -c1-64)"'
PLAIN=$(printf 1234 | sha256sum | cut -c1-64)
ok "PIN hash of the first format (plain SHA-256) refused on a new save: a short PIN is reversed from it in seconds" '! check x "SETTINGS_PIN_SHA256=$PLAIN"'
# one already on a device is not an error of every later save (it stays until the right PIN upgrades it, lib/common.sh)
printf 'SETTINGS_PIN_SHA256=%s\n' "$PLAIN" > $OTR_SITE
ok "PIN hash of the first format already on the device: kept as it is, no error, the value of the file of root" 'check x "TITLE=a" && check x "SETTINGS_PIN_SHA256=$PLAIN" && [ "$(otr_pin_hash)" = "$PLAIN" ] && ! grep -q SETTINGS_PIN_SHA256 $OTR_SITE'
: > $OTR_SITE; rm -f $OTR_PIN $OTR_PIN_SITE
ok "malformed PIN hash refused" '! check x "SETTINGS_PIN_SHA256=pbkdf2-sha256:600000:short:$(printf 1234 | sha256sum | cut -c1-64)"'
# the limits of the Wi-Fi are bytes: a name of 32, a passphrase of 8-63 (the image runs in UTF-8, where ${#x} counts characters)
E17=$(printf '\xc3\xa9%.0s' $(seq 1 17)); E16=$(printf '\xc3\xa9%.0s' $(seq 1 16)); E32=$(printf '\xc3\xa9%.0s' $(seq 1 32)); E31=$(printf '\xc3\xa9%.0s' $(seq 1 31))
ok "Wi-Fi name: counted in bytes (17 accented letters = 34 refused, 16 = 32 accepted), also the other networks" '! LC_ALL=C.UTF-8 check x "WIFI_SSID=$E17" && LC_ALL=C.UTF-8 check x "WIFI_SSID=$E16" &&
  printf "WIFI_SSID_2=%s\n" "$E17" > "$T" && LC_ALL=C.UTF-8 $OTR/save-config.sh "$T" --print | grep -qF "$(otr_lang; printf %s "$L_BAD_SSID")" && printf "WIFI_SSID_2=%s\n" "$E16" > "$T" && ! LC_ALL=C.UTF-8 $OTR/save-config.sh "$T" --print | grep -qF "$(otr_lang; printf %s "$L_BAD_SSID")"'
ok "Wi-Fi passphrase: counted in bytes (32 accented letters = 64 refused, 31 = 62 accepted), also the other networks" '! LC_ALL=C.UTF-8 check x "$(printf "WIFI_SSID=Net\nWIFI_PSK=%s" "$E32")" && LC_ALL=C.UTF-8 check x "$(printf "WIFI_SSID=Net\nWIFI_PSK=%s" "$E31")" &&
  ! LC_ALL=C.UTF-8 check x "$(printf "WIFI_SSID_2=Net\nWIFI_PSK_2=%s" "$E32")" && LC_ALL=C.UTF-8 check x "$(printf "WIFI_SSID_2=Net\nWIFI_PSK_2=%s" "$E31")"'
ok "good share" 'check x "MGMT_SHARE=\\\\fileserver\\thinclients"'
ok "app button without URL refused" '! check x "WEB_BUTTON=app"'
ok "kiosk without page refused" '! check x "WEB_BUTTON=kiosk"'
ok "URL with a quote refused" '! check x "WEB_URL=https://example.com/a\"b"'
ok "title with markup refused" '! check x "TITLE=<b>x</b>"'
ok "SSID with a quote refused" '! check x "$(printf "WIFI_SSID=a\"b")"'
ok "SSID with a pipe refused" '! check x "$(printf "WIFI_SSID=a|b")"'
ok "Wi-Fi password without SSID refused" '! check x "WIFI_PSK=password123"'
ok "Wi-Fi on with SSID and password accepted (no adapter needed)" 'check x "$(printf "WIFI=on\nWIFI_SSID=Office\nWIFI_PSK=password123")"'
# a network set without its key could never be joined: refused, the password is asked for. A Wi-Fi that was on and
# whose key is lost later (TPM) is saved with the rest by the settings dialog (--heal): see the tests below
ok "Wi-Fi set now without a key: refused" '! check x "$(printf "WIFI=on\nWIFI_SSID=Office")"'
printf '#!/bin/bash\nexit 1\n' > $OTR/apply.sh; printf "TITLE=apply-fails\n" > "$T"; ap_out=$($OTR/save-config.sh "$T" 2>&1); ap_rc=$?
printf '#!/bin/bash\nexit 0\n' > $OTR/apply.sh; sed -i '/^TITLE=/d' $OTR_CONF
ok "save: apply.sh failing does not hide it: saved (exit 0), a NOTE line for the dialog and the events say it is not all in use yet" '[ $ap_rc = 0 ] && [ "$(grep "^NOTE: " <<< "$ap_out")" = "NOTE: $(. $OTR/lib/common.sh; otr_lang; echo "$L_BAD_APPLY")" ] && grep -q "saved, but not all of them are in use yet: apply.sh failed" $OTR_EVENTS'
ok "SESSION_THRESHOLD is no longer a setting: a value of it is not checked" 'check x "SESSION_THRESHOLD=200"'
ok "bad days refused" '! check x "POWER_ON_DAYS=1289"'
ok "bad time refused" '! check x "POWER_ON_TIME=25:00"'
ok "bad USB id refused" '! check x "USB_REDIRECT=1eaf:00x9"'
ok "a language code that is not two letters refused" '! check x "LANGUAGE=x1" && ! check x "LANGUAGE=xyz"'
# a language with no file here (central settings ahead of the language files): English, said in the events
ok "a language with no file on the device: saved as English, not refused" 'printf "LANGUAGE=xx\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "LANGUAGE=en"'
ok "Dutch accepted" 'check x "LANGUAGE=nl"'
ok "German accepted" 'check x "LANGUAGE=de"'
ok "French accepted" 'check x "LANGUAGE=fr"'
# --- the texts: the one file of each language (translations/<code>.txt, in the image lang/<code>.txt), read as text and
# never run; languages from the management folder
LK=$(grep -oE '^[A-Za-z][A-Za-z0-9_]* =' $OTR/lang/en.txt | tail -1 | cut -d' ' -f1)
ok "language files: every text of English is L_<key>, a translation over it, English where it has none or an empty one; a text on more lines joined" '( otr_lang_load $OTR/lang/en.txt $OTR/lang/it.txt; k=L_$LK; [ -n "$L_SIGNIN" ] && [ "$L_SIGNIN" != "Sign in" ] &&
  [ -n "$L_LANG_NAME" ] && [ "$L_LANG_NAME" != English ] && [ -n "${!k}" ] ) &&
  ( printf "LANG_NAME = E\nSIGNIN = Sign in\nHELP_X = c\nNEXT = Next\n" > /tmp/otr-e.txt; printf "\xEF\xBB\xBFLANG_NAME = X\r\nSIGNIN =\r\n  HELP_X  =  a\r\n  | b\r\n|c\r\n[devices]\r\n" > /tmp/otr-l.txt; otr_lang_load /tmp/otr-e.txt /tmp/otr-l.txt; [ "$L_SIGNIN" = "Sign in" ] &&
  [ "$L_LANG_NAME" = X ] && [ "$L_HELP_X" = " a$(printf "\nb\nc")" ] && [ "$L_NEXT" = Next ] )'
printf 'LANG_NAME = E\nSIGNIN = a $(touch /tmp/otr-pwn1) `touch /tmp/otr-pwn2` $HOME "q" \\" %%s\nOTR = /tmp\nNOT_A_KEY = x\ntouch /tmp/otr-pwn3\nCONNECT = $(touch /tmp/otr-pwn4)\n' > /tmp/otr-evil.txt
ok "language files: \$(...), backticks and quotes stay text, nothing runs, no other variable is set, keys outside English are ignored" '( b=$(compgen -v | grep -v "^L_" | grep -vxE "BASH_.*|_|b|PIPESTATUS"); otr_lang_load $OTR/lang/en.txt /tmp/otr-evil.txt; [ "$L_SIGNIN" = "Sign in" ] &&
  [ "$L_CONNECT" = "\$(touch /tmp/otr-pwn4)" ] && [ "$OTR" = /opt/openthinrdp ] && [ -z "${L_NOT_A_KEY+x}" ] && [ "$(compgen -v | grep -v "^L_" | grep -vxE "BASH_.*|_|b|PIPESTATUS")" = "$b" ] ) &&
  ! ls /tmp/otr-pwn* >/dev/null 2>&1'
ok "every language of the image names itself (LANG_NAME) and has its days and months on the sign-in screen; the list of the settings comes from the files" '( for f in $OTR/lang/*.txt; do c=$(basename $f .txt); grep -q "^LANG_NAME = ..*$" $f ||
  { echo "no LANG_NAME: $c"; exit 1; }; [ $c = en ] || grep -q "^ *\(DAYS = {\)\?.$c.: (" $OTR/screens/clock.py || { echo "missing in clock.py: $c"; exit 1; }; otr_langs | grep -qx $c ||
  exit 1; done; [ "$(otr_lang_name de)" = Deutsch ] && grep -q "done < <(otr_langs)" $KSH && ! grep -q "local -a LNV=(en " $KSH )'
mkdir -p $OTR_LIB/lang; sed 's/^LANG_NAME = .*/LANG_NAME = Esperanto/; s/^SIGNIN = .*/SIGNIN = Ensaluti/' $OTR/lang/en.txt > $OTR_LIB/lang/eo.txt; cp $OTR/lang/it.txt $OTR_LIB/lang/it.txt
ok "a language of the management folder: in the list as not signed, accepted by LANGUAGE, its texts used; the same bytes as the image's is signed" '[ "$(otr_lang_file eo)" = $OTR_LIB/lang/eo.txt ] &&
  ! otr_lang_signed eo && otr_lang_signed it && otr_lang_signed de && otr_langs | grep -qx eo && [ "$(otr_lang_name eo)" = Esperanto ] && check x "LANGUAGE=eo" && ! check x "LANGUAGE=e1" &&
  ( printf "LANGUAGE=eo\n" > $OTR_CONF; otr_lang; [ "$L_SIGNIN" = Ensaluti ] && [ "$L_CONNECT" = Connect ] )'
printf 'LANGUAGE=xx\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "a language with no file, saved: English, and the events say which one was missing" '[ "$(cfg LANGUAGE)" = en ] &&
  grep -q "settings: language xx has no file on this device (not in the image, not in config.lang of the management folder): English" $OTR_EVENTS'
: > $OTR_CONF; rm -rf $OTR_LIB/lang
# the checks of a language file before it is taken (otr_lang_check): every language of the image passes as it is; a
# file that is not a language file is refused with the reason, the first one found; a text that would print something
# else stays English, as a note
ok "language check: every language of the image passes, with no note" '( for f in $OTR/lang/*.txt; do c=$(basename $f .txt); [ $c = en ] && c=""; o=$(otr_lang_check $f $c) ||
  { echo "$f: $o"; exit 1; }; [ -z "$o" ] || { echo "$f: $o"; exit 1; }; done )'
LC=$(mktemp -d); N='LANG_NAME = Test'
lc(){ printf '%s\n' "$N" "$@" > $LC/xx.txt; otr_lang_check $LC/xx.txt xx; }
lcb(){ local o; o=$(lc "${@:2}") && return 1; [ "$o" = "$1" ] || { echo "got: $o"; return 1; }; }
NOTE="texts kept in English (not the same %s as English, a % that is not %s, %d or %%, or a <...> English does not have)"
ok "language check: a wrong name, or en, refused" '[ "$(otr_lang_check $OTR/lang/it.txt IT)" = "the name must be the two letters of the language, as pt.txt (en is the image'"'"'s)" ] &&
  ! otr_lang_check $OTR/lang/it.txt en >/dev/null && ! otr_lang_check $OTR/lang/it.txt xyz >/dev/null && [ "$(otr_lang_check $LC/none.txt xx)" = "no such file" ]'
ok "language check: larger than 2 MB, not UTF-8, a line too long" '{ echo "$N"; head -c 2100000 /dev/zero | tr "\0" "#"; } > $LC/xx.txt; [ "$(otr_lang_check $LC/xx.txt xx)" = "larger than 2 MB" ] &&
  printf "LANG_NAME = \xff\xfe\n" > $LC/xx.txt && [ "$(otr_lang_check $LC/xx.txt xx)" = "not UTF-8 text" ] && lcb "line 2 is longer than 4096 bytes" "SIGNIN = $(head -c 5000 /dev/zero | tr "\0" a)"'
ok "language check: a line that is not key = text, a | with no text before it, a control character refused; \$( ) and backticks are text, nothing runs" 'lcb "line 2 is not key = text" "touch /tmp/otr-pwnc" &&
  lcb "line 3 goes on a text (|) with no text before it" "" "  | x" && lcb "line 2: a control character" "SIGNIN = a$(printf "\033")[31mb" &&
  [ -z "$(lc "SIGNIN = \$(touch /tmp/otr-pwnc) \`id\` \$HOME \"q\"")" ] && [ ! -e /tmp/otr-pwnc ]'
ok "language check: markup other than <b> <small> <code> stays English (a note); a placeholder <...> as English has it is translated" '[ "$(lc "SIGNIN = <img src=x onerror=y>")" = "$NOTE: SIGNIN" ] &&
  [ "$(lc "SIGNIN = x <a")" = "$NOTE: SIGNIN" ] && [ -z "$(lc "SIGNIN = <b>a</b> <small>b</small> <code>c</code> \"q\" 50%%")" ] &&
  P=$(grep -m1 -oE "^[A-Za-z][A-Za-z0-9_]* = [^<%{]*<[a-z][^>]*>[^<%{]*$" $OTR/lang/en.txt | cut -d" " -f1) && [ -z "$(lc "$P = x <y>")" ] && [ "$(lc "$P = x <y> <z>")" = "$NOTE: $P" ]'
ok "language check: the name of the language missing refused" '( N="# no name"; lcb "the line LANG_NAME = ... with the name of the language is missing" "SIGNIN = x" )'
K=$(grep -m1 -oE '^[A-Z][A-Z0-9_]* = [^%]*%s' $OTR/lang/en.txt | cut -d' ' -f1)
ok "language check: keys this version does not have and texts with other %s are only notes, the file is taken" 'o=$(lc "NOT_A_KEY = x" "$K = no place for the name") &&
  [ "$o" = "$(printf "keys this version does not have, ignored: NOT_A_KEY\n%s: %s" "$NOTE" "$K")" ]'
ok "language files: a text with other %s than English is not read, the English one stays (no printf of a wrong text)" '( k=L_$K; otr_lang_load $OTR/lang/en.txt; e=${!k};
  printf "%s\n" "$K = no place for the name" > $LC/xx.txt; otr_lang_load $OTR/lang/en.txt $LC/xx.txt; [ "${!k}" = "$e" ] )'
# the texts with a %s are formats of printf: any other % in them (50% off, %x) printed garbage or ate the value
ok "language files: a format with a % that is not %s, %d or %% is kept in English, as a note; 50%% stays a text" '( k=L_$K; otr_lang_load $OTR/lang/en.txt; e=${!k}; printf "%s\n" "$K = %s at 50% off" > $LC/xx.txt; otr_lang_load $OTR/lang/en.txt $LC/xx.txt; [ "${!k}" = "$e" ] &&
  printf "%s\n" "$K = %s at 50%% off" > $LC/xx.txt && otr_lang_load $OTR/lang/en.txt $LC/xx.txt && [ "${!k}" = "%s at 50%% off" ] ) && [ "$(lc "$K = %x %s")" = "$NOTE: $K" ]'
# every text the kiosk gives printf as its format has a %s or %d in English (else a translation is not checked as one)
ok "kiosk: every text used as a printf format has a %s or %d in English" '( otr_lang_load $OTR/lang/en.txt; for k in $(grep -oE "printf (-v [a-zA-Z_]+ )?\"\\\$L_[A-Za-z0-9_]+\"" $KSH | grep -oE "L_[A-Za-z0-9_]+" | sort -u); do [[ ${!k} == *%[sd]* ]] ||
  { echo "$k"; exit 1; }; done )'
rm -rf $LC; unset -f lc lcb
# report.sh: the copy from the folder, with its own checks and signature, and the removal of a file gone. The helpers of
# report.sh as they are (take, once, signed_ok); only the signature itself stands in (a .sig next to the file)
HS=$(sed -n '/^    sig_ok(){ sig_verify/,/^      cp "\$MNT\/\$1" "\$d"/p' $OTR/lib/report-trust.sh)
LS=$(sed -n '/^    mkdir -p "\$OTR_LANG_USER"; rm -f/,/language \$c removed from the management folder/p' $OTR/lib/report-lang.sh; echo "    done")
ok "report.sh: every file of the folder is copied first into a directory of root and used there; a file that cannot be copied gives nothing" '( MNT=$(mktemp -d); mkdir -p $MNT/config; echo a > $MNT/config/x.conf; echo s > $MNT/config/x.conf.sig; SIGNED=0; SK=/nonexistent; eval "$HS"; f=$(take config/x.conf) &&
  [ "${f%/*}" = "$PRIV" ] && [ "$(stat -c %u:%a $PRIV)" = 0:700 ] && [ "$(cat $f)" = a ] && [ "$(cat $f.sig)" = s ] && echo b > $MNT/config/x.conf && [ "$(cat $f)" = a ] &&
  ! take config/none.conf >/dev/null; r=$?; rm -rf $MNT; exit $r )'
ok "report.sh: languages of the folder copied without CR and BOM, checked, an image language changed only signed, refused ones said once with the reason, a bad name or en skipped, a copy of the old form (.sh) gone" '( MNT=$(mktemp -d); L=$MNT/config/lang; mkdir -p $L $OTR_LIB/lang; E=/tmp/otr-langev; : > $E; ev(){ echo "$*" >> $E; }; SIGNED=0; SK=/nonexistent; eval "$HS"; unsigned(){ [ "${2:-}" = ok ] || echo "unsigned $1" >> $E; }; sig_ok(){ [ -f "$1.sig" ]; }
  printf "\xEF\xBB\xBFLANG_NAME = Esperanto\r\nSIGNIN = Ensaluti\r\nNOT_A_KEY = x\r\n" > $L/eo.txt; cp $OTR/lang/en.txt $L/en.txt; cp $OTR/lang/en.txt $L/EVIL.txt; cp $OTR/lang/de.txt $L/de.txt; echo "L_SIGNIN=\"x\"" > $OTR_LIB/lang/eo.sh
  sed "s/^SIGNIN = .*/SIGNIN = Changed/" $OTR/lang/fr.txt > $L/fr.txt; printf "LANG_NAME = P\ntouch /tmp/otr-pwnl\n" > $L/pt.txt
  eval "$LS"; [ "$(cat $OTR_LIB/lang/eo.txt)" = "$(printf "LANG_NAME = Esperanto\nSIGNIN = Ensaluti\nNOT_A_KEY = x")" ] && [ ! -e $OTR_LIB/lang/en.txt ] && [ ! -e $OTR_LIB/lang/EVIL.txt ] && otr_lang_signed de && [ ! -e $OTR_LIB/lang/fr.txt ] && [ ! -e $OTR_LIB/lang/pt.txt ] && [ ! -e $OTR_LIB/lang/eo.sh ] && [ ! -e /tmp/otr-pwnl ] || { echo files; exit 1; }
  grep -qx "language eo from the management folder (not signed)" $E && grep -qx "language eo: keys this version does not have, ignored: NOT_A_KEY" $E && grep -qx "language fr: a language of the image is replaced only by a signed file" $E && grep -qxF "language pt from the management folder refused: line 2 is not key = text" $E || { cat $E; exit 1; }
  eval "$LS"; [ $(grep -c "^language fr: a language of the image" $E) = 1 ] && [ $(grep -c "^language pt from the management folder refused" $E) = 1 ] || { echo "said twice"; exit 1; }
  touch $L/fr.txt.sig; eval "$LS"; grep -q "^SIGNIN = Changed" $OTR_LIB/lang/fr.txt && grep -qx "language fr from the management folder" $E || { echo "signed fr"; exit 1; }
  printf "LANG_NAME = E\n\n  | x\n" > $L/eo.txt; eval "$LS"; [ ! -e $OTR_LIB/lang/eo.txt ] && grep -qx "language eo from the management folder refused: line 3 goes on a text (|) with no text before it" $E; r=$?
  for c in eo fr pt de; do rm -f $OTR_LIB/said-$(printf lang-$c | md5sum | cut -c1-8); done; rm -rf $MNT $OTR_LIB/lang $E; exit $r )'
ok "report.sh: with CONFIG_SIGNED=required an unsigned language is not taken and a file gone stays; without, a file gone goes" '( MNT=$(mktemp -d); L=$MNT/config/lang; mkdir -p $L; E=/tmp/otr-langev; : > $E; ev(){ echo "$*" >> $E; }; SIGNED=0; SK=/nonexistent; eval "$HS"; unsigned(){ [ "${2:-}" = ok ] || echo "unsigned $1" >> $E; }; sig_ok(){ [ -f "$1.sig" ]; }
  printf "LANG_NAME = Esperanto\nSIGNIN = Ensaluti\n" > $L/eo.txt; printf "LANG_NAME = Ido\n" > $L/io.txt; touch $L/io.txt.sig; SIGNED=1; eval "$LS"
  [ ! -e $OTR_LIB/lang/eo.txt ] && grep -qx "unsigned config/lang/eo.txt" $E && grep -qx "language io from the management folder" $E || { cat $E; exit 1; }
  rm $L/io.txt $L/io.txt.sig; eval "$LS"; [ -e $OTR_LIB/lang/io.txt ] || { echo "io gone with signing on"; exit 1; }
  SIGNED=0; eval "$LS"; [ ! -e $OTR_LIB/lang/io.txt ] && grep -qx "language io removed from the management folder" $E && [ -e $OTR_LIB/lang/eo.txt ]; r=$?
  for c in eo io; do rm -f $OTR_LIB/said-$(printf lang-$c | md5sum | cut -c1-8); done; rm -rf $MNT $OTR_LIB/lang $E; exit $r )'
# the remote computer or broker: name:port too, the fallbacks and the other computers the same way
ok "computer or broker: name:port and address:port accepted, also among the fallbacks" 'check x "BROKER=pc.example.test:3390" && check x "BROKER=192.0.2.10:3390" &&
  check x "BROKER_FALLBACK=rdcb2.example.test:3391 192.0.2.11" && check x "$(printf "SETUP=workgroup\nBROKER=192.0.2.10:3390")"'
ok "computer or broker: port 0, a port above 65535, an empty port and two colons refused" '! check x "BROKER=pc.example.test:0" && ! check x "BROKER=pc.example.test:65536" &&
  ! check x "BROKER=pc.example.test:" && ! check x "BROKER=a:b:3390" && ! check x "BROKER_FALLBACK=rdcb2.example.test:x" && ! check x "CONNECTIONS=pc2:99999"'
ok "without a domain the message names the remote computer, with a domain the broker" 'printf "SETUP=workgroup\nBROKER=bad_name\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -q "Remote computer not valid" &&
  printf "SETUP=domain\nBROKER=bad_name\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -q "^- Broker not valid"'
ok "host_port: the port of name:port, 3389 without one" '[ "$(host_port pc.example.test:3390)" = "pc.example.test 3390" ] && [ "$(host_port 192.0.2.10)" = "192.0.2.10 3389" ]'
ok "host_port: an IPv6 address bare (no port), in brackets, in brackets with a port; the default port given, or none" '[ "$(host_port fd00::1)" = "fd00::1 3389" ] &&
  [ "$(host_port [fd00::1])" = "fd00::1 3389" ] && [ "$(host_port [fd00::1]:3390)" = "fd00::1 3390" ] && [ "$(host_port gw.example.test 443)" = "gw.example.test 443" ] &&
  [ "$(host_port fd00::1 "")" = "fd00::1 " ] && [ "$(krb_host fd00::1)" = fd00::1 ] && [ "$(krb_host [fd00::1]:3390)" = "[fd00::1]:3390" ]'
# /etc/hosts of a container is a bind mount: written in place and put back in place (no sed -i, no mv)
cp /etc/hosts /tmp/hosts.save; printf '192.0.2.77 rdcb1.example.test\n192.0.2.77 rdalias.example.test\n' >> /etc/hosts
ok "krb_host: the server's own name keeps the port, a name it cannot resolve stays as it is" '[ "$(krb_host rdalias.example.test:3390)" = "rdcb1.example.test:3390" ] &&
  [ "$(krb_host rdalias.example.test)" = "rdcb1.example.test" ] && [ "$(krb_host nothing.invalid:3390)" = "nothing.invalid:3390" ]'
cat /tmp/hosts.save > /etc/hosts; rm -f /tmp/hosts.save
# the screen: native or WIDTHxHEIGHT, a scale of 100-200 in steps of 25, anything else auto
ok "screen: native (also nativa, empty), 1920x1080 and \"1920 x 1080\" accepted and normalized, garbage refused" 'printf "DISPLAY_RESOLUTION=Nativa\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_RESOLUTION=native" &&
  printf "DISPLAY_RESOLUTION=1920 x 1080\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_RESOLUTION=1920x1080" && ! check x "DISPLAY_RESOLUTION=big" &&
  ! check x "DISPLAY_RESOLUTION=0x0"'
ok "screen: scale 150 and 150% kept, 300 and garbage become auto" 'printf "DISPLAY_SCALE=150%%\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_SCALE=150" &&
  printf "DISPLAY_SCALE=300\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_SCALE=auto" && printf "DISPLAY_SCALE=x\n" > "$T" &&
  $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_SCALE=auto"'
# the hardware test: a report with its counts, and nothing in it that identifies the device or the network
ST=$($OTR/selftest.sh 2>/dev/null)
ok "selftest.sh: a report with its counts and its sections" 'echo "$ST" | grep -qE "^[0-9]+ OK, [0-9]+ warnings, [0-9]+ problems" && echo "$ST" | grep -q "^### Network" && echo "$ST" | grep -q "^### Remote desktop"'
mkdir -p /tmp/hn-bin; printf '#!/bin/sh\necho otr-secret-name-7\n' > /tmp/hn-bin/hostname; printf '#!/bin/sh\n[ "$1" = -n ] && echo otr-secret-name-7 || exec /usr/bin/uname "$@"\n' > /tmp/hn-bin/uname; chmod +x /tmp/hn-bin/*
ST2=$(HOSTNAME=otr-secret-name-7 PATH=/tmp/hn-bin:$PATH $OTR/selftest.sh 2>/dev/null); rm -rf /tmp/hn-bin
ok "selftest.sh: no IPv4 or MAC address in the report, and never the name of the device (run with a known name; the real one is absent too)" '! echo "$ST" | grep -qE "([0-9]{1,3}\.){3}[0-9]{1,3}|([0-9a-f]{2}:){5}[0-9a-f]{2}" && echo "$ST2" | grep -qE "^[0-9]+ OK, [0-9]+ warnings" &&
  ! echo "$ST2" | grep -qF otr-secret-name-7 && ! echo "$ST" | grep -qF "$(cat /proc/sys/kernel/hostname)"'
ok "selftest.sh: no broker set yet is a warning, not a problem; host_port of nothing is nothing (it gave \" 3389\")" 'echo "$ST" | grep -qF -- "- \`WARN\` **Broker or PC**: not set yet" &&
  ! echo "$ST" | grep -q "FAIL\` \*\*Broker" && [ -z "$(host_port "")" ]'
# the kernel errors listed (a count alone says nothing to fix): different messages once, MAC and IP taken out
mkdir -p /tmp/fakejc && printf '#!/bin/sh\ncase "$*" in *"-p err"*) printf "%%s\n" "e1000e 0000:00:1f.6 eth0: NIC hang, mac 3c:52:82:aa:bb:cc" "e1000e 0000:00:1f.6 eth0: NIC hang, mac 3c:52:82:aa:bb:cc" "nfs: server 10.1.2.3 not responding" ;; esac\n' > /tmp/fakejc/journalctl && chmod +x /tmp/fakejc/journalctl
ST2=$(PATH=/tmp/fakejc:$PATH $OTR/selftest.sh 2>/dev/null)
ok "selftest.sh: the kernel errors listed under their count, each once, MAC and IP addresses taken out" 'echo "$ST2" | grep -qF "**Kernel errors**: 3 since boot" &&
  [ "$(echo "$ST2" | grep -c "NIC hang, mac <mac>")" = 1 ] && echo "$ST2" | grep -qF "nfs: server <ip> not responding" && ! echo "$ST2" | grep -qE "3c:52:82|10\.1\.2\.3"'
rm -rf /tmp/fakejc
ok "hardware report: a problem or missing firmware opens an issue, all well a post in Show and tell of the Discussions" 'grep -qF "grep -qE '"'"'^- \`FAIL\`|^- \`WARN\` \*\*Missing firmware\*\*'"'"' \$f" $KSH &&
  grep -qF "issues/new?labels=hardware-report" $KSH && grep -qF "discussions/new?category=show-and-tell" $KSH'
# updates from the folder need the folder itself: refused without one, with or without an account (the account alone
# does not name a folder), accepted with it
ok "no folder and no account: folder updates refused" '! check x "$(printf "UPDATE_FROM=share\nMGMT_SHARE=")"'
CF=$(. $OTR/lib/secrets.sh; secret_path smb.cred); mkdir -p "$(dirname "$CF")"; printf 'username=svc\npassword=x\n' > "$CF"
ok "no folder, account only in the credentials file: folder updates still refused" '! check x "$(printf "UPDATE_FROM=share\nMGMT_SHARE=")"'
rm -f "$CF"
ok "a folder set: folder updates accepted" 'check x "$(printf "UPDATE_FROM=share\nMGMT_SHARE=//fs.example.test/Devices")"'
ok "RDP_EXTRA with shell characters refused" '! check x "RDP_EXTRA=/foo;reboot"'
# the messages follow the language the device is using
printf 'LANGUAGE=it\n' > /etc/openthinrdp/openthinrdp.conf; printf 'HOSTNAME=12345\n' > "$T"
ok "messages in Italian" '$OTR/save-config.sh "$T" --print 2>&1 | grep -q "Nome macchina non valido"'
: > /etc/openthinrdp/openthinrdp.conf

# --- normalization: the stored form
printf 'USB_MODE=Dischi\nUSB_REDIRECT=1EAF:0009,346d:5678\nNTP=a.example.com;b.example.com\nSECURITY_UPDATES=Yes\nPOWER_ON_DAYS=5,1,3\nSHUTDOWN_SECS=030\n' > "$T"
P=$($OTR/save-config.sh "$T" --print 2>&1)
ok "aliases and separators normalized" 'echo "$P" | grep -qx "USB_MODE=disks" && echo "$P" | grep -qx "USB_REDIRECT=1eaf:0009 346d:5678" && echo "$P" | grep -qx "NTP=a.example.com b.example.com" &&
  echo "$P" | grep -qx "SECURITY_UPDATES=on" && echo "$P" | grep -qx "POWER_ON_DAYS=135" && echo "$P" | grep -qx "SHUTDOWN_SECS=30"'
# time zone: a zone the image has, nothing else; apply.sh sets it (its block run here: apply.sh is a no-op in the tests)
ok "time zone: Europe/Amsterdam and UTC accepted, a made-up zone or a path refused" 'check x "TIMEZONE=Europe/Amsterdam" && check x "TIMEZONE=UTC" && check x "TIMEZONE=" &&
  ! check x "TIMEZONE=Mars/Base" && ! check x "TIMEZONE=../../etc/passwd" && ! check x "TIMEZONE=Europe/../../etc/passwd"'
printf 'TIMEZONE=Europe/Amsterdam\n' > /etc/openthinrdp/openthinrdp.conf; : > $OTR_EVENTS
( set +u; eval "$(sed -n '/^ap_timezone(){/,/^}/p' /src/rootfs/opt/openthinrdp/apply.sh | xne)"; ap_timezone )
ok "time zone: applied to the clock, said once in the events" '[ "$(readlink /etc/localtime)" = /usr/share/zoneinfo/Europe/Amsterdam ] && [ "$(cat /etc/timezone)" = Europe/Amsterdam ] && grep -q "time zone: Europe/Amsterdam" $OTR_EVENTS'
: > /etc/openthinrdp/openthinrdp.conf; : > $OTR_EVENTS
# DNS set by hand: resolv.conf written only when it changes, by one rename (its block run on files of its own here)
RT=/tmp/rt; rm -rf $RT; mkdir -p $RT; echo "nameserver 10.0.0.1" > $RT/resolv.conf; : > $RT/dhcpcd.conf
dnsa(){ printf 'DNS1=%s
' "$1" > /etc/openthinrdp/openthinrdp.conf; ( set +u; DOM=example.test; eval "$(xsed -n '/^ap_dns(){/,/^}/p' /src/rootfs/opt/openthinrdp/apply.sh | sed "s#RC=/etc/resolv.conf#RC=$RT/resolv.conf#; s#/etc/dhcpcd.conf#$RT/dhcpcd.conf#g")"; ap_dns ); stat -c %i $RT/resolv.conf; }
I1=$(dnsa 192.0.2.53); I2=$(dnsa 192.0.2.53); C2=$(cat $RT/resolv.conf); I3=$(dnsa 192.0.2.54)
ok "DNS by hand: resolv.conf with the servers and the domain, rewritten (a new file, renamed) only when it changes, dhcpcd told to leave it" '[ "$C2" = "$(printf "# written by /opt/openthinrdp/apply.sh\nsearch example.test\nnameserver 192.0.2.53")" ] &&
  [ "$I1" = "$I2" ] && [ "$I3" != "$I2" ] && grep -qx "nameserver 192.0.2.54" $RT/resolv.conf && grep -qx "nohook resolv.conf" $RT/dhcpcd.conf &&
  [ "$(ls $RT)" = "$(printf "dhcpcd.conf\nresolv.conf")" ]'
rm -rf $RT; : > /etc/openthinrdp/openthinrdp.conf
# report interval: 2 to 30 minutes, applied as a drop-in of the timer; reports spread at random (a large fleet)
ok "REPORT_INTERVAL: 2 to 30 minutes, 5 when empty" 'check x "REPORT_INTERVAL=10" && check x "REPORT_INTERVAL=" && ! check x "REPORT_INTERVAL=1" && ! check x "REPORT_INTERVAL=31" && ! check x "REPORT_INTERVAL=x"'
printf 'REPORT_INTERVAL=10\n' > /etc/openthinrdp/openthinrdp.conf
( set +u; systemctl(){ :; }; eval "$(sed -n '/^ap_report_interval(){/,/^}/p' /src/rootfs/opt/openthinrdp/apply.sh | xne)"; ap_report_interval )
ok "REPORT_INTERVAL: the timer of the reports every 10 minutes, a minute at random on top" 'grep -qx "OnUnitActiveSec=10min" /etc/systemd/system/openthinrdp-report.timer.d/interval.conf &&
  grep -qx "RandomizedDelaySec=60" /etc/systemd/system/openthinrdp-report.timer && grep -q "REPORT_INTERVAL=\$(cfg_num REPORT_INTERVAL 5)" $OTR/lib/report-status.sh'
: > /etc/openthinrdp/openthinrdp.conf; rm -rf /etc/systemd/system/openthinrdp-report.timer.d
um_of(){ printf 'USB_MODE=%s\n' "$1" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | sed -n 's/^USB_MODE=//p'; }
ok "USB_MODE auto, all and disks kept, anything else is all" '[ "$(um_of Auto)" = auto ] && [ "$(um_of disks)" = disks ] && [ "$(um_of all)" = all ] && [ "$(um_of garbage)" = all ]'

# --- USB devices by their interfaces (lib/usb.sh), on a tree of its own: a stick (08), a card reader with two
# storage interfaces, an instrument with storage and a serial port (08 + 02 0a), a smart card reader with storage
# (0b + 08), a keyboard (03)
UT=$(mktemp -d)
mkd(){ local name=$1 d=$UT/$1 n=0 c; shift; mkdir -p "$d"; echo 1234 > "$d/idVendor"
  for c in "$@"; do mkdir -p "$d/$name:1.$n"; echo "$c" > "$d/$name:1.$n/bInterfaceClass"; n=$((n+1)); done; }
mkd 1-1 08; mkd 1-2 08 08; mkd 1-3 08 02 0a; mkd 1-4 0b 08; mkd 1-5 03
. $OTR/lib/usb.sh
ok "storage only: a stick and a card reader" 'usb_storage_only $UT/1-1 && usb_storage_only $UT/1-2'
ok "not storage only: an instrument with a serial port, a smart card reader, a keyboard" '! usb_storage_only $UT/1-3 && ! usb_storage_only $UT/1-4 && ! usb_storage_only $UT/1-5'
printf 'USB_MODE=auto\n' > /etc/openthinrdp/openthinrdp.conf
ok "auto mounts a stick and the storage of a smart card reader, not an instrument" 'usb_mount_here $UT/1-1 && usb_mount_here $UT/1-4 && ! usb_mount_here $UT/1-3 && ! usb_mount_here ""'
printf 'USB_MODE=disks\n' > /etc/openthinrdp/openthinrdp.conf
ok "disks mounts every storage" 'usb_mount_here $UT/1-3 && usb_mount_here $UT/1-1'
printf 'USB_MODE=all\n' > /etc/openthinrdp/openthinrdp.conf
ok "all mounts nothing" '! usb_mount_here $UT/1-1 && ! usb_mount_here $UT/1-4'
# the disk the system runs from (a Raspberry Pi booting from a USB disk): root and boot partition on 1-6, a stick
# mounted in /media on 1-1, the root of a PC on a SATA disk (no USB device above it)
mkd 1-6 08; echo 0006 > $UT/1-6/idProduct; echo 0001 > $UT/1-1/idProduct
mkdir -p $UT/1-6/1-6:1.0/host0/block/sda/sda1 $UT/1-6/1-6:1.0/host0/block/sda/sda2 $UT/1-1/1-1:1.0/host1/block/sdb/sdb1 $UT/ata/block/sdc/sdc2 $UT/devblock
ln -s $UT/1-6/1-6:1.0/host0/block/sda/sda2 $UT/devblock/8:2; ln -s $UT/1-6/1-6:1.0/host0/block/sda/sda1 $UT/devblock/8:1
ln -s $UT/1-1/1-1:1.0/host1/block/sdb/sdb1 $UT/devblock/8:17; ln -s $UT/ata/block/sdc/sdc2 $UT/devblock/8:34
printf '%s\n' '22 1 8:2 / / rw - ext4 /dev/sda2 rw' '23 22 8:1 / /boot/firmware rw - vfat /dev/sda1 rw' '24 22 0:5 / /proc rw - proc proc rw' \
  '25 22 8:17 / /media/STICK rw - vfat /dev/sdb1 rw' > $UT/mountinfo
ok "the USB disk of the system is found, a stick in /media is not" '[ "$(USB_DEVBLOCK=$UT/devblock USB_MOUNTINFO=$UT/mountinfo usb_system_ids)" = 1234:0006 ]'
printf '%s\n' '22 1 8:34 / / rw - ext4 /dev/sdc2 rw' > $UT/mountinfo
ok "a system on a disk that is not USB: no USB device to keep" '[ -z "$(USB_DEVBLOCK=$UT/devblock USB_MOUNTINFO=$UT/mountinfo usb_system_ids)" ]'
ok "the kiosk never passes the disk of the system, also when listed in USB_REDIRECT" '( kload; CAMID=""; USBFILTER=""; usb_all_ids(){ echo "1234:0006 abcd:0001"; }; usb_system_ids(){ echo 1234:0006;
  }; usb_scard_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=1234:0006\n" > $OTR_CONF; [ "$(usb_opt)" = "/usb:auto,id:abcd:0001" ] )'
ok "USB_LOCAL keeps a device on the thin client, also listed in USB_REDIRECT, and is checked like it" '( kload; CAMID=""; USBFILTER=""; usb_all_ids(){ echo "1234:0006 abcd:0001"; }; usb_system_ids(){ :; }; usb_scard_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=1234:0006 abcd:0001\nUSB_LOCAL=ABCD:0001\n" > $OTR_CONF; [ "$(usb_opt)" = "/usb:auto,id:1234:0006" ] ) &&
  ! check x "USB_LOCAL=12:34" && check x "USB_LOCAL=ABCD:0001,1234:5678"'
# usb_reclaim: a webcam interface without a driver. A regular file stands in for the device node: the ioctl fails
# with ENOTTY, which the log says; a python3 that succeeds gives the one line of a device given back
RC=$(mktemp -d); mkdir -p $RC/1-9/1-9:1.0 $RC/bin; touch $RC/node
echo 3 > $RC/1-9/busnum; echo 7 > $RC/1-9/devnum; echo 1234 > $RC/1-9/idVendor; echo 0abc > $RC/1-9/idProduct; echo Cam > $RC/1-9/product
echo 0e > $RC/1-9/1-9:1.0/bInterfaceClass; echo 00 > $RC/1-9/1-9:1.0/bInterfaceNumber
printf '#!/bin/bash\nexit 0\n' > $RC/bin/python3; chmod +x $RC/bin/python3
ok "usb_reclaim: an interface that cannot be given back is logged with its number and the error; one that can, said once" '( kload; USB_SYS=$RC; usb_node(){ printf -v "$1" %s $RC/node; }; : > $OTR_EVENTS; usb_reclaim $RC/seen1 1; [ "$(wc -l < $OTR_EVENTS)" = 1 ] &&
  grep -q "USB: Cam (1234:0abc) not given back: interface 00: ENOTTY$" $OTR_EVENTS && : > $OTR_EVENTS && PATH=$RC/bin:$PATH usb_reclaim $RC/seen2 1 && [ "$(wc -l < $OTR_EVENTS)" = 1 ] &&
  grep -q "USB: Cam (1234:0abc) given back to the thin client$" $OTR_EVENTS )'
rm -rf $RC
# the smart card readers of the tree given (USB_SYS), never passed whole even when listed; a * in USB_REDIRECT
# is a word, not the names of the files where the kiosk runs
echo 0004 > $UT/1-4/idProduct
# as in /sys/bus/usb/devices, the interfaces (1-4:1.0) sit next to the devices, not only inside them
for i in $UT/*/*:*; do ln -sfn "$i" "$UT/${i##*/}"; done
ok "USB: the smart card readers are the ones of USB_SYS, and never passed whole even when listed" '[ "$(USB_SYS=$UT usb_scard_ids)" = "1234:0004 " ] &&
  ( kload; USB_SYS=$UT; CAMID=""; USBFILTER=""; usb_all_ids(){ :; }; usb_system_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=1234:0004 abcd:0001\n" > $OTR_CONF; [ "$(usb_opt)" = "/usb:auto,id:abcd:0001" ] )'
ok "helpers that write into a variable of the caller: also with the names they use inside (usb_up d, usb_node n, usb_idv v, frdp_key o, rx_bytesv s)" '( kload; echo 3 > $UT/1-4/busnum; echo 7 > $UT/1-4/devnum; d=""; n=""; v=""; o=""; s=""; usb_up d "$UT/1-4/1-4:1.0" &&
  [ "$d" = "$UT/1-4/1-4:1.0/.." ] && usb_node n "$UT/1-4" && [ "$n" = /dev/bus/usb/003/007 ] && usb_idv v "$UT/1-4" && [ "$v" = 1234:0004 ] && frdp_key o /etc/hostname && [ -n "$o" ] && rx_bytesv s &&
  [[ $s =~ ^[0-9]+$ ]] ); r=$?; rm -f $UT/1-4/busnum $UT/1-4/devnum; [ $r = 0 ]'
ok "USB: a * in USB_REDIRECT is not expanded to the files of the folder the kiosk runs in" '( kload; d=$(mktemp -d); cd $d; touch 1234:9999; CAMID=""; USBFILTER=""; usb_all_ids(){ :; };
  usb_system_ids(){ :; }; usb_scard_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=*\n" > $OTR_CONF; o=$(usb_opt); cd /; rm -rf $d; [ "$o" = "/usb:auto" ] )'
# the ids of a /usb option in both forms (the one of USB_MODE=list is read too): the sound card of a device
# passed whole is never the one of the session
ok "USB: the ids of a /usb option, auto and list form" '[ "$(usb_opt_ids "/usb:auto,id:1111:2222#aaaa:0001,filter:03")" = "1111:2222 aaaa:0001" ] &&
  [ "$(usb_opt_ids "/usb:id:aaaa:0001#bbbb:0002")" = "aaaa:0001 bbbb:0002" ] && [ -z "$(usb_opt_ids /usb:auto)" ]'
# the webcams the camera channel gives the session: a video interface held by uvcvideo, once per device; a
# webcam passed whole (its interfaces on usbfs) and a headset are not among them
US=$(mktemp -d); UD=$(mktemp -d); mkdir -p $UD/uvcvideo $UD/usbfs $UD/snd-usb-audio
for d in 1-2:046d:0825 1-3:328f:2015 1-4:0b0e:0422; do mkdir -p $US/${d%%:*}; IFS=: read -r p v i <<< "$d"; echo $v > $US/$p/idVendor; echo $i > $US/$p/idProduct; done
for x in 1-2:1.0:0e:uvcvideo 1-2:1.1:0e:uvcvideo 1-2:1.2:01:snd-usb-audio 1-3:1.0:0e:usbfs 1-4:1.0:01:snd-usb-audio; do IFS=: read -r p f c dr <<< "$x"; mkdir -p $US/$p:$f; echo $c > $US/$p:$f/bInterfaceClass; ln -s $UD/$dr $US/$p:$f/driver; done
ok "USB: the webcams of the session, by port and id, those held by FreeRDP and the headsets left out" '( USB_SYS=$US USB_DRIVERS=$UD usb_cam_sigv a; [ "$a" = "1-2 046d:0825" ] ) && rm -rf $US $UD'
# the corner of the USB devices during a session (kiosk-usb.sh): each device by the name it gives (its id when it
# gives none), the hubs and the interfaces left out; the button only for a stick mounted in /media
US=$(mktemp -d); mkdir -p $US/1-2 $US/1-3 $US/1-4 $US/1-2:1.0 $US/usb1; echo "Jabra SPEAK 510 USB" > $US/1-2/product; echo 00 > $US/1-2/bDeviceClass
echo 09 > $US/1-3/bDeviceClass; echo "USB2.0 Hub" > $US/1-3/product; echo 00 > $US/1-4/bDeviceClass; echo 0b0e > $US/1-4/idVendor; echo 0422 > $US/1-4/idProduct
ok "USB corner: the devices plugged in by name or id, hubs and interfaces left out" '( . $OTR/lib/kiosk-usb.sh; USB_SYS=$US usb_names l; printf -v e "1-2\tJabra SPEAK 510 USB\n1-4\t0b0e:0422\n"; [ "$l" = "$e" ] ) && rm -rf $US'
ok "USB corner: the button only while a stick is mounted here" '( . $OTR/lib/kiosk-usb.sh; m=$(mktemp); printf "/dev/sdb1 /media/DATI vfat rw 0 0\n" > $m; USB_MOUNTS=$m usb_sticks_mounted &&
  printf "/dev/mmcblk0p1 /media/x vfat rw 0 0\n/dev/sda1 / ext4 rw 0 0\n" > $m && ! USB_MOUNTS=$m usb_sticks_mounted; r=$?; rm -f $m; exit $r )'
ok "safe removal: a stick that does not unmount is said in use and never switched off" '( m=$(mktemp); b=$(mktemp -d); mkdir -p $b/sdb/device; : > $b/sdb/device/delete; printf "/dev/sdb1 /media/otr-test-nomount vfat rw 0 0\n/dev/sda1 / ext4 rw 0 0\n" > $m; o=$(USB_MOUNTS=$m USB_SYSBLOCK=$b $OTR/usb-eject.sh); [ "$o" = "BUSY otr-test-nomount" ] &&
  [ ! -s $b/sdb/device/delete ]; r=$?; rm -rf $m $b; exit $r )'
: > /etc/openthinrdp/openthinrdp.conf; rm -rf "$UT"
printf 'NETMODE=Statico\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=192.0.2.1\nDNS1=192.0.2.53\n' > "$T"
ok "static alias normalized" '$OTR/save-config.sh "$T" --print 2>&1 | grep -qx "NETMODE=static"'
printf 'IPADDR=garbage\n' > "$T"
ok "invalid address cleared in DHCP mode" '$OTR/save-config.sh "$T" --print 2>&1 | grep -qx "IPADDR="'
tr_of(){ printf 'TRANSPORT=%s\n' "$1" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | sed -n 's/^TRANSPORT=//p'; }
ok "transport modes kept, anything else is auto" '[ "$(tr_of UDP)" = udp ] && [ "$(tr_of tcp)" = tcp ] && [ "$(tr_of auto)" = auto ] && [ "$(tr_of garbage)" = auto ]'
au_of(){ printf 'RDP_AUTH=%s\n' "$1" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | sed -n 's/^RDP_AUTH=//p'; }
ok "authentication kerberos and ntlm kept, anything else is negotiate" '[ "$(au_of Kerberos)" = kerberos ] && [ "$(au_of ntlm)" = ntlm ] && [ "$(au_of garbage)" = negotiate ]'
mm_of(){ printf 'MULTIMON=%s\n' "$1" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | sed -n 's/^MULTIMON=//p'; }
ok "MULTIMON auto or off" '[ "$(mm_of off)" = off ] && [ "$(mm_of AUTO)" = auto ] && [ "$(mm_of garbage)" = auto ]'
ok "secrets printed only as a hash" 'printf "WIFI=on\nWIFI_SSID=Office\nWIFI_PSK=password123\nMGMT_USER=svc\nMGMT_PASSWORD=Secret|1\n" > "$T"; P=$($OTR/save-config.sh "$T" --print 2>&1); ! echo "$P" | grep -q "Secret|1" &&
  ! echo "$P" | grep -q "$(wpa_passphrase Office password123 | sed -n "s/^[[:space:]]*psk=//p")" && echo "$P" | grep -Eq "^MGMT_PASSWORD=[0-9a-f]{64}$"'
ok "management user without any password refused" '! check x "MGMT_USER=svc"'
ok "management password without user refused" '! check x "MGMT_PASSWORD=x"'

# --- real save: only given keys end in the device file
: > /etc/openthinrdp/openthinrdp.conf
printf 'BROKER=rdbroker.example.com\nDEFAULT_USER=alice\n' > "$T"
ok "save works" '$OTR/save-config.sh "$T" >/dev/null 2>&1'
ok "device file has the given keys" 'grep -qx "BROKER=rdbroker.example.com" $OTR_CONF && grep -qx "DEFAULT_USER=alice" $OTR_CONF'
ok "device file has no other keys" '[ "$(grep -c "^[A-Z]" $OTR_CONF)" = 2 ]'

# The device file holds the choices of this device, not a copy of the site file and the defaults: a key whose value is
# the one they already give is not stored, so a new site.conf (a newer image, the manager) still reaches the device for
# everything it did not change. The settings dialog sends every field back: storing them all would freeze the defaults on
# the first Save and make a wrong value of the site file the device's own.
: > /etc/openthinrdp/openthinrdp.conf
printf 'LANGUAGE=zh\nKEYBOARD=cn\nTIMEZONE=Asia/Shanghai\nTITLE=远程桌面\n' > /etc/openthinrdp/site.conf
: > "$T"; $OTR/save-config.sh "$T" --print > /tmp/all-fields.conf 2>/dev/null
ok "a whole screen sent back unchanged stores nothing (ANON_STATS only: the question of the first start answered)" '$OTR/save-config.sh /tmp/all-fields.conf >/dev/null 2>&1; [ "$(grep "^[A-Z]" $OTR_CONF | grep -vc "^ANON_STATS=")" = 0 ]'
printf 'BROKER=rdbroker.example.com:3390\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "a key that differs from the site file is stored" 'grep -qx "BROKER=rdbroker.example.com:3390" $OTR_CONF && [ "$(grep "^[A-Z]" $OTR_CONF | grep -vc "^ANON_STATS=")" = 1 ]'
printf 'LANGUAGE=zh\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "a value equal to the site file is not stored (and an old copy is dropped)" '! grep -q "^LANGUAGE=" $OTR_CONF && [ "$(cfg LANGUAGE)" = zh ]'
printf 'BROKER=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "clearing a key removes it from the device file" '! grep -q "^BROKER=" $OTR_CONF'
: > /etc/openthinrdp/site.conf

# --- account of the management folder: the password only in smb.cred (600), never in the settings
CRED=/etc/openthinrdp/smb.cred
printf 'MGMT_USER=EXAMPLE\\svc-tc\nMGMT_PASSWORD=p|w=x y\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "smb.cred written with user, domain and password" 'grep -qx "username=svc-tc" $CRED && grep -qx "password=p|w=x y" $CRED && grep -qx "domain=EXAMPLE" $CRED'
ok "smb.cred root only" '[ "$(stat -c %a $CRED)" = 600 ]'
ok "user in the settings, password not" 'grep -qx "MGMT_USER=EXAMPLE\\\\svc-tc" $OTR_CONF && ! grep -q "p|w" $OTR_CONF'
printf 'MGMT_USER=other@corp.example\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "user@domain, an empty password keeps the saved one" 'grep -qx "username=other" $CRED && grep -qx "domain=corp.example" $CRED && grep -qx "password=p|w=x y" $CRED'
sed -i '/^MGMT_USER=/d' $OTR_CONF
# Test of the management folder from the settings (share-test.sh): a stand-in for mount (no CIFS in this container)
# answers as mount.cifs does; what the test reads, the account it takes and the words it says
STB=$(mktemp -d); cat > $STB/mount <<'MNT'
#!/bin/bash
cp "$(sed -n 's/.*credentials=\([^,]*\),.*/\1/p' <<< "$6")" "$(dirname "$0")/cred"; echo "$*" > "$(dirname "$0")/args"
case $(cat "$(dirname "$0")/mode") in
  ok) mkdir -p "$4/config" ;; noconfig) : ;;
  auth) echo "mount error(13): Permission denied" >&2; exit 32 ;;
  path) echo "mount error(2): No such file or directory" >&2; exit 32 ;;
  host) echo "mount error(112): Host is down" >&2; exit 32 ;;
  name) echo "mount error: could not resolve address for nas: Unknown error" >&2; exit 32 ;;
  odd) echo "mount error(95): Operation not supported" >&2; exit 32 ;;
esac
MNT
chmod +x $STB/mount
# a text as share-test.sh says it (the language of the device, as otr_lang reads it)
LT(){ ( otr_lang; k=L_$1; printf '%s' "${!k}" ); }
st(){ echo "$1" > $STB/mode; printf '%s\n' "${@:2}" | PATH=$STB:$PATH $OTR/share-test.sh; }
# the saved folder, which the saved password goes with (and with no other)
cp $OTR_CONF /tmp/st.conf.share; printf '%s\n' 'MGMT_SHARE=\\nas\otr' >> $OTR_CONF
r=$(st ok 'MGMT_SHARE=\\nas\otr' 'MGMT_USER=' 'MGMT_PASSWORD='); rc=$?
ok "share test: OK with the saved account; read-only, mounted in a folder of its own and gone after" '[ $rc = 0 ] && [ "$r" = "$(LT SHARE_TEST_OK)" ] &&
  grep -q "^-t cifs //nas/otr /run/otr-share-test\.[^ ]*/m -o ro,credentials=" $STB/args && grep -qx "username=other" $STB/cred && grep -qx "password=p|w=x y" $STB/cred &&
  grep -qx "domain=corp.example" $STB/cred && [ -z "$(ls -d /run/otr-share-test.* 2>/dev/null)" ] && grep -q "management folder tested from the settings: //nas/otr read" $OTR_EVENTS'
r=$(st ok 'MGMT_SHARE=\\nas\otr' 'MGMT_USER=EXAMPLE\new' 'MGMT_PASSWORD=n3w'); rc=$?
ok "share test: the account typed in the form, before Save" '[ $rc = 0 ] && grep -qx "username=new" $STB/cred && grep -qx "password=n3w" $STB/cred && grep -qx "domain=EXAMPLE" $STB/cred'
ok "share test: a new user without its password is not tried with the saved one" '[ "$(st ok "MGMT_SHARE=\\\\nas\\otr" "MGMT_USER=someone" "MGMT_PASSWORD=")" = "$(LT SHARE_TEST_NOACCOUNT)" ]'
ok "share test: another folder typed without the password is not tried with the saved one, and the mount is not even tried" 'rm -f $STB/cred; [ "$(st ok "MGMT_SHARE=//attacker.example/x" "MGMT_USER=" "MGMT_PASSWORD=")" = "$(LT SHARE_TEST_NOACCOUNT)" ] && [ ! -e $STB/cred ]'
ok "share test: a text with a % in it reaches the screen as it is (otr_fmt, not a printf format)" '[ "$(. $OTR/lib/common.sh; otr_fmt "100% not read: %s" "a%sb")" = "100% not read: a%sb" ]'
ok "share test: no folder typed" '[ "$(st ok "MGMT_SHARE=" "MGMT_USER=" "MGMT_PASSWORD=")" = "$(LT SHARE_TEST_NONE)" ] && [ "$(st ok "MGMT_SHARE=nas" "MGMT_USER=" "MGMT_PASSWORD=")" = "$(LT SHARE_TEST_NONE)" ]'
ok "share test: the reason in words (no config folder, password, folder, name, server, any other)" '[ "$(st noconfig "MGMT_SHARE=//nas/otr")" = "$(LT SHARE_TEST_NOCONFIG)" ] &&
  [ "$(st auth "MGMT_SHARE=//nas/otr")" = "$(LT SHARE_TEST_AUTH)" ] && [ "$(st path "MGMT_SHARE=//nas/otr")" = "$(LT SHARE_TEST_PATH)" ] &&
  [ "$(st name "MGMT_SHARE=//nas/otr")" = "$(LT SHARE_TEST_NAME)" ] && [ "$(st host "MGMT_SHARE=//nas/otr")" = "$(LT SHARE_TEST_HOST)" ] &&
  [ "$(st odd "MGMT_SHARE=//nas/otr")" = "$(printf "$(LT SHARE_TEST_OTHER)" "mount error(95): Operation not supported")" ] && [ -z "$(ls -d /run/otr-share-test.* 2>/dev/null)" ]'
ok "share test: the settings screen has its button, ui.py runs only the actions it knows, sudo lets the kiosk run it without arguments only" 'may $OTR/share-test.sh && ! may $OTR/share-test.sh //x/y &&
  grep -q "^  spec_act share-test \"\$L_TestBtn\" MGMT_SHARE,MGMT_USER,MGMT_PASSWORD,DOMAIN" $OTR/lib/kiosk-settings.sh && grep -q "^ACTIONS = {.share-test.: \[.sudo., .-n., ./opt/openthinrdp/share-test.sh.\]}" $OTR/screens/form.py && grep -q "p\[1\] in ACTIONS" $OTR/screens/form.py'
# (the button and ui.py: its window needs a display)
# the kiosk account (sudo) with a settings PIN: the saved password goes to no server without the PIN typed
cp $OTR_CONF /tmp/st.conf.save; printf 'SETTINGS_PIN_SHA256=%s\n' "$(printf 1234 | sha256sum | cut -c1-64)" >> $OTR_CONF; rm -f $STB/cred
STN=$(SUDO_UID=$(id -u kiosk) st ok "MGMT_SHARE=//elsewhere/x" "MGMT_USER=" "MGMT_PASSWORD="); STNC=$([ -e $STB/cred ] && echo sent || echo none)
STY=$(SUDO_UID=$(id -u kiosk) st ok "MGMT_SHARE=//nas/otr" "MGMT_USER=" "MGMT_PASSWORD=" "SETTINGS_PIN=1234")
cp /tmp/st.conf.save $OTR_CONF; rm -f /tmp/st.conf.save $OTR_LIB/pin-fails $OTR_PIN $OTR_PIN_SITE
# the saved password goes to the saved folder only: the folder named in the form is the kiosk's to choose, with a PIN set (the
# right one typed) or none; a password typed goes where it is typed, the same server with another folder is another folder
stk(){ SUDO_UID=$(id -u kiosk) st "$@"; }
rm -f $STB/cred; SO1=$(st ok "MGMT_SHARE=//elsewhere/x" "MGMT_USER=" "MGMT_PASSWORD="); SC1=$([ -e $STB/cred ] && echo sent || echo none)
SO2=$(stk ok "MGMT_SHARE=//elsewhere/x" "MGMT_USER=other" "MGMT_PASSWORD="); SC2=$([ -e $STB/cred ] && echo sent || echo none)
SO3=$(stk ok "MGMT_SHARE=//nas/otr2" "MGMT_USER=" "MGMT_PASSWORD="); SC3=$([ -e $STB/cred ] && echo sent || echo none)
printf 'SETTINGS_PIN_SHA256=%s\n' "$(printf 1234 | sha256sum | cut -c1-64)" >> $OTR_CONF
SO4=$(stk ok "MGMT_SHARE=//elsewhere/x" "MGMT_USER=" "MGMT_PASSWORD=" "SETTINGS_PIN=1234"); SC4=$([ -e $STB/cred ] && echo sent || echo none)
rm -f $OTR_LIB/pin-fails $OTR_PIN $OTR_PIN_SITE; cp /tmp/st.conf.share $OTR_CONF; printf '%s\n' 'MGMT_SHARE=\\nas\otr' >> $OTR_CONF
ok "share test: another folder than the saved one is not tried with the saved password (the kiosk account, a PIN set or none)" '[ "$SO1" = "$(LT SHARE_TEST_NOACCOUNT)" ] && [ "$SO2" = "$(LT SHARE_TEST_NOACCOUNT)" ] && [ "$SO3" = "$(LT SHARE_TEST_NOACCOUNT)" ] &&
  [ "$SO4" = "$(LT SHARE_TEST_NOACCOUNT)" ] && [ $SC1 = none ] && [ $SC2 = none ] && [ $SC3 = none ] && [ $SC4 = none ]'
SO5=$(stk ok "MGMT_SHARE=//NAS/otr/" "MGMT_USER=" "MGMT_PASSWORD="); SO6=$(stk ok "MGMT_SHARE=//elsewhere/x" "MGMT_USER=" "MGMT_PASSWORD=typed1")
ok "share test: the saved folder written another way (case, slashes) keeps the saved password; a password typed goes where it is typed" '[ "$SO5" = "$(LT SHARE_TEST_OK)" ] && [ "$SO6" = "$(LT SHARE_TEST_OK)" ] && grep -qx password=typed1 $STB/cred'
cp /tmp/st.conf.share $OTR_CONF; rm -f /tmp/st.conf.share
ok "share test: for the kiosk account only with the PIN of the settings, which the settings screen gives its actions" '[ "$STN" = "$(LT BAD_PIN_NEEDED)" ] && [ $STNC = none ] &&
  [ "$STY" = "$(LT SHARE_TEST_OK)" ] && grep -qx "  spec_pin" $OTR/lib/kiosk-settings.sh && grep -qF "if pin[0]: stdin += '"'"'SETTINGS_PIN=%s" $OTR/screens/form.py'
rm -rf $STB

# --- central configuration: a file written on Windows (BOM, CRLF, spaces, case, commas)
printf '\xEF\xBB\xBF; common settings\r\nUSB_MODE = Dischi\r\nUSB_REDIRECT=1EAF:0009, 346D:5678\r\nHOSTNAME=not-allowed-here\r\nNTP=a.example.com,b.example.com\r\n' > $OTR_LIB/central-common.conf
$OTR/central-apply.sh
ok "central applied" 'grep -q "^applied" $OTR_LIB/central-status'
ok "values stored normalized" 'grep -qx "USB_MODE=disks" $OTR_CONF && grep -qx "USB_REDIRECT=1eaf:0009 346d:5678" $OTR_CONF'
ok "HOSTNAME ignored in common.conf" '! grep -q "^HOSTNAME" $OTR_CONF && [ "$(hostname)" != not-allowed-here ]'
printf 'VPN_ADDRESS=10.8.0.99/24\r\n' >> $OTR_LIB/central-common.conf; $OTR/central-apply.sh
ok "VPN_ADDRESS ignored in common.conf (one per device)" '! grep -q "^VPN_ADDRESS" $OTR_CONF'
sed -i '/^VPN_ADDRESS/d' $OTR_LIB/central-common.conf; $OTR/central-apply.sh
# a setting this version does not know yet (written by a newer manager): left out, the rest applied as before
printf 'SOME_FUTURE_SETTING=on\r\n' >> $OTR_LIB/central-common.conf; $OTR/central-apply.sh
ok "a setting unknown to this version (a newer manager) is left out, the central settings still applied" 'grep -qE "^(applied|in line)" $OTR_LIB/central-status && ! grep -q "^SOME_FUTURE_SETTING" $OTR_CONF && grep -qx "USB_MODE=disks" $OTR_CONF'
sed -i '/^SOME_FUTURE_SETTING/d' $OTR_LIB/central-common.conf; $OTR/central-apply.sh
$OTR/central-apply.sh
ok "second run: in line, no loop" 'grep -q "^in line" $OTR_LIB/central-status'
N=$(grep -c "central configuration applied" $OTR_EVENTS)
$OTR/central-apply.sh; $OTR/central-apply.sh
ok "no event on repeated runs" '[ "$(grep -c "central configuration applied" $OTR_EVENTS)" = "$N" ]'
printf 'SHUTDOWN_SECS=99999\r\n' > $OTR_LIB/central-host.conf
$OTR/central-apply.sh; $OTR/central-apply.sh
ok "invalid central refused once" 'grep -q "^REJECTED" $OTR_LIB/central-status && [ "$(grep -c "REJECTED" $OTR_EVENTS)" = 1 ]'
ok "previous configuration kept" 'grep -qx "USB_MODE=disks" $OTR_CONF'
# a refused value that is also a secret never reaches the events or the status (which is copied to the shared folder)
printf 'MGMT_PASSWORD=hunter2zz:bad\r\nBROKER_FALLBACK=hunter2zz:bad\r\n' > $OTR_LIB/central-host.conf
$OTR/central-apply.sh
ok "a refused value that is a secret is hidden in the events and the status" 'grep -q "^REJECTED" $OTR_LIB/central-status && ! grep -q "hunter2zz" $OTR_LIB/central-status $OTR_EVENTS'
printf 'SHUTDOWN_SECS=99999\r\n' > $OTR_LIB/central-host.conf
printf 'HOSTNAME=kiosk-test\r\n' > $OTR_LIB/central-host.conf
$OTR/central-apply.sh
ok "host file may set HOSTNAME" 'grep -q "^applied" $OTR_LIB/central-status'

# --- the group layer: between common.conf and the file of the device; it may not set what identifies a device
printf 'USB_MODE=all\r\nSHUTDOWN_SECS=45\r\nHOSTNAME=from-group\r\nDEVICE_GROUP=other\r\n' > $OTR_LIB/central-group.conf
printf 'HOSTNAME=kiosk-test\r\nSHUTDOWN_SECS=50\r\n' > $OTR_LIB/central-host.conf
$OTR/central-apply.sh
ok "group: its values win over common.conf (all = the default: in effect, not stored in the device file)" '[ "$(cfg USB_MODE)" = all ]'
ok "group: the file of the device wins over the group" 'grep -qx "SHUTDOWN_SECS=50" $OTR_CONF'
ok "group: may not set HOSTNAME or DEVICE_GROUP" '[ "$(hostname)" != from-group ] && ! grep -q "^DEVICE_GROUP=other" $OTR_CONF'
rm -f $OTR_LIB/central-group.conf; printf 'HOSTNAME=kiosk-test\r\n' > $OTR_LIB/central-host.conf; $OTR/central-apply.sh
ok "group: removed, its keys go back to common.conf" 'grep -qx "USB_MODE=disks" $OTR_CONF'
ok "DEVICE_GROUP: a name, nothing else" 'check x "DEVICE_GROUP=shop-1" && ! check x "DEVICE_GROUP=a/b"'
# the file of a group alone (no common.conf, no file of the device): applied as well
mv $OTR_LIB/central-common.conf /tmp/cc.g; rm -f $OTR_LIB/central-host.conf; printf 'SHUTDOWN_SECS=46\r\n' > $OTR_LIB/central-group.conf; $OTR/central-apply.sh
ok "group: the file of a group alone is applied" 'grep -qx "SHUTDOWN_SECS=46" $OTR_CONF && grep -q "^applied" $OTR_LIB/central-status'
rm -f $OTR_LIB/central-group.conf; mv /tmp/cc.g $OTR_LIB/central-common.conf; printf 'HOSTNAME=kiosk-test\r\n' > $OTR_LIB/central-host.conf; $OTR/central-apply.sh

# --- central values win over local changes; keys removed centrally go back to the defaults
: > $OTR_LIB/central-host.conf
printf 'USB_MODE=disks\nNTP=a.example.com\n' > $OTR_LIB/central-common.conf
$OTR/central-apply.sh
sed -i 's/^USB_MODE=.*/USB_MODE=all/' $OTR_CONF            # someone changes it in the settings dialog
$OTR/central-apply.sh
ok "a local change of a central key is overwritten" 'grep -qx "USB_MODE=disks" $OTR_CONF'
printf 'NTP=a.example.com\n' > $OTR_LIB/central-common.conf # USB_MODE removed from common.conf
$OTR/central-apply.sh
ok "a key removed centrally leaves the device settings" '! grep -q "^USB_MODE=" $OTR_CONF && [ "$(cfg USB_MODE)" = all ]'
ok "the release is logged" 'grep -q "back to the defaults: USB_MODE" $OTR_EVENTS'
ok "the other central key stays" 'grep -qx "NTP=a.example.com" $OTR_CONF'
printf 'WEB_BUTTON=app\nWEB_URL=https://intranet.example.com/\n' > $OTR_LIB/central-common.conf
$OTR/central-apply.sh
printf 'WEB_BUTTON=app\n' > $OTR_LIB/central-common.conf   # URL removed, button kept: not valid
$OTR/central-apply.sh
ok "an invalid release is refused and the key kept" 'grep -q "^WEB_URL=https://intranet.example.com/" $OTR_CONF && grep -q "NOT released" $OTR_EVENTS'
ok "the refused key stays managed for the next run" 'grep -qx WEB_URL $OTR_LIB/central-managed'
: > $OTR_LIB/central-common.conf; $OTR/central-apply.sh
ok "everything released when the central files are empty" '! grep -qE "^(WEB_BUTTON|WEB_URL|NTP)=" $OTR_CONF'
# secrets from the central files: compared by hash, applied with their real value (not the hash)
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_PSK=password123\nWIFI_SSID_2=Branch\nWIFI_PSK_2=password456\nMGMT_USER=svc\nMGMT_PASSWORD=Central-Pw\n' > $OTR_LIB/central-common.conf
$OTR/central-apply.sh
PSK1=$(wpa_passphrase Office password123 | sed -n "s/^[[:space:]]*psk=//p"); PSK2=$(wpa_passphrase Branch password456 | sed -n "s/^[[:space:]]*psk=//p")
ok "central Wi-Fi key applied with its real value (the expected hash made first; the second central network too)" '[ "${#PSK1}" = 64 ] && [ "${#PSK2}" = 64 ] && grep -q "psk=$PSK1" /etc/wpa_supplicant/openthinrdp-wifi.conf && grep -q "psk=$PSK2" /etc/wpa_supplicant/openthinrdp-wifi.conf'
ok "central management password applied, hidden in the events (each secret by its own name)" 'grep -qx "password=Central-Pw" /etc/openthinrdp/smb.cred && grep -q "MGMT_PASSWORD(hidden)" $OTR_EVENTS &&
  ! grep -q "Central-Pw" $OTR_EVENTS && grep -q " WIFI_PSK_2(hidden)" $OTR_EVENTS && ! grep -q "(hidden)_2" $OTR_EVENTS'
N=$(grep -c "central configuration applied" $OTR_EVENTS); $OTR/central-apply.sh
ok "secrets in line: no loop" '[ "$(grep -c "central configuration applied" $OTR_EVENTS)" = "$N" ]'
: > $OTR_LIB/central-common.conf; $OTR/central-apply.sh; sed -i '/^WIFI/d; /^MGMT_USER/d' $OTR_CONF

# a folder that moves the device to another one: the new folder need not name itself, the device stays there
printf 'MGMT_SHARE=//fs/new-folder\n' > $OTR_LIB/central-common.conf; $OTR/central-apply.sh
: > $OTR_LIB/central-common.conf; $OTR/central-apply.sh
ok "a management folder set centrally is never released" 'grep -qx "MGMT_SHARE=//fs/new-folder" $OTR_CONF'
sed -i '/^MGMT_SHARE=/d' $OTR_CONF; : > $OTR_LIB/central-managed
# --- status file: no Wi-Fi key, PIN only as (set)
printf 'SETTINGS_PIN_SHA256=%s\n' "$(printf 1234 | sha256sum | cut -c1-64)" >> $OTR_CONF
reportrun
ok "status written (by this run of report.sh, which ended well)" '[ "$REPORT_RC" = 0 ] && [ -s /run/openthinrdp-status.txt ]'
ok "PIN hash not in the status" '! grep -q "$(printf 1234 | sha256sum | cut -c1-64)" /run/openthinrdp-status.txt && grep -qx "CFG_SETTINGS_PIN_SHA256=(set)" /run/openthinrdp-status.txt'
sed -i '/^SETTINGS_PIN_SHA256=/d' $OTR_CONF; rm -f $OTR_PIN $OTR_PIN_SITE
# (the names of the secret keys may appear in the events, "WIFI_PSK(hidden)": never their values)
ok "no Wi-Fi key in the status" '! grep -qE "password123|$(wpa_passphrase Office password123 | sed -n "s/^[[:space:]]*psk=//p")" /run/openthinrdp-status.txt && ! grep -q "^CFG_WIFI_PSK" /run/openthinrdp-status.txt'
ok "no management password in the status" '! grep -qE "Central-Pw|p\|w=x" /run/openthinrdp-status.txt && ! grep -q "^CFG_MGMT_PASSWORD" /run/openthinrdp-status.txt'
ok "selftest.sh: without an address DNS and the broker are not checked (one problem, not three)" 'mkdir -p /tmp/fakeip && printf "#!/bin/sh\nexit 0\n" > /tmp/fakeip/ip && chmod +x /tmp/fakeip/ip &&
  cp $OTR_CONF /tmp/conf.st && printf "BROKER=pc.example.test\n" > $OTR_CONF &&
  S3=$(PATH=/tmp/fakeip:$PATH $OTR/selftest.sh 2>/dev/null); cp /tmp/conf.st $OTR_CONF; rm -rf /tmp/fakeip; echo "$S3" | grep -qF -- "- \`FAIL\` **IP address**: none on the main card" &&
  echo "$S3" | grep -qF -- "- \`WARN\` **DNS**: not checked: no address" && echo "$S3" | grep -qF -- "- \`WARN\` **Broker or PC**: set, not checked: no address" &&
  ! echo "$S3" | grep -qE "FAIL.*\*\*(DNS|Broker)"'
