#!/bin/bash
# OpenThinRDP tests that need no hardware: settings layers, validation, central configuration, status file.
# Runs as root inside a throw-away Debian 13 container (it installs the rootfs into /):
#   docker run --rm -v "$PWD":/src:ro debian:trixie bash /src/tests/run-tests.sh
set -u
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null && apt-get install -y -qq wpasupplicant iproute2 procps systemd python3 gnupg sqv openssl tzdata xauth >/dev/null 2>&1
# software updates are fetched from local files: no test ever talks to GitHub
export OTR_UPDATE_BASE_URL=file:///tmp/otr-release
# and no test sends anonymous counts (report.sh starts stats.sh): to a closed local port
export OTR_STATS_URL=http://127.0.0.1:9/count
cp -a /src/rootfs/. /
OTR=/opt/openthinrdp
# the texts, as the image has them (image/lb/inside.sh)
mkdir -p $OTR/lang; cp /src/translations/*.txt $OTR/lang/
chmod 755 $OTR/*.sh
# the system side is not under test here: apply, browser policy and schedule become no-ops
for s in apply.sh browser-policy.sh schedule.sh; do printf '#!/bin/bash\nexit 0\n' > $OTR/$s; done
mkdir -p /etc/openthinrdp /var/lib/openthinrdp /var/log/openthinrdp; touch /var/log/openthinrdp/events.log
. $OTR/lib/common.sh
# the kiosk account and the directory of the files it writes for root (boot.sh makes it on a device)
id kiosk >/dev/null 2>&1 || useradd -M kiosk; otr_krun
PASS=0; FAIL=0
ok(){ if eval "$2"; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); echo "FAIL: $1"; fi; }
T=$(mktemp)
# kiosk.sh sourced in a subshell: its functions and its state as the kiosk has them, nothing run (main runs only when
# the file itself is run), without set -u as the kiosk runs. The functions a test replaces are defined after it
kload(){ set +u; . $OTR/kiosk.sh; }
# kiosk.sh and its parts (0.4.3: lib/kiosk-*.sh, the code split by what it does) as one text, for the tests that read
# the code: a line looked for is found in whichever part it went to, and counts and ranges stay as in one file
KSH=/tmp/kiosk-all.sh; cat $OTR/kiosk.sh $OTR/lib/kiosk-*.sh > $KSH
ok "kiosk.sh loads its five parts, which nothing else loads; they hold functions only" '[ "$(grep -cE "^\. /opt/openthinrdp/lib/kiosk-(x|rdp|session|settings|update)\.sh$" $OTR/kiosk.sh)" = 5 ] && [ "$(ls $OTR/lib/kiosk-*.sh | wc -l)" = 5 ] && ! grep -rlE "lib/kiosk-[a-z]+\.sh" $OTR --include=*.sh --include=*.py | grep -vx "$OTR/kiosk.sh" | grep -q . && ( for f in $OTR/lib/kiosk-*.sh; do bash -c "before=\$(compgen -v); . \"\$1\"; [ \"\$(compgen -v | grep -vxE \"before|PIPESTATUS\")\" = \"\$(printf \"%s\n\" \"\$before\" | grep -vxE \"before|PIPESTATUS\")\" ]" _ "$f" || exit 1; done )'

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
: > /etc/openthinrdp/openthinrdp.conf

# --- validation (save-config.sh --print changes nothing)
check(){ printf '%s\n' "$2" > "$T"; $OTR/save-config.sh "$T" --print >/dev/null 2>&1; }
ok "empty input is valid with defaults" 'check x ""'
ok "hostname only digits refused" '! check x "HOSTNAME=12345"'
ok "good hostname" 'check x "HOSTNAME=reception-1"'
ok "static without DNS refused" '! check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=192.0.2.1")"'
ok "static gateway in another network refused" '! check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=198.51.100.1\nDNS1=192.0.2.53")"'
ok "good static" 'check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.255.255.0\nGATEWAY=192.0.2.1\nDNS1=192.0.2.53")"'
ok "bad netmask refused" '! check x "$(printf "NETMODE=static\nIPADDR=192.0.2.10\nNETMASK=255.0.255.0\nGATEWAY=192.0.2.1\nDNS1=192.0.2.53")"'
ok "share with one backslash refused" '! check x "MGMT_SHARE=\\fileserver\\thinclients"'
ok "salted PIN hash accepted" 'check x "SETTINGS_PIN_SHA256=pbkdf2-sha256:600000:$(printf %032d 0):$(printf 1234 | sha256sum | cut -c1-64)"'
ok "PIN hash of 0.1.4 still accepted" 'check x "SETTINGS_PIN_SHA256=$(printf 1234 | sha256sum | cut -c1-64)"'
ok "malformed PIN hash refused" '! check x "SETTINGS_PIN_SHA256=pbkdf2-sha256:600000:short:$(printf 1234 | sha256sum | cut -c1-64)"'
ok "good share" 'check x "MGMT_SHARE=\\\\fileserver\\thinclients"'
ok "app button without URL refused" '! check x "WEB_BUTTON=app"'
ok "kiosk without page refused" '! check x "WEB_BUTTON=kiosk"'
ok "URL with a quote refused" '! check x "WEB_URL=https://example.com/a\"b"'
ok "title with markup refused" '! check x "TITLE=<b>x</b>"'
ok "SSID with a quote refused" '! check x "$(printf "WIFI_SSID=a\"b")"'
ok "SSID with a pipe refused" '! check x "$(printf "WIFI_SSID=a|b")"'
ok "Wi-Fi password without SSID refused" '! check x "WIFI_PSK=password123"'
ok "Wi-Fi on with SSID and password accepted (no adapter needed)" 'check x "$(printf "WIFI=on\nWIFI_SSID=Office\nWIFI_PSK=password123")"'
# a network set now without its key could never be joined: refused, the password is asked for. A Wi-Fi that was on and
# whose key is lost later (TPM) is saved with the rest by the settings dialog (--heal): see the tests of 0.3.6 below
ok "Wi-Fi set now without a key: refused" '! check x "$(printf "WIFI=on\nWIFI_SSID=Office")"'
ok "threshold out of range refused" '! check x "SESSION_THRESHOLD=200"'
ok "bad days refused" '! check x "POWER_ON_DAYS=1289"'
ok "bad time refused" '! check x "POWER_ON_TIME=25:00"'
ok "bad USB id refused" '! check x "USB_REDIRECT=1eaf:00x9"'
ok "a language code that is not two letters refused" '! check x "LANGUAGE=x1" && ! check x "LANGUAGE=xyz"'
# a language with no file here (central settings ahead of the language files): English, said in the events (0.4.0)
ok "a language with no file on the device: saved as English, not refused" 'printf "LANGUAGE=xx\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "LANGUAGE=en"'
ok "Dutch accepted" 'check x "LANGUAGE=nl"'
ok "German accepted" 'check x "LANGUAGE=de"'
ok "French accepted" 'check x "LANGUAGE=fr"'
# --- the texts: the one file of each language (translations/<code>.txt, in the image lang/<code>.txt), read as text and
# never run; languages from the management folder (#258)
LK=$(grep -oE '^[A-Za-z][A-Za-z0-9_]* =' $OTR/lang/en.txt | tail -1 | cut -d' ' -f1)
ok "language files: every text of English is L_<key>, a translation over it, English where it has none or an empty one; a text on more lines joined" '( otr_lang_load $OTR/lang/en.txt $OTR/lang/it.txt; k=L_$LK; [ "$L_SIGNIN" = Accedi ] && [ "$L_LANG_NAME" = Italiano ] && [ -n "${!k}" ] ) && ( printf "LANG_NAME = E\nSIGNIN = Sign in\nHELP_X = c\nNEXT = Next\n" > /tmp/otr-e.txt; printf "\xEF\xBB\xBFLANG_NAME = X\r\nSIGNIN =\r\n  HELP_X  =  a\r\n  | b\r\n|c\r\n[devices]\r\n" > /tmp/otr-l.txt; otr_lang_load /tmp/otr-e.txt /tmp/otr-l.txt; [ "$L_SIGNIN" = "Sign in" ] && [ "$L_LANG_NAME" = X ] && [ "$L_HELP_X" = " a$(printf "\nb\nc")" ] && [ "$L_NEXT" = Next ] )'
printf 'LANG_NAME = E\nSIGNIN = a $(touch /tmp/otr-pwn1) `touch /tmp/otr-pwn2` $HOME "q" \\" %%s\nOTR = /tmp\nNOT_A_KEY = x\ntouch /tmp/otr-pwn3\nCONNECT = $(touch /tmp/otr-pwn4)\n' > /tmp/otr-evil.txt
ok "language files: \$(...), backticks and quotes stay text, nothing runs, no other variable is set, keys outside English are ignored" '( b=$(compgen -v | grep -v "^L_" | grep -vxE "BASH_.*|_|b|PIPESTATUS"); otr_lang_load $OTR/lang/en.txt /tmp/otr-evil.txt; [ "$L_SIGNIN" = "Sign in" ] && [ "$L_CONNECT" = "\$(touch /tmp/otr-pwn4)" ] && [ "$OTR" = /opt/openthinrdp ] && [ -z "${L_NOT_A_KEY+x}" ] && [ "$(compgen -v | grep -v "^L_" | grep -vxE "BASH_.*|_|b|PIPESTATUS")" = "$b" ] ) && ! ls /tmp/otr-pwn* >/dev/null 2>&1'
ok "every language of the image names itself (LANG_NAME) and has its days and months on the sign-in screen; the list of the settings comes from the files" '( for f in $OTR/lang/*.txt; do c=$(basename $f .txt); grep -q "^LANG_NAME = ..*$" $f || { echo "no LANG_NAME: $c"; exit 1; }; [ $c = en ] || grep -q "^ *\(DAYS = {\)\?.$c.: (" $OTR/ui.py || { echo "missing in ui.py: $c"; exit 1; }; otr_langs | grep -qx $c || exit 1; done; [ "$(otr_lang_name de)" = Deutsch ] && grep -q "done < <(otr_langs)" $KSH && ! grep -q "local -a LNV=(en " $KSH )'
mkdir -p $OTR_LIB/lang; sed 's/^LANG_NAME = .*/LANG_NAME = Esperanto/; s/^SIGNIN = .*/SIGNIN = Ensaluti/' $OTR/lang/en.txt > $OTR_LIB/lang/eo.txt; cp $OTR/lang/it.txt $OTR_LIB/lang/it.txt
ok "a language of the management folder: in the list as not signed, accepted by LANGUAGE, its texts used; the same bytes as the image's is signed" '[ "$(otr_lang_file eo)" = $OTR_LIB/lang/eo.txt ] && ! otr_lang_signed eo && otr_lang_signed it && otr_lang_signed de && otr_langs | grep -qx eo && [ "$(otr_lang_name eo)" = Esperanto ] && check x "LANGUAGE=eo" && ! check x "LANGUAGE=e1" && ( printf "LANGUAGE=eo\n" > $OTR_CONF; otr_lang; [ "$L_SIGNIN" = Ensaluti ] && [ "$L_CONNECT" = Connect ] )'
printf 'LANGUAGE=xx\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "a language with no file, saved: English, and the events say which one was missing" '[ "$(cfg LANGUAGE)" = en ] && grep -q "settings: language xx has no file on this device (not in the image, not in config.lang of the management folder): English" $OTR_EVENTS'
: > $OTR_CONF; rm -rf $OTR_LIB/lang
# the checks of a language file before it is taken (otr_lang_check): every language of the image passes as it is; a
# file that is not a language file is refused with the reason, the first one found; a text that would print something
# else stays English, as a note
ok "language check: every language of the image passes, with no note" '( for f in $OTR/lang/*.txt; do c=$(basename $f .txt); [ $c = en ] && c=""; o=$(otr_lang_check $f $c) || { echo "$f: $o"; exit 1; }; [ -z "$o" ] || { echo "$f: $o"; exit 1; }; done )'
LC=$(mktemp -d); N='LANG_NAME = Test'
lc(){ printf '%s\n' "$N" "$@" > $LC/xx.txt; otr_lang_check $LC/xx.txt xx; }
lcb(){ local o; o=$(lc "${@:2}") && return 1; [ "$o" = "$1" ] || { echo "got: $o"; return 1; }; }
NOTE="texts kept in English (not the same %s as English, a % that is not %s, %d or %%, or a <...> English does not have)"
ok "language check: a wrong name, or en, refused" '[ "$(otr_lang_check $OTR/lang/it.txt IT)" = "the name must be the two letters of the language, as pt.txt (en is the image'"'"'s)" ] && ! otr_lang_check $OTR/lang/it.txt en >/dev/null && ! otr_lang_check $OTR/lang/it.txt xyz >/dev/null && [ "$(otr_lang_check $LC/none.txt xx)" = "no such file" ]'
ok "language check: larger than 2 MB, not UTF-8, a line too long" '{ echo "$N"; head -c 2100000 /dev/zero | tr "\0" "#"; } > $LC/xx.txt; [ "$(otr_lang_check $LC/xx.txt xx)" = "larger than 2 MB" ] && printf "LANG_NAME = \xff\xfe\n" > $LC/xx.txt && [ "$(otr_lang_check $LC/xx.txt xx)" = "not UTF-8 text" ] && lcb "line 2 is longer than 4096 bytes" "SIGNIN = $(head -c 5000 /dev/zero | tr "\0" a)"'
ok "language check: a line that is not key = text, a | with no text before it, a control character refused; \$( ) and backticks are text, nothing runs" 'lcb "line 2 is not key = text" "touch /tmp/otr-pwnc" && lcb "line 3 goes on a text (|) with no text before it" "" "  | x" && lcb "line 2: a control character" "SIGNIN = a$(printf "\033")[31mb" && [ -z "$(lc "SIGNIN = \$(touch /tmp/otr-pwnc) \`id\` \$HOME \"q\"")" ] && [ ! -e /tmp/otr-pwnc ]'
ok "language check: markup other than <b> <small> <code> stays English (a note); a placeholder <...> as English has it is translated" '[ "$(lc "SIGNIN = <img src=x onerror=y>")" = "$NOTE: SIGNIN" ] && [ "$(lc "SIGNIN = x <a")" = "$NOTE: SIGNIN" ] && [ -z "$(lc "SIGNIN = <b>a</b> <small>b</small> <code>c</code> \"q\" 50%%")" ] && P=$(grep -m1 -oE "^[A-Za-z][A-Za-z0-9_]* = [^<%{]*<[a-z][^>]*>[^<%{]*$" $OTR/lang/en.txt | cut -d" " -f1) && [ -z "$(lc "$P = x <y>")" ] && [ "$(lc "$P = x <y> <z>")" = "$NOTE: $P" ]'
ok "language check: the name of the language missing refused" '( N="# no name"; lcb "the line LANG_NAME = ... with the name of the language is missing" "SIGNIN = x" )'
K=$(grep -m1 -oE '^[A-Z][A-Z0-9_]* = [^%]*%s' $OTR/lang/en.txt | cut -d' ' -f1)
ok "language check: keys this version does not have and texts with other %s are only notes, the file is taken" 'o=$(lc "NOT_A_KEY = x" "$K = no place for the name") && [ "$o" = "$(printf "keys this version does not have, ignored: NOT_A_KEY\n%s: %s" "$NOTE" "$K")" ]'
ok "language files: a text with other %s than English is not read, the English one stays (no printf of a wrong text)" '( k=L_$K; otr_lang_load $OTR/lang/en.txt; e=${!k}; printf "%s\n" "$K = no place for the name" > $LC/xx.txt; otr_lang_load $OTR/lang/en.txt $LC/xx.txt; [ "${!k}" = "$e" ] )'
# 0.4.3: the texts with a %s are formats of printf: any other % in them (50% off, %x) printed garbage or ate the value
ok "language files: a format with a % that is not %s, %d or %% is kept in English, as a note; 50%% stays a text" '( k=L_$K; otr_lang_load $OTR/lang/en.txt; e=${!k}; printf "%s\n" "$K = %s at 50% off" > $LC/xx.txt; otr_lang_load $OTR/lang/en.txt $LC/xx.txt; [ "${!k}" = "$e" ] && printf "%s\n" "$K = %s at 50%% off" > $LC/xx.txt && otr_lang_load $OTR/lang/en.txt $LC/xx.txt && [ "${!k}" = "%s at 50%% off" ] ) && [ "$(lc "$K = %x %s")" = "$NOTE: $K" ]'
# every text the kiosk gives printf as its format has a %s or %d in English (else a translation is not checked as one)
ok "kiosk: every text used as a printf format has a %s or %d in English" '( otr_lang_load $OTR/lang/en.txt; for k in $(grep -oE "printf (-v [a-zA-Z_]+ )?\"\\\$L_[A-Za-z0-9_]+\"" $KSH | grep -oE "L_[A-Za-z0-9_]+" | sort -u); do [[ ${!k} == *%[sd]* ]] || { echo "$k"; exit 1; }; done )'
rm -rf $LC; unset -f lc lcb
# report.sh: the copy from the folder, with its own checks and signature, and the removal of a file gone. The helpers of
# report.sh as they are (take, once, signed_ok); only the signature itself stands in (a .sig next to the file)
HS=$(sed -n '/^    sig_ok(){ \[ -s/,/^      cp "\$MNT\/\$1" "\$d"/p' $OTR/report.sh)
LS=$(sed -n '/# Languages of the management folder (config.lang.xx.txt, #258/,/language \$c removed from the management folder/p' $OTR/report.sh; echo "    done")
ok "report.sh: every file of the folder is copied first into a directory of root and used there; a file that cannot be copied gives nothing" '( MNT=$(mktemp -d); mkdir -p $MNT/config; echo a > $MNT/config/x.conf; echo s > $MNT/config/x.conf.sig; SIGNED=0; SK=/nonexistent; eval "$HS"; f=$(take config/x.conf) && [ "${f%/*}" = "$PRIV" ] && [ "$(stat -c %u:%a $PRIV)" = 0:700 ] && [ "$(cat $f)" = a ] && [ "$(cat $f.sig)" = s ] && echo b > $MNT/config/x.conf && [ "$(cat $f)" = a ] && ! take config/none.conf >/dev/null; r=$?; rm -rf $MNT; exit $r )'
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
# the remote computer or broker: name:port too, the fallbacks and the other computers the same way (#182)
ok "computer or broker: name:port and address:port accepted, also among the fallbacks" 'check x "BROKER=pc.example.test:3390" && check x "BROKER=192.0.2.10:3390" && check x "BROKER_FALLBACK=rdcb2.example.test:3391 192.0.2.11" && check x "$(printf "SETUP=workgroup\nBROKER=192.0.2.10:3390")"'
ok "computer or broker: port 0, a port above 65535, an empty port and two colons refused" '! check x "BROKER=pc.example.test:0" && ! check x "BROKER=pc.example.test:65536" && ! check x "BROKER=pc.example.test:" && ! check x "BROKER=a:b:3390" && ! check x "BROKER_FALLBACK=rdcb2.example.test:x" && ! check x "CONNECTIONS=pc2:99999"'
ok "without a domain the message names the remote computer, with a domain the broker" 'printf "SETUP=workgroup\nBROKER=bad_name\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -q "Remote computer not valid" && printf "SETUP=domain\nBROKER=bad_name\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -q "^- Broker not valid"'
ok "host_port: the port of name:port, 3389 without one" '[ "$(host_port pc.example.test:3390)" = "pc.example.test 3390" ] && [ "$(host_port 192.0.2.10)" = "192.0.2.10 3389" ]'
# /etc/hosts of a container is a bind mount: written in place and put back in place (no sed -i, no mv)
cp /etc/hosts /tmp/hosts.save; printf '192.0.2.77 rdcb1.example.test\n192.0.2.77 rdalias.example.test\n' >> /etc/hosts
ok "krb_host: the server's own name keeps the port, a name it cannot resolve stays as it is" '[ "$(krb_host rdalias.example.test:3390)" = "rdcb1.example.test:3390" ] && [ "$(krb_host rdalias.example.test)" = "rdcb1.example.test" ] && [ "$(krb_host nothing.invalid:3390)" = "nothing.invalid:3390" ]'
cat /tmp/hosts.save > /etc/hosts; rm -f /tmp/hosts.save
# the screen (#183): native or WIDTHxHEIGHT, a scale of 100-200 in steps of 25, anything else auto
ok "screen: native (also nativa, empty), 1920x1080 and \"1920 x 1080\" accepted and normalized, garbage refused" 'printf "DISPLAY_RESOLUTION=Nativa\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_RESOLUTION=native" && printf "DISPLAY_RESOLUTION=1920 x 1080\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_RESOLUTION=1920x1080" && ! check x "DISPLAY_RESOLUTION=big" && ! check x "DISPLAY_RESOLUTION=0x0"'
ok "screen: scale 150 and 150% kept, 300 and garbage become auto" 'printf "DISPLAY_SCALE=150%%\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_SCALE=150" && printf "DISPLAY_SCALE=300\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_SCALE=auto" && printf "DISPLAY_SCALE=x\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "DISPLAY_SCALE=auto"'
# the hardware test: a report with its counts, and nothing in it that identifies the device or the network
ST=$($OTR/selftest.sh 2>/dev/null)
ok "selftest.sh: a report with its counts and its sections" 'echo "$ST" | grep -qE "^[0-9]+ OK, [0-9]+ warnings, [0-9]+ problems" && echo "$ST" | grep -q "^### Network" && echo "$ST" | grep -q "^### Remote desktop"'
ok "selftest.sh: no IPv4 or MAC address in the report (and it never prints the host name)" '! echo "$ST" | grep -qE "([0-9]{1,3}\.){3}[0-9]{1,3}|([0-9a-f]{2}:){5}[0-9a-f]{2}" && ! grep -q hostname /src/rootfs/opt/openthinrdp/selftest.sh'
ok "selftest.sh: no broker set yet is a warning, not a problem; host_port of nothing is nothing (it gave \" 3389\")" 'echo "$ST" | grep -qF -- "- \`WARN\` **Broker or PC**: not set yet" && ! echo "$ST" | grep -q "FAIL\` \*\*Broker" && [ -z "$(host_port "")" ]'
# the kernel errors listed (a count alone says nothing to fix): different messages once, MAC and IP taken out
mkdir -p /tmp/fakejc && printf '#!/bin/sh\ncase "$*" in *"-p err"*) printf "%%s\n" "e1000e 0000:00:1f.6 eth0: NIC hang, mac 3c:52:82:aa:bb:cc" "e1000e 0000:00:1f.6 eth0: NIC hang, mac 3c:52:82:aa:bb:cc" "nfs: server 10.1.2.3 not responding" ;; esac\n' > /tmp/fakejc/journalctl && chmod +x /tmp/fakejc/journalctl
ST2=$(PATH=/tmp/fakejc:$PATH $OTR/selftest.sh 2>/dev/null)
ok "selftest.sh: the kernel errors listed under their count, each once, MAC and IP addresses taken out" 'echo "$ST2" | grep -qF "**Kernel errors**: 3 since boot" && [ "$(echo "$ST2" | grep -c "NIC hang, mac <mac>")" = 1 ] && echo "$ST2" | grep -qF "nfs: server <ip> not responding" && ! echo "$ST2" | grep -qE "3c:52:82|10\.1\.2\.3"'
rm -rf /tmp/fakejc
ok "hardware report: a problem or missing firmware opens an issue, all well a post in Show and tell of the Discussions" 'grep -qF "grep -qE '"'"'^- \`FAIL\`|^- \`WARN\` \*\*Missing firmware\*\*'"'"' \$f" $KSH && grep -qF "issues/new?labels=hardware-report" $KSH && grep -qF "discussions/new?category=show-and-tell" $KSH'
# no folder, updates from the folder: refused without an account, accepted with the account only in the credentials
# file (devices converted from another system have no MGMT_USER), as found on a production device (#97)
ok "no folder and no account: folder updates refused" '! check x "$(printf "UPDATE_FROM=share\nMGMT_SHARE=")"'
CF=$(. $OTR/lib/secrets.sh; secret_path smb.cred); mkdir -p "$(dirname "$CF")"; printf 'username=svc\npassword=x\n' > "$CF"
ok "no folder, account only in the credentials file: folder updates accepted (folder from the domain)" 'check x "$(printf "UPDATE_FROM=share\nMGMT_SHARE=")"'
rm -f "$CF"
ok "RDP_EXTRA with shell characters refused" '! check x "RDP_EXTRA=/foo;reboot"'
# the messages follow the language the device is using now
printf 'LANGUAGE=it\n' > /etc/openthinrdp/openthinrdp.conf; printf 'HOSTNAME=12345\n' > "$T"
ok "messages in Italian" '$OTR/save-config.sh "$T" --print 2>&1 | grep -q "Nome macchina non valido"'
: > /etc/openthinrdp/openthinrdp.conf

# --- normalization: the stored form
printf 'USB_MODE=Dischi\nUSB_REDIRECT=1EAF:0009,346d:5678\nNTP=a.example.com;b.example.com\nSECURITY_UPDATES=Yes\nPOWER_ON_DAYS=5,1,3\nSHUTDOWN_SECS=030\n' > "$T"
P=$($OTR/save-config.sh "$T" --print 2>&1)
ok "aliases and separators normalized" 'echo "$P" | grep -qx "USB_MODE=disks" && echo "$P" | grep -qx "USB_REDIRECT=1eaf:0009 346d:5678" && echo "$P" | grep -qx "NTP=a.example.com b.example.com" && echo "$P" | grep -qx "SECURITY_UPDATES=on" && echo "$P" | grep -qx "POWER_ON_DAYS=135" && echo "$P" | grep -qx "SHUTDOWN_SECS=30"'
# time zone: a zone the image has, nothing else; apply.sh sets it (its block run here: apply.sh is a no-op in the tests)
ok "time zone: Europe/Amsterdam and UTC accepted, a made-up zone or a path refused" 'check x "TIMEZONE=Europe/Amsterdam" && check x "TIMEZONE=UTC" && check x "TIMEZONE=" && ! check x "TIMEZONE=Mars/Base" && ! check x "TIMEZONE=../../etc/passwd" && ! check x "TIMEZONE=Europe/../../etc/passwd"'
printf 'TIMEZONE=Europe/Amsterdam\n' > /etc/openthinrdp/openthinrdp.conf; : > $OTR_EVENTS
( set +u; eval "$(sed -n '/^# --- time zone/,/^fi$/p' /src/rootfs/opt/openthinrdp/apply.sh)" )
ok "time zone: applied to the clock, said once in the events" '[ "$(readlink /etc/localtime)" = /usr/share/zoneinfo/Europe/Amsterdam ] && [ "$(cat /etc/timezone)" = Europe/Amsterdam ] && grep -q "time zone: Europe/Amsterdam" $OTR_EVENTS'
: > /etc/openthinrdp/openthinrdp.conf; : > $OTR_EVENTS
# report interval: 2 to 30 minutes, applied as a drop-in of the timer; reports spread at random (a large fleet)
ok "REPORT_INTERVAL: 2 to 30 minutes, 5 when empty" 'check x "REPORT_INTERVAL=10" && check x "REPORT_INTERVAL=" && ! check x "REPORT_INTERVAL=1" && ! check x "REPORT_INTERVAL=31" && ! check x "REPORT_INTERVAL=x"'
printf 'REPORT_INTERVAL=10\n' > /etc/openthinrdp/openthinrdp.conf
( set +u; systemctl(){ :; }; eval "$(sed -n '/^# --- how often the status is sent/,/^else rm -f \$DI\/interval.conf.new; fi$/p' /src/rootfs/opt/openthinrdp/apply.sh)" )
ok "REPORT_INTERVAL: the timer of the reports every 10 minutes, a minute at random on top" 'grep -qx "OnUnitActiveSec=10min" /etc/systemd/system/openthinrdp-report.timer.d/interval.conf && grep -qx "RandomizedDelaySec=60" /etc/systemd/system/openthinrdp-report.timer && grep -q "REPORT_INTERVAL=\$(cfg_num REPORT_INTERVAL 5)" $OTR/report.sh'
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
ok "the kiosk never passes the disk of the system, also when listed in USB_REDIRECT" '( kload; CAMID=""; USBFILTER=""; usb_all_ids(){ echo "1234:0006 abcd:0001"; }; usb_system_ids(){ echo 1234:0006; }; usb_scard_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=1234:0006\n" > $OTR_CONF; [ "$(usb_opt)" = "/usb:auto,id:abcd:0001" ] )'
ok "USB_LOCAL keeps a device on the thin client, also listed in USB_REDIRECT, and is checked like it" '( kload; CAMID=""; USBFILTER=""; usb_all_ids(){ echo "1234:0006 abcd:0001"; }; usb_system_ids(){ :; }; usb_scard_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=1234:0006 abcd:0001\nUSB_LOCAL=ABCD:0001\n" > $OTR_CONF; [ "$(usb_opt)" = "/usb:auto,id:1234:0006" ] ) && ! check x "USB_LOCAL=12:34" && check x "USB_LOCAL=ABCD:0001,1234:5678"'
# 0.4.3: the smart card readers of the tree given (USB_SYS), never passed whole even when listed; a * in USB_REDIRECT
# is a word, not the names of the files where the kiosk runs
echo 0004 > $UT/1-4/idProduct
# as in /sys/bus/usb/devices, the interfaces (1-4:1.0) sit next to the devices, not only inside them
for i in $UT/*/*:*; do ln -sfn "$i" "$UT/${i##*/}"; done
ok "USB: the smart card readers are the ones of USB_SYS, and never passed whole even when listed" '[ "$(USB_SYS=$UT usb_scard_ids)" = "1234:0004 " ] && ( kload; USB_SYS=$UT; CAMID=""; USBFILTER=""; usb_all_ids(){ :; }; usb_system_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=1234:0004 abcd:0001\n" > $OTR_CONF; [ "$(usb_opt)" = "/usb:auto,id:abcd:0001" ] )'
ok "helpers that write into a variable of the caller: also with the names they use inside (usb_up d, usb_node n, usb_idv v, frdp_key o, rx_bytesv s)" '( kload; echo 3 > $UT/1-4/busnum; echo 7 > $UT/1-4/devnum; d=""; n=""; v=""; o=""; s=""; usb_up d "$UT/1-4/1-4:1.0" && [ "$d" = "$UT/1-4/1-4:1.0/.." ] && usb_node n "$UT/1-4" && [ "$n" = /dev/bus/usb/003/007 ] && usb_idv v "$UT/1-4" && [ "$v" = 1234:0004 ] && frdp_key o /etc/hostname && [ -n "$o" ] && rx_bytesv s && [[ $s =~ ^[0-9]+$ ]] ); r=$?; rm -f $UT/1-4/busnum $UT/1-4/devnum; [ $r = 0 ]'
ok "USB: a * in USB_REDIRECT is not expanded to the files of the folder the kiosk runs in" '( kload; d=$(mktemp -d); cd $d; touch 1234:9999; CAMID=""; USBFILTER=""; usb_all_ids(){ :; }; usb_system_ids(){ :; }; usb_scard_ids(){ :; }; printf "USB_MODE=all\nUSB_REDIRECT=*\n" > $OTR_CONF; o=$(usb_opt); cd /; rm -rf $d; [ "$o" = "/usb:auto" ] )'
# the ids of a /usb option in both forms (0.4.3: the one of USB_MODE=list was not read): the sound card of a device
# passed whole is never the one of the session
ok "USB: the ids of a /usb option, auto and list form, and the sound card of a device passed whole is not used" '[ "$(usb_opt_ids "/usb:auto,id:1111:2222#aaaa:0001,filter:03")" = "1111:2222 aaaa:0001" ] && [ "$(usb_opt_ids "/usb:id:aaaa:0001#bbbb:0002")" = "aaaa:0001 bbbb:0002" ] && [ -z "$(usb_opt_ids /usb:auto)" ] && AS=$(mktemp -d) && mkdir -p $AS/card0 $AS/card1 && echo aaaa:0001 > $AS/card0/usbid && echo HEADSET > $AS/card0/id && touch $AS/card0/pcm0c $AS/card0/pcm0p && echo cccc:0003 > $AS/card1/usbid && echo CAM > $AS/card1/id && touch $AS/card1/pcm0c && [ "$(USB_ASOUND=$AS usb_sound_card c "/usb:id:aaaa:0001")" = CAM ] && [ "$(USB_ASOUND=$AS usb_sound_card c /usb:auto)" = HEADSET ] && ! USB_ASOUND=$AS usb_sound_card p "/usb:id:aaaa:0001" && rm -rf $AS'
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
ok "secrets printed only as a hash" 'printf "WIFI=on\nWIFI_SSID=Office\nWIFI_PSK=password123\nMGMT_USER=svc\nMGMT_PASSWORD=Secret|1\n" > "$T"; P=$($OTR/save-config.sh "$T" --print 2>&1); ! echo "$P" | grep -q "Secret|1" && ! echo "$P" | grep -q "$(wpa_passphrase Office password123 | sed -n "s/^[[:space:]]*psk=//p")" && echo "$P" | grep -Eq "^MGMT_PASSWORD=[0-9a-f]{64}$"'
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
# everything it did not change. The settings dialog sends every field back, which used to freeze all the defaults on the
# first Save and made a wrong value of the site file the device's own.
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
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_PSK=password123\nMGMT_USER=svc\nMGMT_PASSWORD=Central-Pw\n' > $OTR_LIB/central-common.conf
$OTR/central-apply.sh
ok "central Wi-Fi key applied with its real value" 'grep -q "psk=$(wpa_passphrase Office password123 | sed -n "s/^[[:space:]]*psk=//p")" /etc/wpa_supplicant/openthinrdp-wifi.conf'
ok "central management password applied, hidden in the events" 'grep -qx "password=Central-Pw" /etc/openthinrdp/smb.cred && grep -q "MGMT_PASSWORD(hidden)" $OTR_EVENTS && ! grep -q "Central-Pw" $OTR_EVENTS'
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
$OTR/report.sh >/dev/null 2>&1
ok "status written" '[ -s /run/openthinrdp-status.txt ]'
ok "PIN hash not in the status" '! grep -q "$(printf 1234 | sha256sum | cut -c1-64)" /run/openthinrdp-status.txt && grep -qx "CFG_SETTINGS_PIN_SHA256=(set)" /run/openthinrdp-status.txt'
# (the names of the secret keys may appear in the events, "WIFI_PSK(hidden)": never their values)
ok "no Wi-Fi key in the status" '! grep -qE "password123|$(wpa_passphrase Office password123 | sed -n "s/^[[:space:]]*psk=//p")" /run/openthinrdp-status.txt && ! grep -q "^CFG_WIFI_PSK" /run/openthinrdp-status.txt'
ok "no management password in the status" '! grep -qE "Central-Pw|p\|w=x" /run/openthinrdp-status.txt && ! grep -q "^CFG_MGMT_PASSWORD" /run/openthinrdp-status.txt'

# --- logo and boot image of the management folder (branding.sh), and the boot splash that follows
# png FILE WIDTH HEIGHT: a valid RGBA PNG of that size
png(){ python3 -c 'import sys,zlib,struct
w,h=int(sys.argv[2]),int(sys.argv[3])
def c(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xffffffff)
raw=b"".join(b"\0"+b"\0\0\x80\xff"*w for _ in range(h))
open(sys.argv[1],"wb").write(b"\x89PNG\r\n\x1a\n"+c(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+c(b"IDAT",zlib.compress(raw))+c(b"IEND",b""))' "$@"; }
M=/tmp/mgmt; H=$(hostname); B=$OTR_LIB/branding; mkdir -p $M/config/branding/$H $OTR/branding
cp /src/image/branding/logo.png /src/image/branding/splash.png $OTR/branding/
png $M/config/branding/logo.png 200 80; $OTR/branding.sh sync $M
ok "common logo copied" 'cmp -s $M/config/branding/logo.png $B/logo.png && grep -qx logo=common $B/source'
ok "the kiosk uses it" '[ "$(otr_logo)" = $B/logo.png ]'
ok "no boot image in the folder: the image's own" '[ "$(otr_splash)" = $OTR/branding/splash.png ] && grep -qx splash=image $B/source'
png $M/config/branding/$H/logo.png 100 40; $OTR/branding.sh sync $M
ok "the logo of the device wins" 'cmp -s $M/config/branding/$H/logo.png $B/logo.png && grep -qx logo=device $B/source'
cp $B/logo.png /tmp/prev-logo.png
png $M/config/branding/splash.png 2000 300; $OTR/branding.sh sync $M; $OTR/branding.sh sync $M
ok "a background picture over the size limit is refused, reported once" '[ ! -f $B/splash.png ] && [ "$(grep -c "background picture of the management folder REJECTED" $OTR_EVENTS)" = 1 ]'
echo "not a picture" > $M/config/branding/$H/logo.png; $OTR/branding.sh sync $M
ok "a broken logo keeps the previous one" 'cmp -s /tmp/prev-logo.png $B/logo.png && grep -qx logo=device $B/source && grep -q "logo of the management folder REJECTED (device)" $OTR_EVENTS'
# boot splash: an installed system (grub, theme), update-initramfs and systemd-run as stand-ins
TH=/usr/share/plymouth/themes/openthinrdp; mkdir -p /boot/grub $TH; touch /etc/default/grub
cp $OTR/branding/splash.png $TH/logo.png
sed -e 's/@TOP@/0.106, 0.153, 0.200/' -e 's/@BOTTOM@/0.000, 0.000, 0.000/' /src/image/lb/plymouth/openthinrdp.script > $TH/openthinrdp.script
printf '#!/bin/bash\necho "$@" > /tmp/systemd-run.args\n' > /usr/local/bin/systemd-run
printf '#!/bin/bash\necho run >> /tmp/initramfs.runs\n' > /usr/local/bin/update-initramfs; chmod 755 /usr/local/bin/systemd-run /usr/local/bin/update-initramfs
printf 'BG_TOP=#1b2733\nBG_BOTTOM=#000000\n' >> $OTR_CONF
$OTR/branding.sh splash
ok "first run: what the theme shows counts as applied, nothing rebuilt" '[ -s $B/splash-applied ] && [ ! -f /tmp/systemd-run.args ]'
png $M/config/branding/splash.png 640 360; $OTR/branding.sh sync $M
sed -i 's/^BG_TOP=.*/BG_TOP=#336699/' $OTR_CONF; $OTR/branding.sh splash
ok "background picture and colors of the site never touch the boot splash" '[ "$(otr_splash)" = $B/splash.png ] && [ ! -f /tmp/systemd-run.args ] && cmp -s $OTR/branding/splash.png $TH/logo.png'
# a device that put the folder's picture on the boot splash with 0.1.1
cp $M/config/branding/splash.png $TH/logo.png; rm -f $B/splash-applied; $OTR/branding.sh splash
ok "a boot splash changed by 0.1.1 is rebuilt in the background" 'grep -q "branding.sh splash-now" /tmp/systemd-run.args'
$OTR/branding.sh splash-now; rm -f /tmp/systemd-run.args; $OTR/branding.sh splash
ok "the image's own picture and colors again, initramfs rebuilt once, then in line" 'cmp -s $OTR/branding/splash.png $TH/logo.png && grep -q "^Window.SetBackgroundTopColor(0.106, 0.153, 0.200);" $TH/openthinrdp.script && [ "$(wc -l < /tmp/initramfs.runs)" = 1 ] && grep -q "boot splash: the image.s own again" $OTR_EVENTS && [ ! -f /tmp/systemd-run.args ]'
sed -i '/^BG_/d' $OTR_CONF; rm -rf /boot/grub /etc/default/grub /usr/local/bin/systemd-run /usr/local/bin/update-initramfs
rm -rf $M/config/branding/$H $M/config/branding/*.png; $OTR/branding.sh sync $M
ok "removed from the folder: back to the image's own" '[ ! -f $B/logo.png ] && [ ! -f $B/splash.png ] && [ "$(otr_logo)" = "$(cfg LOGO)" ] && grep -q "logo removed from the management folder" $OTR_EVENTS'
$OTR/report.sh >/dev/null 2>&1
ok "the status says where they come from" 'grep -qx "BRANDING=logo=image splash=image" /run/openthinrdp-status.txt'

# --- signed software updates: throw-away keys, a "release" in local files
export GNUPGHOME=$(mktemp -d)
gpg -q --batch --passphrase '' --quick-gen-key "project <p@example.invalid>" ed25519 sign never 2>/dev/null
gpg -q --batch --passphrase '' --quick-gen-key "site <s@example.invalid>" ed25519 sign never 2>/dev/null
gpg -q --batch --passphrase '' --quick-gen-key "stranger <x@example.invalid>" ed25519 sign never 2>/dev/null
mkdir -p $OTR/keys; gpg -q --armor --export p@example.invalid > $OTR/keys/openthinrdp-release.asc
# the post-quantum key of the project in the image is not one of these: away, the tests put their own when they need it
rm -f $OTR/keys/openthinrdp-release-mldsa.pem
gpg -q --armor --export s@example.invalid > /etc/openthinrdp/update-key.asc
echo 0.1.0 > $OTR/VERSION
# release VERSION signed by KEY into DIR [MAJOR: the newest major update, major= of LATEST.txt]
release(){ local v=$1 k=$2 d=$3 s; s=$(mktemp -d); rm -rf "$d"; mkdir -p "$d"
  printf '#!/bin/bash\nexit 0\n' > $s/install.sh
  printf '# Changelog\n\n## %s (2026-01-01)\n\n- **New** in %s\n\n## 0.1.5 (2025-12-01)\n\n- between\n\n## 0.1.0 (2025-11-01)\n\n- the image\n' "$v" "$v" > $s/CHANGELOG.md
  tar -czf "$d/openthinrdp-update-$v.tar.gz" -C $s .
  printf 'version=%s\nfile=openthinrdp-update-%s.tar.gz\nsha256=%s\n' "$v" "$v" "$(sha256sum < "$d/openthinrdp-update-$v.tar.gz" | cut -c1-64)" > "$d/LATEST.txt"
  [ -n "${4:-}" ] && echo "major=$4" >> "$d/LATEST.txt"
  gpg -q --batch --yes --local-user "$k" --armor --detach-sign -o "$d/LATEST.txt.sig" "$d/LATEST.txt"; }
U=$OTR_LIB/update; gh(){ rm -f $U/github-checked; $OTR/auto-update.sh check-github; }
release 0.2.0 x@example.invalid /tmp/otr-release; gh
ok "github: a release signed by another key is ignored" 'grep -q "^IGNORED: invalid signature" $U/status && [ ! -d $U/pkg-0.2.0 ]'
release 0.2.0 s@example.invalid /tmp/otr-release; gh
ok "github: the site key is not enough" 'grep -q "^IGNORED: invalid signature" $U/status'
release 0.0.9 p@example.invalid /tmp/otr-release; gh
ok "github: older than the image (no update installed yet) is ignored" 'grep -q "older: ignored" $U/status'
# no management folder (no central settings): every new version is asked on the device, with its changes
[ -f $OTR_LIB/central-common.conf ] && mv $OTR_LIB/central-common.conf /tmp/cc.keep
release 0.2.0 p@example.invalid /tmp/otr-release; gh
ok "no management folder: a newer release is offered on the device, not installed" 'grep -q "^found 0.2.0 (github): asked on the device at the sign-in$" $U/status && [ "$(cat /run/openthinrdp-update-offer)" = "0.2.0 0.1.0 " ] && [ -f $U/pkg-0.2.0/install.sh ] && [ ! -f $U/attempts-0.2.0 ] && [ -f /run/openthinrdp-update-checked ]'
ok "no management folder: the changes since the installed version, as plain text" 'grep -qx -- "- New in 0.2.0" /run/openthinrdp-update-notes && grep -q between /run/openthinrdp-update-notes && ! grep -q "the image" /run/openthinrdp-update-notes && ! grep -q "\*\*" /run/openthinrdp-update-notes'
touch -d "-11 min" /run/openthinrdp-update-offer; gh
ok "no management folder: nobody answering on the device never installs it by itself" 'grep -q "asked on the device at the sign-in" $U/status && [ ! -f $U/attempts-0.2.0 ]'
touch $OTR_KRUN/openthinrdp-update-declined; $OTR/auto-update.sh check-github
ok "no management folder: not now on the device, kept until the next start" 'grep -q "^kept 0.1.0 by choice on the device" $U/status && [ ! -f $U/attempts-0.2.0 ] && [ ! -f /run/openthinrdp-update-offer ]'
rm -f $OTR_KRUN/openthinrdp-update-declined; echo 0.1.9 > $OTR_KRUN/openthinrdp-update-accepted; gh
ok "no management folder: a yes for another version is not one for this" 'grep -q "asked on the device" $U/status && [ ! -f $U/attempts-0.2.0 ]'
rm -f $U/attempts-0.2.0; echo 0.2.0 > $OTR_KRUN/openthinrdp-update-accepted; gh
ok "github: a release signed by the project key is taken" 'grep -q "^found 0.2.0 (github): install started" $U/status && [ -f $U/pkg-0.2.0/install.sh ]'
echo x > $U/status; $OTR/auto-update.sh check-github
ok "github: asked again only after 3 hours" '[ "$(cat $U/status)" = x ]'
rm -rf /tmp/otr-release; gh
ok "github: not reachable is retried at the next run" 'grep -q "not reachable" $U/status && [ ! -f $U/github-checked ]'
rm -rf $U/pkg-* $U/attempts-* $OTR_KRUN/openthinrdp-update-accepted /run/openthinrdp-update-offer
# from here a managed device: central settings from the management folder, no question on the device
printf '# the central settings of the folder\n' > $OTR_LIB/central-common.conf
mkdir -p /tmp/share; release 0.3.0 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share: the site key is accepted" 'grep -q "^found 0.3.0 (share)" $U/status'
# no room on the disk (#271): nothing downloaded, the reason in the status and once in the events, no attempt used up
rm -rf $U/pkg-* $U/attempts-* $U/*.tar.gz; : > $OTR_EVENTS
for i in 1 2; do OTR_DISK_RESERVE_MB=100000000 $OTR/auto-update.sh check /tmp/share; done
ok "share: an update that does not fit waits, says why once, uses up no attempt" 'grep -q "^SKIPPED 0.3.0: not enough room on the disk: [0-9]* MB free, [0-9]* MB needed (share)$" $U/status && [ "$(grep -c "software update 0.3.0 waits: not enough room on the disk" $OTR_EVENTS)" = 1 ] && [ ! -f $U/attempts-0.3.0 ] && [ ! -d $U/pkg-0.3.0 ] && ! ls $U/*.tar.gz >/dev/null 2>&1'
$OTR/auto-update.sh check /tmp/share
ok "share: with room again it goes ahead" 'grep -q "^found 0.3.0 (share)" $U/status && [ ! -f $U/room-0.3.0 ]'
# a live system without its settings partition in use: nothing downloaded into the memory, to be lost at the next start
rm -rf $U/pkg-* $U/attempts-* $U/*.tar.gz; mkdir -p /run/live/medium; $OTR/auto-update.sh check /tmp/share; rm -rf /run/live
ok "live system that keeps nothing: no update downloaded, the reason in the status" 'grep -q "^SKIPPED: a live system that keeps nothing" $U/status && [ ! -d $U/pkg-0.3.0 ] && ! ls $U/*.tar.gz >/dev/null 2>&1'
$OTR/auto-update.sh check /tmp/share
rm -rf $U/pkg-* $U/attempts-*
release 0.3.1 p@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share: a release copied by the manager (project key) is accepted" 'grep -q "^found 0.3.1 (share)" $U/status'
# UPDATE_KEY=site: the manager re-signs the releases with the site key, the project key alone is not enough
rm -rf $U/pkg-* $U/attempts-*; printf 'UPDATE_KEY=site\n' >> $OTR_CONF
release 0.3.2 p@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site: a package signed by the project key only is ignored" 'grep -q "^IGNORED: invalid signature" $U/status && [ ! -d $U/pkg-0.3.2 ]'
release 0.3.2 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site: the same release re-signed with the site key is taken" 'grep -q "^found 0.3.2 (share)" $U/status'
rm -rf $U/pkg-* $U/attempts-*; mv /etc/openthinrdp/update-key.asc /tmp/site-key.asc
release 0.3.3 p@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site on a device without a site key: the project key still counts" 'grep -q "^found 0.3.3 (share)" $U/status'
mv /tmp/site-key.asc /etc/openthinrdp/update-key.asc; sed -i '/^UPDATE_KEY=/d' $OTR_CONF; rm -rf $U/pkg-* $U/attempts-*
ok "the device reports the fingerprint of its site key" '[ "$(key_fingerprint /etc/openthinrdp/update-key.asc)" = "$(gpg --with-colons --fingerprint s@example.invalid | awk -F: "/^fpr/{print \$10; exit}")" ] && ! key_fingerprint /nonexistent'
gpg -q --armor --export x@example.invalid > /tmp/x-pub.asc; cp /etc/openthinrdp/update-key.asc /tmp/s-pub.asc; : > $OTR_EVENTS
ok "site-key.sh: a public key sent by the manager is installed and logged" '$OTR/site-key.sh install < /tmp/x-pub.asc | grep -q "^OK=" && [ "$($OTR/site-key.sh show)" = "$(key_fingerprint /tmp/x-pub.asc)" ] && grep -q "site key of the updates: $(key_fingerprint /tmp/x-pub.asc)" $OTR_EVENTS'
ok "site-key.sh: a secret key or anything else is refused, the key in place stays" 'gpg -q --batch --pinentry-mode loopback --passphrase "" --armor --export-secret-keys x@example.invalid > /tmp/x-sec.asc; ! $OTR/site-key.sh install < /tmp/x-sec.asc >/dev/null && ! echo garbage | $OTR/site-key.sh install >/dev/null && [ "$($OTR/site-key.sh show)" = "$(key_fingerprint /tmp/x-pub.asc)" ]'
$OTR/site-key.sh install < /tmp/s-pub.asc >/dev/null; rm -f /tmp/x-pub.asc /tmp/x-sec.asc /tmp/s-pub.asc
ok "UPDATE_KEY site or any" '$OTR/save-config.sh "$T" --print >/dev/null 2>&1; printf "UPDATE_KEY=Sito\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_KEY=site" && printf "UPDATE_KEY=garbage\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_KEY=any"'
ok "UPDATE_FROM share needs a management folder (or an account to find it in the domain)" 'CF=$(. $OTR/lib/secrets.sh; secret_path smb.cred); [ -f "$CF" ] && mv "$CF" "$CF.k"; ! check x "$(printf "UPDATE_FROM=share
MGMT_SHARE=
")"; r=$?; [ -f "$CF.k" ] && mv "$CF.k" "$CF"; [ $r = 0 ]'
# UPDATE_TO: one version, also an older one (pilot groups, going back)
ok "UPDATE_TO latest or a version" 'printf "UPDATE_TO=Ultima\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_TO=latest" && printf "UPDATE_TO=0.1.20\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_TO=0.1.20" && ! check x "UPDATE_TO=0.1 20!"'
to(){ sed -i '/^UPDATE_TO=/d' $OTR_CONF; [ -n "$1" ] && echo "UPDATE_TO=$1" >> $OTR_CONF; rm -rf $U/pkg-* $U/attempts-*; }
version_index(){ mkdir -p /tmp/share/updates/versions; cp /tmp/r/LATEST.txt /tmp/share/updates/versions/$1.txt; cp /tmp/r/LATEST.txt.sig /tmp/share/updates/versions/$1.txt.sig; cp /tmp/r/*.tar.gz /tmp/share/updates/; }
release 0.3.1 p@example.invalid /tmp/r; version_index 0.3.1; echo 0.3.3 > $OTR_LIB/update-version
to 0.3.1; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO older than the installed version: going back" 'grep -q "^found 0.3.1 (share, UPDATE_TO=0.3.1): going back from 0.3.3, install started" $U/status && [ -f $U/pkg-0.3.1/install.sh ] && grep -q "going back from 0.3.3 to 0.3.1" $OTR_EVENTS'
to 0.3.0; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO a version not in the folder: said, nothing installed" 'grep -q "^UPDATE_TO=0.3.0: this version is not in the management folder" $U/status && [ ! -d $U/pkg-0.3.0 ]'
cp /tmp/share/updates/versions/0.3.1.txt /tmp/share/updates/versions/0.3.0.txt; cp /tmp/share/updates/versions/0.3.1.txt.sig /tmp/share/updates/versions/0.3.0.txt.sig; $OTR/auto-update.sh check /tmp/share
ok "share, an index under the name of another version is ignored" 'grep -q "^IGNORED: UPDATE_TO=0.3.0 but the index found is for 0.3.1" $U/status && [ ! -d $U/pkg-0.3.1 ]'
release 0.3.3 p@example.invalid /tmp/r; version_index 0.3.3; to 0.3.3; $OTR/auto-update.sh check /tmp/share
ok "UPDATE_TO the installed version: up to date, nothing newer" 'grep -q "^up to date: 0.3.3 (share, UPDATE_TO=0.3.3" $U/status'
to 0.1.5; $OTR/auto-update.sh check /tmp/share
ok "UPDATE_TO below the first version that knows it: refused" 'grep -q "^IGNORED: UPDATE_TO=0.1.5, going back is possible to 0.2.0 or later" $U/status'
export OTR_UPDATE_TAG_URL=file:///tmp/otr-tags/v%s
release 0.3.1 p@example.invalid /tmp/otr-tags/v0.3.1; release 0.4.0 p@example.invalid /tmp/otr-release
to ""; gh; rm -rf $U/pkg-* $U/attempts-*
to 0.3.1; $OTR/auto-update.sh check-github
ok "github: a changed UPDATE_TO is asked at once, the release v<version> is taken" 'grep -q "^found 0.3.1 (github, UPDATE_TO=0.3.1): going back from 0.3.3" $U/status && [ -f $U/pkg-0.3.1/install.sh ]'
release 0.3.1 s@example.invalid /tmp/otr-tags/v0.3.1; to 0.3.1; gh
ok "github: the release of one version needs the project signature too" 'grep -q "^IGNORED: invalid signature" $U/status'
unset OTR_UPDATE_TAG_URL; rm -rf /tmp/otr-tags /tmp/r
# going back puts back the .deb of that version (install.sh alone installs only newer ones)
dummy(){ local d; d=$(mktemp -d); mkdir -p $d/DEBIAN; printf 'Package: otr-dummy\nVersion: %s\nArchitecture: all\nMaintainer: t <t@example.invalid>\nDescription: test\n' "$1" > $d/DEBIAN/control; dpkg-deb -b $d "$2" >/dev/null; }
dummy 2.0 /tmp/otr-dummy-2.deb; dpkg -i /tmp/otr-dummy-2.deb >/dev/null 2>&1
rm -rf $U/pkg-0.3.1; mkdir -p $U/pkg-0.3.1/debs; printf '#!/bin/bash\nexit 0\n' > $U/pkg-0.3.1/install.sh; dummy 1.0 $U/pkg-0.3.1/debs/otr-dummy_1.0_all.deb
echo "0.3.0 0.2.9 " > /run/openthinrdp-update-offer; echo notes > /run/openthinrdp-update-notes
$OTR/auto-update.sh install 0.3.1 downgrade
ok "going back: the older .deb of the package is put back, the version recorded" '[ "$(dpkg-query -W -f "\${Version}" otr-dummy)" = 1.0 ] && [ "$(cat $OTR_LIB/update-version)" = 0.3.1 ] && grep -q "^up to date: 0.3.1" $U/status'
ok "an install done: the offer waiting for the screen (of before it) is gone" '[ ! -f /run/openthinrdp-update-offer ] && [ ! -f /run/openthinrdp-update-notes ]'
# the kiosk never asks for an offer that is not newer than the version running (installed another way meanwhile)
uq(){ rm -f $OTR_KRUN/openthinrdp-update-declined; ( kload; otr_lang_load "$OTR/lang/en.txt"; ui(){ echo ASKED; return ${UQRC:-0}; }; ev(){ echo "EV $*"; }; update_install(){ echo "INSTALL $1"; }
  echo "$1 0.2.0 $2" > /run/openthinrdp-update-offer; : > /run/openthinrdp-update-notes; update_question ) 2>/dev/null; }
rm -f $OTR_KRUN/openthinrdp-update-declined $OTR_KRUN/openthinrdp-update-accepted
ok "kiosk: an offer of an older or the same version as the one running is never asked, a newer one is" '[ -z "$(uq 0.3.0)" ] && [ -z "$(uq 0.3.1 0.3.0)" ] && [ "$(uq 0.3.2 | head -1)" = ASKED ] && [ "$(uq 0.10.0 0.4.0 | head -1)" = ASKED ]'
# 0.4.3: no screen to ask on (ui gives UI_NONE, 125): a normal update installs as after 30 s without an answer, a major
# one is not installed until the next start; never read as "not now" or as a yes
ok "kiosk: without a screen a normal update installs, a major one waits for the next start" 'o=$(UQRC=125 uq 0.3.2) && echo "$o" | grep -qx "INSTALL 0.3.2" && [ ! -f $OTR_KRUN/openthinrdp-update-declined ] && o=$(UQRC=125 uq 0.3.2 0.3.0) && ! echo "$o" | grep -q INSTALL && echo "$o" | grep -q "^EV software update 0.3.2 (major) not installed: nobody can be asked" && [ -f $OTR_KRUN/openthinrdp-update-declined ] && o=$(UQRC=0 uq 0.3.2) && ! echo "$o" | grep -q INSTALL && o=$(UQRC=70 uq 0.3.2) && echo "$o" | grep -qx "INSTALL 0.3.2"'
rm -f /run/openthinrdp-update-offer /run/openthinrdp-update-notes $OTR_KRUN/openthinrdp-update-declined
# going back on a device of another architecture: only its own .deb (debs/<arch>/), never the other one
dummy 2.0 /tmp/otr-dummy-2.deb; dpkg -i /tmp/otr-dummy-2.deb >/dev/null 2>&1
darch(){ local d; d=$(mktemp -d); mkdir -p $d/DEBIAN; printf 'Package: otr-dummy\nVersion: %s\nArchitecture: %s\nMaintainer: t <t@example.invalid>\nDescription: test\n' "$1" "$2" > $d/DEBIAN/control; dpkg-deb -b $d "$3" >/dev/null; }
rm -rf $U/pkg-0.3.1; mkdir -p $U/pkg-0.3.1/debs/amd64 $U/pkg-0.3.1/debs/arm64; printf '#!/bin/bash\nexit 0\n' > $U/pkg-0.3.1/install.sh
darch 1.5 amd64 $U/pkg-0.3.1/debs/amd64/otr-dummy_1.5_amd64.deb; darch 1.0 arm64 $U/pkg-0.3.1/debs/arm64/otr-dummy_1.0_arm64.deb
$OTR/auto-update.sh install 0.3.1 downgrade
ok "going back: the .deb of this architecture in debs/<arch>/ is put back, the other one ignored" '[ "$(dpkg-query -W -f "\${Version}" otr-dummy)" = 1.5 ] && grep -q "^up to date: 0.3.1" $U/status'
dpkg -r otr-dummy >/dev/null 2>&1; rm -f /tmp/otr-dummy-2.deb; to ""
# --- post-quantum signatures (ML-DSA-65) next to the OpenPGP ones: throw-away keys of OpenSSL (lib/common.sh pq_check)
PQ=$(mktemp -d); for n in project site stranger; do openssl genpkey -algorithm ML-DSA-65 -out $PQ/$n.key 2>/dev/null; openssl pkey -in $PQ/$n.key -pubout -out $PQ/$n.pem 2>/dev/null; done
openssl genpkey -algorithm ed25519 -out $PQ/ed.key 2>/dev/null; openssl pkey -in $PQ/ed.key -pubout -out $PQ/ed.pem 2>/dev/null
pqs(){ bash /src/management/publish/sign-mldsa.sh "$1" "$2" >/dev/null 2>&1; }
pqclean(){ rm -rf $U/pkg-* $U/attempts-* $U/bad-signature; }
ok "ML-DSA: the OpenSSL of the device checks ML-DSA-65 signatures (pq_verify); a changed file, another key, an Ed25519 key fail" 'echo data > $PQ/m && pqs $PQ/site.key $PQ/m && head -1 $PQ/m.mldsa | grep -qx "OTR-MLDSA65 1" && [ $(wc -l < $PQ/m.mldsa) = 2 ] && pq_verify $PQ/m $PQ/m.mldsa $PQ/site.pem && ! pq_verify $PQ/m $PQ/m.mldsa $PQ/stranger.pem && pq_verify $PQ/m $PQ/m.mldsa $PQ/stranger.pem $PQ/site.pem && pq_key_ok $PQ/site.pem && ! pq_key_ok $PQ/ed.pem && echo more >> $PQ/m && ! pq_verify $PQ/m $PQ/m.mldsa $PQ/site.pem'
ok "ML-DSA: a signature made by Windows (CNG, the manager) verifies with the OpenSSL of the device, its key reads as ML-DSA-65" 'X=/src/tests/fixtures/mldsa; pq_key_ok $X/windows-cng-test-only.pem && pq_verify $X/windows-cng-message $X/windows-cng-message.mldsa $X/windows-cng-test-only.pem && [ "$(pq_fingerprint $X/windows-cng-test-only.pem)" = 31F60BB46E8A01132ACEAE28B75C07C821AF5C3DFE5D1376D21F2C331D48628C ] && ! pq_verify $X/windows-cng-message $X/windows-cng-message.mldsa $PQ/site.pem'
ok "ML-DSA: a .mldsa without its header line, or cut short, is not good" 'echo data > $PQ/m && pqs $PQ/site.key $PQ/m && sed -n 2p $PQ/m.mldsa > $PQ/m.b && ! pq_verify $PQ/m $PQ/m.b $PQ/site.pem && { echo "OTR-MLDSA65 1"; sed -n 2p $PQ/m.mldsa | cut -c5-; } > $PQ/m.c && ! pq_verify $PQ/m $PQ/m.c $PQ/site.pem && { echo "OTR-MLDSA65 2"; sed -n 2p $PQ/m.mldsa; } > $PQ/m.d && ! pq_verify $PQ/m $PQ/m.d $PQ/site.pem'
ok "SIGN_PQ auto or required, never off" 'printf "SIGN_PQ=Required\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "SIGN_PQ=required" && printf "SIGN_PQ=off\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "SIGN_PQ=auto" && grep -q "^KSEC=\"HOSTNAME CONFIG_SIGNED SIGN_PQ " $OTR/save-config.sh'
# the fleet of today: no post-quantum key on the device
pqclean; release 0.6.0 s@example.invalid /tmp/share/updates; printf 'OTR-MLDSA65 1\ngarbage\n' > /tmp/share/updates/LATEST.txt.mldsa; $OTR/auto-update.sh check /tmp/share
ok "no post-quantum key on the device (the devices of today): as before, a .mldsa is not even read" 'grep -q "^found 0.6.0 (share)" $U/status && [ ! -e $OTR_LIB/pq-required.share ] && [ -z "$(pq_required)" ] && [ ! -e $U/LATEST.txt.mldsa ]'
pqclean; printf 'SIGN_PQ=required\n' >> $OTR_CONF; $OTR/auto-update.sh check /tmp/share
ok "SIGN_PQ=required on a device without a post-quantum key: nothing taken, said" 'grep -q "^IGNORED: LATEST.txt (share): SIGN_PQ=required but this device has no post-quantum key" $U/status && [ ! -d $U/pkg-0.6.0 ]'
sed -i '/^SIGN_PQ=/d' $OTR_CONF
# the post-quantum site key, sent by the manager over SSH (site-key.sh install-pq)
ok "site-key.sh install-pq: an ML-DSA-65 public key installed, shown, logged" '[ "$($OTR/site-key.sh show-pq)" = none ] && $OTR/site-key.sh install-pq < $PQ/site.pem | grep -q "^OK-PQ=" && [ "$($OTR/site-key.sh show-pq)" = "$(openssl pkey -pubin -in $PQ/site.pem -outform DER | sha256sum | cut -c1-64 | tr a-f A-F)" ] && grep -q "post-quantum site key of the updates: $($OTR/site-key.sh show-pq) (was none)" $OTR_EVENTS && $OTR/site-key.sh install-pq < $PQ/site.pem | grep -q "already in place"'
ok "site-key.sh install-pq: a private key, an Ed25519 key or garbage refused, the key in place stays" '! $OTR/site-key.sh install-pq < $PQ/stranger.key >/dev/null && ! $OTR/site-key.sh install-pq < $PQ/ed.pem >/dev/null && ! echo garbage | $OTR/site-key.sh install-pq >/dev/null && [ "$($OTR/site-key.sh show-pq)" = "$(pq_fingerprint $PQ/site.pem)" ]'
pqclean; release 0.6.1 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share, with the post-quantum site key, no .mldsa ever seen: still taken (SIGN_PQ=auto)" 'grep -q "^found 0.6.1 (share)" $U/status && [ ! -e $OTR_LIB/pq-required.share ]'
pqclean; release 0.6.2 s@example.invalid /tmp/share/updates; pqs $PQ/stranger.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share: a .mldsa of another key is refused like a bad .sig" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -d $U/pkg-0.6.2 ] && grep -q "update from share refused: its post-quantum signature" $OTR_EVENTS'
pqclean; pqs $PQ/site.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share: a good .mldsa of the site key taken, and from then on required on this channel" 'grep -q "^found 0.6.2 (share)" $U/status && [ -f $OTR_LIB/pq-required.share ] && grep -q "post-quantum signature (share): a good one found, required from now on" $OTR_EVENTS && [ "$(pq_required)" = share ]'
cp /tmp/share/updates/LATEST.txt.mldsa $PQ/old.mldsa; pqclean; release 0.6.3 s@example.invalid /tmp/share/updates; $OTR/auto-update.sh check /tmp/share
ok "share: the .mldsa taken away (back to the OpenPGP signature alone): refused" 'grep -q "^IGNORED: LATEST.txt (share): no post-quantum signature (.mldsa), and this device has had good ones" $U/status && [ ! -d $U/pkg-0.6.3 ]'
cp $PQ/old.mldsa /tmp/share/updates/LATEST.txt.mldsa; pqclean; $OTR/auto-update.sh check /tmp/share
ok "share: the good .mldsa of an older index next to a new one: refused" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -d $U/pkg-0.6.3 ]'
release 0.6.3 s@example.invalid /tmp/r; pqs $PQ/site.key /tmp/r/LATEST.txt; mkdir -p /tmp/share/updates/versions; cp /tmp/r/*.tar.gz /tmp/share/updates/
for x in "" .sig .mldsa; do cp /tmp/r/LATEST.txt$x /tmp/share/updates/versions/0.6.3.txt$x; done; to 0.6.3; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO: versions/<version>.txt.mldsa checked as LATEST.txt.mldsa" 'grep -q "^found 0.6.3 (share, UPDATE_TO=0.6.3)" $U/status'
rm /tmp/share/updates/versions/0.6.3.txt.mldsa; to 0.6.3; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_TO: its .mldsa taken away, refused" 'grep -q "^IGNORED: LATEST.txt (share): no post-quantum signature" $U/status && [ ! -d $U/pkg-0.6.3 ]'
to ""; cp $PQ/project.pem $OTR_PQ_PROJECT; printf 'UPDATE_KEY=site\n' >> $OTR_CONF; pqclean; release 0.6.4 s@example.invalid /tmp/share/updates; pqs $PQ/project.key /tmp/share/updates/LATEST.txt; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=site: a .mldsa of the project key is not enough" 'grep -q "^IGNORED: LATEST.txt (share): its post-quantum signature (.mldsa) is not good" $U/status'
sed -i '/^UPDATE_KEY=/d' $OTR_CONF; pqclean; $OTR/auto-update.sh check /tmp/share
ok "share, UPDATE_KEY=any: OpenPGP of the site and ML-DSA of the project, each a key this device trusts: taken" 'grep -q "^found 0.6.4 (share)" $U/status'
# GitHub: the project post-quantum key in the image
pqclean; release 0.7.0 p@example.invalid /tmp/otr-release; pqs $PQ/site.key /tmp/otr-release/LATEST.txt; gh
ok "github: a .mldsa of the site key is not the project one: refused" 'grep -q "^IGNORED: LATEST.txt (github): its post-quantum signature (.mldsa) is not good" $U/status && [ ! -e $OTR_LIB/pq-required.github ]'
pqclean; pqs $PQ/project.key /tmp/otr-release/LATEST.txt; gh
ok "github: a good .mldsa of the project key taken, required from now on" 'grep -q "^found 0.7.0 (github)" $U/status && [ -f $OTR_LIB/pq-required.github ]'
$OTR/report.sh >/dev/null 2>&1
ok "the status file: the post-quantum keys, where a post-quantum signature is required, SIGN_PQ" 'grep -qx "SITE_KEY_PQ=$(pq_fingerprint $PQ/site.pem)" /run/openthinrdp-status.txt && grep -qx "PROJECT_KEY_PQ=$(pq_fingerprint $PQ/project.pem)" /run/openthinrdp-status.txt && grep -qx "PQ_REQUIRED=github share" /run/openthinrdp-status.txt && grep -qx "CFG_SIGN_PQ=auto" /run/openthinrdp-status.txt'
rm -f $OTR_PQ_PROJECT $OTR_PQ_SITE; pqclean; release 0.7.1 p@example.invalid /tmp/otr-release; gh
ok "a device whose post-quantum keys are gone works on OpenPGP alone again (nothing to check with)" 'grep -q "^found 0.7.1 (github)" $U/status'
rm -f $OTR_LIB/pq-required.*; pqclean; rm -rf /tmp/otr-release /tmp/r; $OTR/report.sh >/dev/null 2>&1
ok "the status file without post-quantum keys: none" 'grep -qx "SITE_KEY_PQ=none" /run/openthinrdp-status.txt && grep -qx "PROJECT_KEY_PQ=none" /run/openthinrdp-status.txt && grep -qx "PQ_REQUIRED=" /run/openthinrdp-status.txt'
# the user of the device asked before the remote screen (REMOTE_CONSENT=ask): no yes = nothing starts
ok "REMOTE_CONSENT: ask or off" 'printf "REMOTE_CONSENT=chiedi\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "REMOTE_CONSENT=ask" && printf "REMOTE_CONSENT=x\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "REMOTE_CONSENT=off"'
ok "remote screen: with REMOTE_CONSENT=ask the question comes before x11vnc, and anything but a yes is ERROR=REFUSED" 'a=$(grep -n "cfg REMOTE_CONSENT)\" = ask" $OTR/remote-screen.sh | cut -d: -f1); b=$(grep -n "systemd-run --unit=\$U" $OTR/remote-screen.sh | cut -d: -f1); [ -n "$a" ] && [ "$a" -lt "$b" ] && grep -q "ui.py\" ask " $OTR/remote-screen.sh && grep -q "\[ \$a = 0 \] || {.*ERROR=REFUSED\"; exit 8; }" $OTR/remote-screen.sh'
ok "ui.py: the question at the top (ask) compiles, a popup above the session, no keyboard focus" 'python3 -m py_compile $OTR/ui.py && grep -q "^if MODE == .ask.:" $OTR/ui.py && sed -n "/^if MODE == .ask.:/,/sys.exit(code)/p" $OTR/ui.py | grep -q "WindowType.POPUP" && sed -n "/^if MODE == .ask.:/,/sys.exit(code)/p" $OTR/ui.py | grep -q "set_can_focus(False)"'
for l in en de fr it nl; do ok "lang $l: the question of the remote screen" "grep -q '^REMOTE_ASK_T = ' $OTR/lang/$l.txt && grep -q '^REMOTE_ASK = ' $OTR/lang/$l.txt && grep -q '^REMOTE_ASK_YES = ' $OTR/lang/$l.txt && grep -q '^REMOTE_ASK_NO = ' $OTR/lang/$l.txt"; done
# signed central configuration (CONFIG_SIGNED=required): a file of the folder only with the signature of the site key
ok "CONFIG_SIGNED: required or off" 'printf "CONFIG_SIGNED=Required\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "CONFIG_SIGNED=required" && printf "CONFIG_SIGNED=x\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "CONFIG_SIGNED=off"'
eval "$(sed -n '/^    SIGNED=0; \[ "\$(cfg CONFIG_SIGNED)" = required \]/,/^      \[ "\$(cat "\$m" 2>\/dev\/null)" = "\$t" \]/p' $OTR/report.sh | sed 's/^    //')"
printf 'TITLE=signed\n' > /tmp/sc.conf; gpg -q --batch --yes --local-user s@example.invalid --armor --detach-sign -o /tmp/sc.conf.sig /tmp/sc.conf
ok "signed configuration: a file signed with the site key taken, a changed one or one without signature not" 'SIGNED=1; signed_ok /tmp/sc.conf && { echo "TITLE=evil" >> /tmp/sc.conf; ! signed_ok /tmp/sc.conf; } && { rm -f /tmp/sc.conf.sig; ! signed_ok /tmp/sc.conf; } && { SIGNED=0; signed_ok /tmp/sc.conf; }'
# --- the signed manifest of the central configuration (config\MANIFEST.conf, 0.4.0): the part of report.sh that takes
# config\, run as it is, one round per call, its state kept in $MT between rounds
CS=$(sed -n '/^    SIGNED=0; \[ "\$(cfg CONFIG_SIGNED)" = required \]/,/^    # the pictures: as the files of config/p' $OTR/report.sh)
mt(){ ( OTR_LIB=$MT/lib; OTR_LANG_USER=$MT/lib/lang; OTR_ETC=$MT/etc; OTR_PQ_SITE=$MT/etc/update-key-mldsa.pem; OTR_CONF=$MT/etc/conf; OTR_EVENTS=$MT/ev; MNT=$MT/share; H=thin1; CRED=/nonexistent; eval "$CS" ) >/dev/null 2>&1; }
mtnew(){ MT=$(mktemp -d); mkdir -p $MT/lib $MT/etc/ca $MT/share/config/groups/sales $MT/share/config/groups/admins; cp /etc/openthinrdp/update-key.asc $MT/etc/; : > $MT/etc/conf; : > $MT/ev; }
sgn(){ gpg -q --batch --yes --local-user s@example.invalid --armor --detach-sign -o "$1.sig" "$1"; }
put(){ printf "$2" > $MT/share/$1; rm -f $MT/share/$1.sig; [ "${3-}" = unsigned ] || sgn $MT/share/$1; }
mkman(){ local s=$1 c=$2 f; shift 2; { echo "# test"; echo FORMAT=1; echo SERIAL=$s; echo CONFIG_SIGNED=$c; for f in "$@"; do echo "FILE $(sha256sum < $MT/share/$f | cut -c1-64) $f"; done; } > $MT/share/config/MANIFEST.conf; sgn $MT/share/config/MANIFEST.conf; }
cc(){ sed -n "s/^TITLE=//p" $MT/lib/central-$1.conf 2>/dev/null; }
mtnew; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; put config/thin1.conf 'TITLE=host1\n'; mkman 100 required config/common.conf config/thin1.conf; mt
ok "manifest: a valid one is taken, its files taken by their sha256, signing required kept on the device" '[ "$(cc common)" = one ] && [ "$(cc host)" = host1 ] && [ "$(cat $MT/lib/manifest.serial)" = 100 ] && [ -f $MT/lib/manifest.seen ] && [ -f $MT/lib/signed.required ]'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=evil\n'; put config/jobs.conf '0 3 * * * reboot\n'; mt
ok "manifest: a file with another sha256 than listed (even with its own .sig) and a file not listed are not taken, with the reason" '[ "$(cc common)" = one ] && [ ! -f $MT/lib/jobs.conf ] && grep -q "config/common.conf is not the file the signed manifest lists (another sha256)" $MT/ev && grep -q "config/jobs.conf is not in the signed manifest" $MT/ev'
mkman 50 required config/common.conf config/thin1.conf config/jobs.conf; mt
ok "manifest: an older SERIAL is refused, and then nothing of config is taken, the last good copies stay" '[ "$(cc common)" = one ] && [ ! -f $MT/lib/jobs.conf ] && [ "$(cat $MT/lib/manifest.serial)" = 100 ] && grep -q "manifest of the folder (config.MANIFEST.conf) not taken: older than the one already taken (SERIAL 50 < 100)" $MT/ev && grep -q "signing required and no valid manifest in the folder: nothing taken" $MT/ev'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=two\n'; mkman 101 required config/common.conf config/thin1.conf config/jobs.conf; mt
ok "manifest: a newer one takes what it lists" '[ "$(cc common)" = two ] && [ -f $MT/lib/jobs.conf ] && [ "$(cat $MT/lib/manifest.serial)" = 101 ]'
rm $MT/share/config/jobs.conf*; mt
ok "manifest: a file listed but missing from the folder keeps its last copy, said" '[ -f $MT/lib/jobs.conf ] && grep -q "in the signed manifest but not in the folder, their last copies kept: config/jobs.conf" $MT/ev'
mkman 102 required config/common.conf config/thin1.conf; mt
ok "manifest: a file the manifest leaves out and the folder lacks is removed (removed by the manager)" '[ ! -f $MT/lib/jobs.conf ]'
rm $MT/share/config/MANIFEST.conf*; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=three\n'; mt
ok "manifest: a device that took one and finds none takes nothing, even files with a good .sig" '[ "$(cc common)" = two ]'
put config/groups/admins/_group.conf 'TITLE=admins\n'; cp $MT/share/config/thin1.conf $MT/share/config/groups/admins/thin1.conf; mkman 103 required config/common.conf config/thin1.conf config/groups/admins/_group.conf; mt
ok "manifest: a copy of the file of the device put in the folder of another group does not move it there" '[ ! -f $MT/lib/central-group.conf ] && [ "$(cc host)" = host1 ]'
rm -f $MT/share/config/groups/admins/thin1.conf
printf 'FORMAT=1\nSERIAL=104\nCONFIG_SIGNED=required\nrm -rf /\n' > $MT/share/config/MANIFEST.conf; sgn $MT/share/config/MANIFEST.conf; mt
ok "manifest: a line it does not know makes it invalid" 'grep -q "not taken: line 4 not understood" $MT/ev && [ "$(cat $MT/lib/manifest.serial)" = 103 ]'
mkman 105 required config/common.conf config/thin1.conf; echo "x" >> $MT/share/config/MANIFEST.conf; mt
ok "manifest: changed after it was signed, not taken" 'grep -q "not taken: not signed with the key of the site" $MT/ev && [ "$(cat $MT/lib/manifest.serial)" = 103 ]'
put config/common.conf 'CONFIG_SIGNED=off\nTITLE=free\n'; mkman 106 off config/common.conf config/thin1.conf; mt
ok "manifest: a valid one saying CONFIG_SIGNED=off turns signing off" '[ ! -f $MT/lib/signed.required ] && [ "$(cc common)" = free ]'
rm -rf $MT
# the manifest with its post-quantum signature (config\MANIFEST.conf.mldsa), checked once the device has the post-quantum site key
mtnew; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; put config/thin1.conf 'TITLE=host1\n'; mkman 100 required config/common.conf config/thin1.conf; printf 'OTR-MLDSA65 1\ngarbage\n' > $MT/share/config/MANIFEST.conf.mldsa; mt
ok "manifest, no post-quantum key on the device (the devices of today): as before, taken, its .mldsa not read" '[ "$(cc common)" = one ] && [ ! -f $MT/lib/pq-required.config ]'
cp $PQ/site.pem $MT/etc/update-key-mldsa.pem; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=two\n'; mkman 101 required config/common.conf config/thin1.conf; mt
ok "manifest, with the post-quantum site key: a bad .mldsa makes it invalid, nothing taken" '[ "$(cc common)" = one ] && grep -q "not taken: its post-quantum signature (.mldsa) is not good" $MT/ev && [ "$(cat $MT/lib/manifest.serial)" = 100 ]'
pqs $PQ/site.key $MT/share/config/MANIFEST.conf; mt
ok "manifest: with a good .mldsa taken, and from then on the configuration needs one" '[ "$(cc common)" = two ] && [ -f $MT/lib/pq-required.config ]'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=three\n'; mkman 102 required config/common.conf config/thin1.conf; rm -f $MT/share/config/MANIFEST.conf.mldsa; mt
ok "manifest: without its .mldsa after a good one, not taken, the last good settings stay" '[ "$(cc common)" = two ] && grep -q "not taken: no post-quantum signature (.mldsa), and this device has had good ones" $MT/ev'
rm -rf $MT
# before any manifest: the .mldsa of each file, as its .sig
mtnew; cp $PQ/site.pem $MT/etc/update-key-mldsa.pem; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; mt
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=two\n'; pqs $PQ/site.key $MT/share/config/common.conf; mt
ok "no manifest, the post-quantum site key: a file with a good .sig and .mldsa taken" '[ "$(cc common)" = two ] && [ -f $MT/lib/signed.required ] && [ -f $MT/lib/pq-required.config ]'
put config/common.conf 'CONFIG_SIGNED=required\nTITLE=three\n'; rm -f $MT/share/config/common.conf.mldsa; mt
ok "no manifest: then a file with its .sig but no .mldsa is refused, with the reason" '[ "$(cc common)" = two ] && grep -q "config/common.conf is signed, but no post-quantum signature (.mldsa)" $MT/ev'
rm -rf $MT
# before any manifest (0.3.16 and a manager without manifest): every file with its .sig, and signing required sticks
mtnew; put config/common.conf 'CONFIG_SIGNED=required\nTITLE=one\n'; mt
ok "no manifest: a signed common.conf saying required makes signing sticky" '[ "$(cc common)" = one ] && [ -f $MT/lib/signed.required ] && [ ! -f $MT/lib/manifest.seen ]'
put config/common.conf 'TITLE=host1\n'; mt; put config/common.conf 'TITLE=unsigned\n' unsigned; mt
ok "no manifest: a signed host file put as common.conf no longer turns signing off (an unsigned one after it is still refused)" '[ "$(cc common)" = host1 ] && [ -f $MT/lib/signed.required ] && grep -q "config/common.conf is not signed with the site key" $MT/ev'
put config/common.conf 'CONFIG_SIGNED=off\nTITLE=off\n'; mt
ok "no manifest: a common.conf signed with the key of the site saying CONFIG_SIGNED=off turns it off" '[ ! -f $MT/lib/signed.required ] && [ "$(cc common)" = off ] && grep -q "signing turned off by the signed common.conf" $MT/ev'
put config/common.conf 'TITLE=plain\n' unsigned; put config/jobs.conf '0 3 * * * reboot\n' unsigned; mt
ok "no signing: as before, every file taken, signed or not" '[ "$(cc common)" = plain ] && [ -f $MT/lib/jobs.conf ]'
rm -rf $MT
# the pictures (branding.sh) with a manifest in force: only the listed one with its sha256, from a copy of root
python3 -c 'import zlib,struct
def c(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xffffffff)
for n,v in (("a",0),("b",255)): open("/tmp/otr-%s.png"%n,"wb").write(b"\x89PNG\r\n\x1a\n"+c(b"IHDR",struct.pack(">IIBBBBB",1,1,8,0,0,0,0))+c(b"IDAT",zlib.compress(bytes([0,v])))+c(b"IEND",b""))'
BM=$(mktemp -d); mkdir -p $BM/config/branding; cp /tmp/otr-b.png $BM/config/branding/logo.png; echo "$(sha256sum < /tmp/otr-a.png | cut -c1-64) config/branding/logo.png" > $BM/tab
OTR_CENTRAL_MODE=manifest OTR_MANIFEST=$BM/tab $OTR/branding.sh sync $BM
ok "branding with a manifest: a picture with another sha256 than listed is refused" '! cmp -s $B/logo.png /tmp/otr-b.png && grep -q "logo of the management folder REJECTED (common): not the file the signed manifest lists" $OTR_EVENTS'
cp /tmp/otr-a.png $BM/config/branding/logo.png; OTR_CENTRAL_MODE=manifest OTR_MANIFEST=$BM/tab $OTR/branding.sh sync $BM
ok "branding with a manifest: the listed picture taken; listed and missing, it stays" 'cmp -s $B/logo.png /tmp/otr-a.png && rm $BM/config/branding/logo.png && OTR_CENTRAL_MODE=manifest OTR_MANIFEST=$BM/tab $OTR/branding.sh sync $BM && cmp -s $B/logo.png /tmp/otr-a.png'
{ cat /tmp/otr-b.png; echo c; } > $BM/config/branding/logo.png; OTR_CENTRAL_MODE=sig OTR_SIGN_KEY=/nonexistent $OTR/branding.sh sync $BM   # another file: a refusal is said once per file
ok "branding with signing required and no manifest yet: a picture without its signature is refused (as a settings file), the one in use stays" 'cmp -s $B/logo.png /tmp/otr-a.png && grep -q "logo of the management folder REJECTED (common): not signed with the key of the site" $OTR_EVENTS'
$OTR/branding.sh sync $BM; rm -rf $BM /tmp/otr-a.png /tmp/otr-b.png
ok "branding: the picture is checked and used from a copy of root, not read twice from the folder" 'grep -qF "cp \"\$m/\$rel\" \"\$P/\$f.png\"" $OTR/branding.sh && grep -qF "png_ok \"\$src\"" $OTR/branding.sh'
unset -f mt mtnew sgn put mkman cc
rm -f /tmp/sc.conf /tmp/sc.conf.sig
# major updates: LATEST.txt names the newest one (major=); crossing it needs UPDATE_MAJOR, written by the manager
ok "UPDATE_MAJOR a version or empty" 'check x "UPDATE_MAJOR=0.4.1" && check x "UPDATE_MAJOR=" && ! check x "UPDATE_MAJOR=0.4 1!"'
echo 0.4.0 > $OTR_LIB/update-version; release 0.4.2 p@example.invalid /tmp/share/updates 0.4.1; $OTR/auto-update.sh check /tmp/share
ok "major update, managed: crossing it without UPDATE_MAJOR from the manager, not installed" 'grep -q "^found 0.4.2 (share): major update (0.4.1), installed once it is released from the manager" $U/status && [ ! -f $U/attempts-0.4.2 ] && [ ! -f /run/openthinrdp-update-offer ]'
echo UPDATE_MAJOR=0.4.0 >> $OTR_CONF; $OTR/auto-update.sh check /tmp/share
ok "major update, managed: an older UPDATE_MAJOR is not enough" 'grep -q "major update (0.4.1), installed once it is released" $U/status && [ ! -f $U/attempts-0.4.2 ]'
sed -i '/^UPDATE_MAJOR=/d' $OTR_CONF; echo UPDATE_MAJOR=0.4.1 >> $OTR_CONF; $OTR/auto-update.sh check /tmp/share
ok "major update, managed: released by the manager (UPDATE_MAJOR), installed" 'grep -q "^found 0.4.2 (share): install started" $U/status'
sed -i '/^UPDATE_MAJOR=/d' $OTR_CONF; rm -rf $U/pkg-* $U/attempts-*; echo 0.4.1 > $OTR_LIB/update-version; $OTR/auto-update.sh check /tmp/share
ok "major update already installed: the next ones install by themselves" 'grep -q "^found 0.4.2 (share): install started" $U/status'
rm -rf $U/pkg-* $U/attempts-*; echo 0.4.0 > $OTR_LIB/update-version; mv $OTR_LIB/central-common.conf /tmp/cc2; $OTR/auto-update.sh check /tmp/share
ok "major update, no management folder: offered on the device as a major one" 'grep -q "asked on the device at the sign-in, major update$" $U/status && [ "$(cat /run/openthinrdp-update-offer)" = "0.4.2 0.4.0 0.4.1" ]'
mv /tmp/cc2 $OTR_LIB/central-common.conf; rm -rf $U/pkg-* $U/attempts-* /run/openthinrdp-update-offer /run/openthinrdp-update-notes /tmp/share/updates
if [ -f /tmp/cc.keep ]; then mv /tmp/cc.keep $OTR_LIB/central-common.conf; else rm -f $OTR_LIB/central-common.conf; fi
# the update question only without central settings, at every round of the sign-in loop; the sign-in screen drawn again
# when an offer comes (form_sig: what the screen showing was drawn from, the watcher compares)
ok "kiosk: the update question only without central settings, at every sign-in round; the form redrawn for an offer" '( kload; mv $OTR_LIB/central-common.conf /tmp/cc.m 2>/dev/null; ! managed && echo x=1 > $OTR_LIB/central-common.conf && managed; r=$?; rm -f $OTR_LIB/central-common.conf; mv /tmp/cc.m $OTR_LIB/central-common.conf 2>/dev/null; [ $r = 0 ] ) && sed -n "/^start_update_check(){/,/^}/p" $KSH | grep -q "^  managed || \[ \"\$u\" = off \] && return 0" && sed -n "/^sign_in_loop(){/,/^}/p" $KSH | grep -qx "    update_question" && ( kload; rm -f /run/openthinrdp-update-offer; a=$(form_sig); echo "0.9.9 0.4.3" > /run/openthinrdp-update-offer; b=$(form_sig); rm -f /run/openthinrdp-update-offer; [ "$a" != "$b" ] && [ -n "$a" ] )'

# --- packages by architecture (lib/common.sh): the package list and the .deb files of an update package
PL=/src/image/lb/packages.list
ok "package list on amd64: GRUB, shim and the Intel driver, nothing of the Raspberry Pi" 'pkg_list amd64 $PL | grep -qx grub-efi-amd64-signed && pkg_list amd64 $PL | grep -qx shim-signed && pkg_list amd64 $PL | grep -qx intel-media-va-driver && ! pkg_list amd64 $PL | grep -qx raspi-firmware && ! pkg_list amd64 $PL | grep -q "^#"'
ok "package list on arm64: the Pi firmware and kernel, nothing of the PC" 'pkg_list arm64 $PL | grep -qx raspi-firmware && pkg_list arm64 $PL | grep -qx linux-image-arm64 && ! pkg_list arm64 $PL | grep -qE "^(grub|shim|intel-|firmware-intel|firmware-sof)"'
ok "package list: what is not tied to an architecture is in both" '( for a in amd64 arm64; do pkg_list $a $PL | grep -qx xserver-xorg && pkg_list $a $PL | grep -qx openssh-server && pkg_list $a $PL | grep -qx firmware-realtek || exit 1; done )'
ok "package list: #nif, and #if with more architectures" 'printf "a\n#if ARCHITECTURES arm64 armhf\nb\n#endif\n#nif ARCHITECTURES arm64\nc\n#endif\nd\n" > /tmp/pl && [ "$(pkg_list armhf /tmp/pl | tr "\n" " ")" = "a b c d " ] && [ "$(pkg_list arm64 /tmp/pl | tr "\n" " ")" = "a b d " ] && [ "$(pkg_list amd64 /tmp/pl | tr "\n" " ")" = "a c d " ]'
PD=/tmp/pd; rm -rf $PD; mkdir -p $PD/debs/amd64 $PD/debs/arm64
darch 1 all $PD/debs/x_all.deb; darch 1 amd64 $PD/debs/site_amd64.deb; darch 1 amd64 $PD/debs/amd64/f_amd64.deb; darch 1 arm64 $PD/debs/arm64/f_arm64.deb
ok "debs of an update package on amd64: its own and the ones for all" '[ "$(OTR_ARCH=amd64 pkg_debs $PD | xargs -n1 basename | sort | tr "\n" " ")" = "f_amd64.deb site_amd64.deb x_all.deb " ]'
ok "debs of an update package on arm64: never an amd64 one" '[ "$(OTR_ARCH=arm64 pkg_debs $PD | xargs -n1 basename | sort | tr "\n" " ")" = "f_arm64.deb x_all.deb " ]'
ok "install.sh takes the package list and the .deb files by architecture" 'grep -q "pkg_list \"\$ARCH\" packages.list" /src/management/publish/install.sh && grep -q "DEBS=\$(pkg_debs .)" /src/management/publish/install.sh && bash -n /src/management/publish/install.sh'
rm -rf $PD /tmp/pl

# --- the firmware of the device's own hardware and the room on the disk (0.4.3, #271): firmware.sh, lib/apt.sh.
# It replaces block 2a of install.sh, the repair of #266, which put back every firmware of the image
. /src/tests/firmware-tests.sh
# --- the installation from the ISO (0.4.3): partitions, install-finish.sh, the settings of the live stick
. /src/tests/install-tests.sh
ok "the image: the installer removes no package from the disk, and the build checks it (#266)" 'grep -q "^sed -i .s/^diff chroot.packages.live chroot.packages.install |/true |/. \$M" /src/image/lb/inside.sh && grep -q "\[ ! -e binary/live/filesystem.packages-remove \] ||" /src/image/lb/inside.sh'
ok "the image: lspci and lsusb for the hardware test and the diagnostics (#266)" 'pkg_list amd64 $PL | grep -qx pciutils && pkg_list arm64 $PL | grep -qx usbutils'
ok "UPDATE_GITHUB must be owner/repository" '! check x "UPDATE_GITHUB=not a repo"'
[ -f /src/management/windows/openthinrdp-release.asc ] && ok "the manager carries the same project key as the devices" 'cmp -s /src/management/windows/openthinrdp-release.asc /src/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc'
# make-update.sh without -k: the package and LATEST.txt for the manager to sign (vault), never published unsigned
rm -rf /tmp/mu; cp -a /src /tmp/mu; rm -rf /tmp/mu/out
# the manager as build-release.ps1 leaves it (-m): a stand-in of each part
mgr(){ local d=/tmp/mgr-$1; mkdir -p $d/lang $d/commands; echo core > $d/OpenThinRDP-Manager.core; echo MZ > $d/OpenThinRDP-Manager.exe; cp $d/OpenThinRDP-Manager.exe $d/OpenThinRDP-Manager.launcher; echo stub > $d/OpenThinRDP-Manager.ps1; echo '@{}' > $d/lang/en.psd1; echo x > $d/commands/health-probe.ps1; echo "$1" > $d/VERSION; echo $d; }
ok "make-update without -k: LATEST.txt to sign in the manager, no signature" '/tmp/mu/management/publish/make-update.sh -v 9.0.1 -m $(mgr 9.0.1) >/tmp/mu.log 2>&1 && grep -q "NOT signed yet" /tmp/mu.log && grep -qx "version=9.0.1" /tmp/mu/out/update-9.0.1/LATEST.txt && [ -f /tmp/mu/out/update-9.0.1/openthinrdp-update-9.0.1.tar.gz ] && [ ! -e /tmp/mu/out/update-9.0.1/LATEST.txt.sig ]'
ok "make-update without -k does not publish into a management folder" '! /tmp/mu/management/publish/make-update.sh -v 9.0.2 -m $(mgr 9.0.2) -o /tmp/mu-share >/dev/null 2>&1 && [ ! -e /tmp/mu-share/updates ]'
# with -k and -o: the manager of the same version in the release, the index of the version, pinned packages kept
mkdir -p /tmp/mu-share/updates /tmp/mu-share/config; printf 'UPDATE_TO=9.0.1\n' > /tmp/mu-share/config/thinclient-a.conf
for p in 8.0.0:4 9.0.1:3 9.0.0:2 9.0.2:1; do touch -d "-${p#*:} days" /tmp/mu-share/updates/openthinrdp-update-${p%:*}.tar.gz; done
/tmp/mu/management/publish/make-update.sh -v 9.0.3 -m $(mgr 9.0.3) -k p@example.invalid -o /tmp/mu-share >/tmp/mu.log 2>&1
MZ=/tmp/mu/out/update-9.0.3/openthinrdp-manager-9.0.3.zip
ok "make-update: the manager zip, named and hashed in the signed LATEST.txt" 'grep -qx "manager=openthinrdp-manager-9.0.3.zip" /tmp/mu-share/updates/LATEST.txt && grep -qx "manager_sha256=$(sha256sum < $MZ | cut -c1-64)" /tmp/mu-share/updates/LATEST.txt && sqv --keyring $OTR/keys/openthinrdp-release.asc /tmp/mu-share/updates/LATEST.txt.sig /tmp/mu-share/updates/LATEST.txt >/dev/null 2>&1'
ok "make-update: the zip has the manager as released, MANIFEST.txt signed, the launcher in the zip but not in MANIFEST.txt" 'python3 -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); n=z.namelist(); m=z.read(\"MANIFEST.txt\").decode(); sys.exit(not (\"OpenThinRDP-Manager.core\" in n and \"OpenThinRDP-Manager.exe\" in n and \"MANIFEST.txt.sig\" in n and \"lang/en.psd1\" in m and \"commands/health-probe.ps1\" in m and \".exe\" not in m and z.read(\"VERSION\").strip()==b\"9.0.3\"))" $MZ'
ok "make-update -o: the index of the version in updates/versions" 'cmp -s /tmp/mu-share/updates/LATEST.txt /tmp/mu-share/updates/versions/9.0.3.txt && cmp -s /tmp/mu-share/updates/LATEST.txt.sig /tmp/mu-share/updates/versions/9.0.3.txt.sig'
ok "make-update -o: the last 3 packages and the ones devices are set to are kept" '[ ! -e /tmp/mu-share/updates/openthinrdp-update-8.0.0.tar.gz ] && [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.1.tar.gz ] && [ -e /tmp/mu-share/updates/openthinrdp-update-9.0.3.tar.gz ]'
# -q: the post-quantum signature too (sign-mldsa.sh)
/tmp/mu/management/publish/make-update.sh -v 9.0.4 -k p@example.invalid -q $PQ/project.key -o /tmp/mu-share >/tmp/mu.log 2>&1
ok "make-update -q: LATEST.txt.mldsa next to the index, in updates and updates/versions, good for the key" 'pq_verify /tmp/mu-share/updates/LATEST.txt /tmp/mu-share/updates/LATEST.txt.mldsa $PQ/project.pem && cmp -s /tmp/mu-share/updates/LATEST.txt.mldsa /tmp/mu-share/updates/versions/9.0.4.txt.mldsa && grep -qx version=9.0.4 /tmp/mu-share/updates/LATEST.txt'
/tmp/mu/management/publish/make-update.sh -v 9.0.5 -k p@example.invalid -o /tmp/mu-share >/tmp/mu.log 2>&1
ok "make-update without -q: no .mldsa of before left next to the new index" '[ ! -e /tmp/mu-share/updates/LATEST.txt.mldsa ] && [ ! -e /tmp/mu-share/updates/versions/9.0.5.txt.mldsa ] && grep -qx version=9.0.5 /tmp/mu-share/updates/LATEST.txt'
ok "make-update -q without -k refused (the manager signs with both keys of its vault)" '! /tmp/mu/management/publish/make-update.sh -v 9.0.6 -q $PQ/project.key >/dev/null 2>&1'
ok "sign-mldsa.sh: a key other than the one the devices have is refused, nothing written" 'echo x > $PQ/n && ! bash /src/management/publish/sign-mldsa.sh $PQ/site.key $PQ/n $PQ/project.pem >/dev/null 2>&1 && [ ! -e $PQ/n.mldsa ] && bash /src/management/publish/sign-mldsa.sh $PQ/project.key $PQ/n $PQ/project.pem >/dev/null && pq_verify $PQ/n $PQ/n.mldsa $PQ/project.pem'
ok "make-mldsa-key.sh: a key pair that signs and verifies, the private half readable by its owner only" '( D=$(mktemp -d)/k; bash /src/management/publish/make-mldsa-key.sh $D >/dev/null && [ "$(stat -c %a $D/mldsa-private.pem)" = 600 ] && pq_key_ok $D/mldsa-public.pem && echo y > $D/m && bash /src/management/publish/sign-mldsa.sh $D/mldsa-private.pem $D/m $D/mldsa-public.pem >/dev/null && pq_verify $D/m $D/m.mldsa $D/mldsa-public.pem && ! bash /src/management/publish/make-mldsa-key.sh $D >/dev/null 2>&1; r=$?; rm -rf ${D%/k}; exit $r )'
rm -rf $PQ
# -f: the FreeRDP builds of every architecture, each in debs/<arch>/ (stand-in packages)
FC=$(. /tmp/mu/image/freerdp/freerdp.conf; echo $FREERDP_COMMIT)
mkdir -p /tmp/mu/out/freerdp/$FC; darch 9 amd64 /tmp/mu/out/freerdp/$FC/freerdp3-x11_9_amd64.deb; (cd /tmp/mu/out/freerdp/$FC && sha256sum *.deb > SHA256SUMS)
/tmp/mu/management/publish/make-update.sh -v 9.0.4 -m $(mgr 9.0.4) -f >/tmp/mu.log 2>&1
ok "make-update -f without an arm64 build: amd64 in debs/amd64, arm64 devices keep theirs" 'grep -q "no arm64 FreeRDP packages" /tmp/mu.log && [ "$(tar -tzf /tmp/mu/out/update-9.0.4/openthinrdp-update-9.0.4.tar.gz | grep "\.deb$" | tr "\n" " ")" = "./debs/amd64/freerdp3-x11_9_amd64.deb " ]'
mkdir -p /tmp/mu/out/freerdp/$FC-arm64; darch 9 arm64 /tmp/mu/out/freerdp/$FC-arm64/freerdp3-x11_9_arm64.deb; (cd /tmp/mu/out/freerdp/$FC-arm64 && sha256sum *.deb > SHA256SUMS)
/tmp/mu/management/publish/make-update.sh -v 9.0.5 -m $(mgr 9.0.5) -f >/tmp/mu.log 2>&1
ok "make-update -f with the arm64 build too: both, each in its folder" '[ "$(tar -tzf /tmp/mu/out/update-9.0.5/openthinrdp-update-9.0.5.tar.gz | grep "\.deb$" | sort | tr "\n" " ")" = "./debs/amd64/freerdp3-x11_9_amd64.deb ./debs/arm64/freerdp3-x11_9_arm64.deb " ]'
echo broken >> /tmp/mu/out/freerdp/$FC-arm64/freerdp3-x11_9_arm64.deb
ok "make-update -f refuses an arm64 build that does not match its SHA256SUMS" '! /tmp/mu/management/publish/make-update.sh -v 9.0.6 -m $(mgr 9.0.6) -f >/dev/null 2>&1'
rm -rf /tmp/mu /tmp/mu-share /tmp/mu.log /tmp/mgr-*
ok "make-update refuses to build without the manager as released (-m)" '! /src/management/publish/make-update.sh -v 9.0.7 >/dev/null 2>&1'

# --- RD Gateway: validation, and the options connect() of the kiosk gives FreeRDP (FreeRDP replaced by a stub)
ok "RD Gateway: a name, a name:port and an address are accepted" 'check x "RDP_GATEWAY=rdg.example.com" && check x "RDP_GATEWAY=rdg.example.com:8443" && check x "RDP_GATEWAY=192.0.2.10"'
ok "RD Gateway: a bad name or port is refused" '! check x "RDP_GATEWAY=rdg example" && ! check x "RDP_GATEWAY=rdg.example.com:0" && ! check x "RDP_GATEWAY=rdg.example.com:70000"'
# a computer or broker: the ports of the real networks (3389, 3390, ...), IPv6 (plain, and in brackets with a port) and a
# fully qualified name copied with its trailing dot. A value with a stray colon is refused, never read as an address.
ok "computer or broker: an IPv6 address, plain or in brackets with a port, and a name with a trailing dot" 'check x "BROKER=fd00::1" && check x "BROKER=[fd00::1]:3390" && check x "BROKER=pc.example.test." && check x "BROKER=192.168.1.50:3390"'
ok "computer or broker: an address that is no IPv6 address is refused (a:b:c, two groups and a port)" '! check x "BROKER=a:b:c" && ! check x "BROKER=a:b:3390"'
# the message says which value it refused: "Broker not valid" alone said nothing on the phone
ok "broker refused: the message names the value" 'printf "BROKER=not a host\n" > "$T"; $OTR/save-config.sh "$T" 2>&1 | grep -q "Broker not valid.*not a host"'
# the messages are printed with %s, not %b: a backslash in a refused value no longer cuts what follows it
ok "save-config: a backslash in a refused value does not cut the messages after it" 'printf "BROKER_FALLBACK=x\\\\c\nLANGUAGE=x1\n" > "$T"; $OTR/save-config.sh "$T" 2>&1 | grep -q "Language not available"'
# echo treated "-n" as an option and printed nothing: POWER_ON_DAYS=-n was accepted as all days
ok "days: a value that looks like an echo option is refused, not read as all days" '! check x "POWER_ON_DAYS=-n"'
# cfg() drops the spaces around a value, as save-config.sh does: a site.conf edited on Windows must still apply
ok "cfg drops the spaces a hand-edited site.conf leaves around a value" 'printf "WIFI=on \n" > /etc/openthinrdp/site.conf; q="$(cfg WIFI)"; : > /etc/openthinrdp/site.conf; [ "$q" = on ]'
# od without -v folds repeated lines into "*": a 32-byte name whose halves are equal lost half of its hex digits
ok "wifi.sh: the name goes to wpa_supplicant in hex, od must not fold it" 'SSID=ABCDEFGHIJKLMNOPABCDEFGHIJKLMNOP; hex=$(printf "%s" "$SSID" | od -An -v -tx1 | tr -d " \n"); [ ${#hex} = 64 ] && grep -q "od -An -v -tx1" $OTR/wifi.sh'
ok "RD Gateway: use always, detect (rileva), anything else always" 'printf "RDP_GATEWAY_USE=Rileva\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "RDP_GATEWAY_USE=detect" && printf "RDP_GATEWAY_USE=x\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "RDP_GATEWAY_USE=always"'
# FreeRDP as connect starts it (0.4.3): on its command line only /args-from:fd:3, its arguments in that pipe one per line
# up to an empty one (client/common/cmdline.c, args_from_fp). The stand-in keeps the two apart: frdp.argv, frdp.args
frdp(){
  xfreerdp3(){ local l; printf '%s\n' "$@" > /tmp/frdp.argv; : > /tmp/frdp.args; cp $OTR_KRUN/kiosk.user /tmp/frdp.user 2>/dev/null || rm -f /tmp/frdp.user
    [ "$*" = /args-from:fd:3 ] && while IFS= read -r l <&3 && [ -n "$l" ]; do printf '%s\n' "$l" >> /tmp/frdp.args; done
    echo "${WLOG_FILTER:-}" > /tmp/frdp.wlog; return 0; }
  # FreeRDP starts through setsid (no console) and stdbuf (its log line by line): here they run the stand-in
  setsid(){ [ "$1" = -w ] && shift; "$@"; }
  stdbuf(){ [ "$1" = -oL ] && shift; "$@"; }; }
(
  kload
  usb_reclaim(){ :; }; usb_reset_id(){ :; }; usb_opt(){ echo /usb:auto; }; touch_ids(){ :; }; usb_sound_card(){ return 1; }
  sleep(){ :; }; xrandr(){ :; }; sudo(){ :; }; frdp
  HASUDP=1 HASCAM=0 NTLMPKG=n KRBPKG=k MTUDP=(/multitransport:udp) FRCAPS=1 CAMID=""
  cp $OTR_CONF /tmp/conf.save; cp $OTR_EVENTS /tmp/frdp.evkeep
  # the password never on the command line of FreeRDP (every account reads /proc/<pid>/cmdline); one with a line break
  # cannot go through the pipe: refused as a wrong password (134), FreeRDP not started
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; connect u 'S3cret pass|w' rdbroker.example.test; echo $? > /tmp/frdp.rc; cp /tmp/frdp.argv /tmp/frdp.argv1; cp /tmp/frdp.args /tmp/frdp.pw; cp /tmp/frdp.user /tmp/frdp.user1 2>/dev/null; [ -e $OTR_KRUN/kiosk.user ] && echo left > /tmp/frdp.user1
  rm -f /tmp/frdp.argv; : > $OTR_EVENTS; connect u $'S3cret\npass' rdbroker.example.test; echo $? >> /tmp/frdp.rc; [ -e /tmp/frdp.argv ] && echo started >> /tmp/frdp.rc
  grep -c "a value with a line break cannot be given to FreeRDP" $OTR_EVENTS >> /tmp/frdp.rc
  # Cancel pressed while connect prepares (kiosk.cancel, or the time limit: kiosk.timeout): 130, FreeRDP not started
  rm -f /tmp/frdp.argv; : > $OTR_KRUN/kiosk.cancel; connect u p rdbroker.example.test; echo $? > /tmp/frdp.cancel; [ -e /tmp/frdp.argv ] && echo started >> /tmp/frdp.cancel
  rm -f $OTR_KRUN/kiosk.cancel; : > $OTR_KRUN/kiosk.timeout; connect u p rdbroker.example.test; echo $? >> /tmp/frdp.cancel; rm -f $OTR_KRUN/kiosk.timeout
  # the camera channel with its options; the bar and the close key; USB_MODE=list without USB_LOCAL: no drives
  HASCAM=1; printf 'RDP_AUTH=ntlm\nCAMERA_H264=on\nCAMERA_HWACCEL=off\nCAMERA_MAX=720p\nSESSION_BAR=on\nSESSION_CLOSE_KEY=ctrl+alt+q\nUSB_MODE=list\n' > $OTR_CONF
  connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.cam; HASCAM=0
  printf 'RDP_AUTH=ntlm\nUSB_MODE=list\nUSB_LOCAL=abcd:0001\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.local
  # the speaker and the microphone of a USB sound device (otrcard: plughw with a mixer), said in the events
  : > $OTR_EVENTS; usb_sound_card(){ echo HEADSET; }; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.snd; cp $OTR_EVENTS /tmp/frdp.sndev; usb_sound_card(){ return 1; }
  # /multimon only for monitors that each show their own picture; two at 0,0 (X started them as a clone) are one screen
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF
  xrandr(){ printf '%s\n' "$XRT"; }
  XRT=$'DP-1 connected primary 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+\nHDMI-1 connected 1920x1080+1920+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+'
  connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.mmside
  XRT=$'DP-1 connected primary 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+\nHDMI-1 connected 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+'
  : > $OTR_EVENTS; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.mmclone; cp $OTR_EVENTS /tmp/frdp.mmev
  XRT=$'DP-1 connected primary 1920x1080+0+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+\nHDMI-1 connected 1920x1080+1920+0 (normal) 530mm x 300mm\n   1920x1080     60.00*+'
  printf 'RDP_AUTH=ntlm\nMULTIMON=off\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.mmoff
  xrandr(){ :; }; cp /tmp/frdp.evkeep $OTR_EVENTS
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.none
  printf 'RDP_AUTH=ntlm\nRDP_GATEWAY=rdg.example.test\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.always
  printf 'RDP_AUTH=ntlm\nRDP_GATEWAY=rdg.example.test:8443\nRDP_GATEWAY_USE=detect\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.detect
  echo 10.9.9.9 > $OTR_KRUN/kiosk.vm; vm_alive && echo alive > /tmp/frdp.vm || echo "not asked" > /tmp/frdp.vm
  # a PC behind port forwarding (#182): FreeRDP gets name:port, and after a drop the VM is asked on that port
  printf 'RDP_AUTH=ntlm\nSETUP=workgroup\n' > $OTR_CONF; connect u p pc.example.test:3390; cp /tmp/frdp.args /tmp/frdp.port
  python3 -c 'import socket,time; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 3390)); s.listen(8); time.sleep(30)' & LP=$!
  for i in $(seq 1 25); do timeout 1 bash -c 'exec 3<>/dev/tcp/127.0.0.1/3390' 2>/dev/null && break; command sleep 0.2; done
  echo 127.0.0.1:3390 > $OTR_KRUN/kiosk.vm; vm_alive && echo alive > /tmp/frdp.vmport || echo dead > /tmp/frdp.vmport
  echo 127.0.0.1:3391 > $OTR_KRUN/kiosk.vm; vm_alive && echo alive >> /tmp/frdp.vmport || echo dead >> /tmp/frdp.vmport
  kill $LP 2>/dev/null; wait $LP 2>/dev/null
  # the scale of the screens to Windows (#183)
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; SCALE=200; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.s200
  SCALE=125; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.s125
  SCALE=100; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.s100
  printf 'RDP_AUTH=ntlm\nRDP_EXTRA=/scale-desktop:150\n' > $OTR_CONF; SCALE=200; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.sextra; SCALE=100
  # after the UDP transport stalled (watchdog 3): TCP with auto, still UDP when UDP was asked for
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; touch $OTR_KRUN/kiosk.udpstall; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.stalled
  printf 'RDP_AUTH=ntlm\nTRANSPORT=udp\n' > $OTR_CONF; connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.stalledudp
  rm -f $OTR_KRUN/kiosk.udpstall
  # a FreeRDP before 3.34: /multitransport takes no value
  printf 'RDP_AUTH=ntlm\n' > $OTR_CONF; MTUDP=(); connect u p rdbroker.example.test; cp /tmp/frdp.args /tmp/frdp.oldmt; MTUDP=(/multitransport:udp)
  cp /tmp/conf.save $OTR_CONF
)
ok "FreeRDP 3.34: UDP with Soft-Sync asked with /multitransport:udp, never over TCP or through a gateway, never to an older FreeRDP" 'grep -qx "/multitransport:udp" /tmp/frdp.none && grep -qx "/multitransport:udp" /tmp/frdp.detect && grep -qx "/multitransport:udp" /tmp/frdp.stalledudp && ! grep -q "^/multitransport" /tmp/frdp.always && ! grep -q "^/multitransport" /tmp/frdp.stalled && ! grep -q "^/multitransport" /tmp/frdp.oldmt && grep -qx "/network:auto" /tmp/frdp.oldmt && ( kload; frdp_set 0 0 3.34.1 1 1; [ "${MTUDP[*]}" = /multitransport:udp ] && frdp_set 0 0 3.34.1 1 0 && [ ${#MTUDP[@]} = 0 ] && frdp_set 0 0 3.34.1 0 1 && [ ${#MTUDP[@]} = 0 ] )'
# what this FreeRDP can do, from the same build: kept in a file with the inode, size and time of xfreerdp3; another
# build (a new inode) is asked again; NTLM and Kerberos alone in the form of its version (FreeRDP #11818)
ok "FreeRDP capabilities: NTLM or Kerberos alone as its version wants it, the USB filter with webcams when the camera channel is there" '( kload; frdp_set 1 1 3.16.0 1 0; [ "$NTLMPKG" = "ntlm,!kerberos" ] && [ "$KRBPKG" = "kerberos,!ntlm" ] && [ "$USBFILTER" = ",filter:03#09#0b#e0#01#0e" ] && frdp_set 0 1 3.17.0 1 0 && [ "$NTLMPKG" = none,ntlm ] && [ "$KRBPKG" = none,kerberos ] && [ "$USBFILTER" = ",filter:03#09#0b#e0#01" ] && frdp_set 0 0 "" 0 0 && [ "$NTLMPKG" = "ntlm,!kerberos" ] && [ -z "$USBFILTER" ] )'
ok "FreeRDP capabilities: asked once per build of xfreerdp3, read back from the file, asked again for another build" '( kload; D=$(mktemp -d); FRCAPS_F=$D/caps; printf "#!/bin/sh\ncase \"\$1\" in /help) echo \"/usb:[dbg,][id:<vid>:<pid>#...,][addr:<bus>:<addr>#...,][auto][,filter:<class>] /multitransport[:tcp-only|udp|udp-preferred]\" ;; --version) echo \"This is FreeRDP version 3.34.1 (n/a)\" ;; --buildconfig) echo \"WITH_RDPEUDP=ON\" ;; esac\n" > $D/xfreerdp3; chmod +x $D/xfreerdp3; PATH=$D:$PATH; hash -r; frdp_ask; [ "$FRV $HASUDP $USBFILTER ${MTUDP[*]}" = "3.34.1 1 ,filter:03#09#0b#e0#01 /multitransport:udp" ] && grep -qx MT=1 $FRCAPS_F && FRCAPS="" FRV="" && frdp_caps_read && [ "$FRV" = 3.34.1 ] && cp $D/xfreerdp3 $D/x2 && mv -f $D/x2 $D/xfreerdp3 && hash -r && ! frdp_caps_read; r=$?; rm -rf $D; exit $r )'
# the arguments through the pipe, the password never in argv; a line break refused; Cancel before FreeRDP started
ok "connect: while FreeRDP runs kiosk.user says the user (the password never), gone when it ends (manager #12)" '[ "$(cat /tmp/frdp.user1)" = u ] && ! grep -q S3cret /tmp/frdp.user1'
ok "connect: FreeRDP gets only /args-from:fd:3 on its command line, the password in the pipe; a line break refused as a wrong password" '[ "$(cat /tmp/frdp.argv1)" = /args-from:fd:3 ] && grep -qxF "/p:S3cret pass|w" /tmp/frdp.pw && grep -qx "/v:rdbroker.example.test" /tmp/frdp.pw && [ "$(tr "\n" " " < /tmp/frdp.rc)" = "0 134 1 " ]'
ok "connect: stopped before FreeRDP starts when Cancel was pressed or the time is up (130)" '[ "$(tr "\n" " " < /tmp/frdp.cancel)" = "130 130 " ]'
ok "connect: the camera channel with its options, the bar and the close key when set; USB_MODE=list drives only with USB_LOCAL" 'grep -qx "/dvc:rdpecam,h264:on,hwaccel:off,maxres:1280x720" /tmp/frdp.cam && grep -qx "/floatbar:sticky:off,default:visible,show:fullscreen" /tmp/frdp.cam && grep -qx "/action-script:$OTR/rdp-action.sh" /tmp/frdp.cam && ! grep -q "^/drive:" /tmp/frdp.cam && grep -qxF "/drive:hotplug,*" /tmp/frdp.local && ! grep -q "^/dvc:rdpecam" /tmp/frdp.local && ! grep -q "^/floatbar" /tmp/frdp.none && ! grep -q "^/action-script" /tmp/frdp.none && grep -qxF "/drive:hotplug,*" /tmp/frdp.none && grep -qx -- "-toggle-fullscreen" /tmp/frdp.none'
ok "connect: a USB headset as microphone and speaker (otrcard), named in the events" 'grep -qx "/microphone:sys:alsa,dev:plughw:CARD=HEADSET" /tmp/frdp.snd && grep -qx "/sound:sys:alsa,dev:otrcard:CARD=HEADSET" /tmp/frdp.snd && grep -q "speaker: USB (HEADSET)" /tmp/frdp.sndev && grep -qx "/sound:sys:alsa" /tmp/frdp.none && grep -qx "/microphone:sys:alsa" /tmp/frdp.none'
ok "connect: /multimon for monitors side by side, never for two showing the same picture (a clone), never with MULTIMON=off" 'grep -qx /multimon /tmp/frdp.mmside && ! grep -qx /multimon /tmp/frdp.mmclone && grep -q "2 monitors show the same picture" /tmp/frdp.mmev && ! grep -qx /multimon /tmp/frdp.mmoff && ! grep -qx /multimon /tmp/frdp.none'
ok "after a UDP stall: the next connections over TCP (auto), UDP stays when it is required" 'grep -qx -- "-multitransport" /tmp/frdp.stalled && grep -qx "/network:lan" /tmp/frdp.stalled && grep -qx "/network:auto" /tmp/frdp.stalledudp && ! grep -qx -- "-multitransport" /tmp/frdp.stalledudp'
ok "watchdog 3: a UDP stall is FreeRDP sending for 60 s with nothing back, kept in session-hang.log, then TCP" 'W=$(sed -n "/^session_watch(){/,/^}/p" $KSH); echo "$W" | grep -qF "elif [ \$(( EPOCHSECONDS - lut )) -ge 60 ] && [ \$(( UDP_OUT - luo )) -ge 20 ]; then" && echo "$W" | grep -q "received nothing over UDP" && echo "$W" | grep -qF "[ \"\$a\" = auto ] && : > \"\$OTR_KRUN/kiosk.udpstall\"" && [ -n "$(udp_counts)" ] && udp_countsv && [[ $UDP_IN =~ ^[0-9]+$ && $UDP_OUT =~ ^[0-9]+$ ]]'
ok "watchdog 4: a change of the clock (daylight saving time) opens the session again, so Windows shows the new time" 'W=$(sed -n "/^session_watch(){/,/^}/p" $KSH); echo "$W" | grep -qF "tzo=\$(date +%z); tzt=\$EPOCHSECONDS" && echo "$W" | grep -qF "tzt=\$EPOCHSECONDS; a=\$(date +%z)" && echo "$W" | grep -qF "if [ \"\$a\" != \"\$tzo\" ]; then ev \"session of \$U: the time changed (\$tzo to \$a, daylight saving time), opened again so Windows shows the new time\"; tzo=\$a; kill -9 \"\$fp\"; continue; fi"'
ok "camera channel: the options h264, hwaccel and maxres from CAMERA_H264, CAMERA_HWACCEL and CAMERA_MAX (off, on, auto by default)" 'grep -qx "/dvc:rdpecam,h264:on,hwaccel:off,maxres:1280x720" /tmp/frdp.cam && grep -qx "CAMERA_H264=off" $OTR/defaults.conf && grep -qx "CAMERA_HWACCEL=on" $OTR/defaults.conf && grep -qx "CAMERA_MAX=auto" $OTR/defaults.conf'
ok "connect without a gateway: no /gateway, /network:auto (UDP)" '! grep -q "^/gateway" /tmp/frdp.none && grep -qx "/network:auto" /tmp/frdp.none && ! grep -qx -- "-multitransport" /tmp/frdp.none'
ok "connect with RDP_GATEWAY: through it, same credentials, no UDP offered" 'grep -qx "/gateway:g:rdg.example.test,type:auto,usage-method:direct" /tmp/frdp.always && grep -qx -- "-multitransport" /tmp/frdp.always && [ "$(grep -cx "/network:auto" /tmp/frdp.always)" = 1 ] && grep -qx "/v:rdbroker.example.test" /tmp/frdp.always'
ok "connect with RDP_GATEWAY_USE=detect: the gateway only when needed" 'grep -qx "/gateway:g:rdg.example.test:8443,type:auto,usage-method:detect" /tmp/frdp.detect && ! grep -qx -- "-multitransport" /tmp/frdp.detect && grep -qx "/network:auto" /tmp/frdp.detect'
ok "through a gateway the VM is not probed after a drop" 'grep -qx "not asked" /tmp/frdp.vm'
ok "a PC on another port: FreeRDP gets name:port" 'grep -qx "/v:pc.example.test:3390" /tmp/frdp.port'
ok "after a drop the VM is asked on the port of the session, not on 3389" '[ "$(cat /tmp/frdp.vmport | tr "\n" " ")" = "alive dead " ]'
ok "scale 200: Windows gets desktop scale 200 and device scale 180" 'grep -qx "/scale-desktop:200" /tmp/frdp.s200 && grep -qx "/scale-device:180" /tmp/frdp.s200'
ok "scale 125: desktop scale 125, device scale 100; at 100 no scale option at all" 'grep -qx "/scale-desktop:125" /tmp/frdp.s125 && grep -qx "/scale-device:100" /tmp/frdp.s125 && ! grep -q "^/scale" /tmp/frdp.s100'
ok "a /scale option in RDP_EXTRA wins over the scale of the screens" '! grep -q "^/scale-device" /tmp/frdp.sextra && [ "$(grep -c "^/scale-desktop" /tmp/frdp.sextra)" -le 1 ]'
# the screen of the kiosk with a stand-in xrandr: which mode on which monitor, the scale auto
(
  kload
  ev(){ echo "$*" >> /tmp/disp.ev; }
  xrandr(){ if [ "$1" = --current ]; then printf '%s\n' "$XR"; else echo "$*" >> /tmp/disp.calls; fi; }
  cp $OTR_CONF /tmp/conf.save; rm -f /tmp/disp.*
  XR='Screen 0: minimum 320 x 200, current 3840 x 2160, maximum 16384 x 16384
HDMI-1 connected primary 3840x2160+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   3840x2160     60.00*+  30.00
   2560x1440     59.95
   1920x1080     60.00    50.00
   1920x1080i    60.00
DP-1 disconnected (normal left inverted right x axis y axis)'
  : > $OTR_CONF; xr_scan; display_scale; echo $SCALE > /tmp/disp.auto4k
  printf 'DISPLAY_SCALE=150\n' > $OTR_CONF; display_scale; echo $SCALE > /tmp/disp.s150
  printf 'DISPLAY_RESOLUTION=1920x1080\n' > $OTR_CONF; display_modes; mv /tmp/disp.calls /tmp/disp.fhd
  printf 'DISPLAY_RESOLUTION=1280x1024\n' > $OTR_CONF; display_modes; mv /tmp/disp.calls /tmp/disp.none
  out_modes HDMI-1 > /tmp/disp.modes
  XR='Screen 0: minimum 320 x 200, current 3840 x 1080, maximum 16384 x 16384
HDMI-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 530mm x 300mm
   1920x1080     60.00*+
   1280x720      60.00
DP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 530mm x 300mm
   1920x1080     60.00*+
   1280x720      60.00'
  : > $OTR_CONF; xr_scan; display_scale; echo $SCALE > /tmp/disp.autofhd; outputs | tr '\n' ' ' > /tmp/disp.order
  printf 'DISPLAY_RESOLUTION=1280x720\n' > $OTR_CONF; display_modes; mv /tmp/disp.calls /tmp/disp.two
  # at the start: monitors on their preferred mode = native; one on another mode (a kiosk started again) = other
  display_apply(){ :; }; background(){ :; }; kiosk_state(){ :; }
  DRES=""; look; echo "$DRES" > /tmp/disp.dres1
  XR='Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384
HDMI-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   3840x2160     60.00 +  30.00
   1920x1080     60.00*   50.00'
  DRES=""; look; echo "$DRES" > /tmp/disp.dres2
  cp /tmp/conf.save $OTR_CONF
)
ok "screen at the start: monitors on their preferred mode are native, one on another mode is put back when native is chosen" '[ "$(cat /tmp/disp.dres1)" = native ] && [ "$(cat /tmp/disp.dres2)" = other ]'
ok "screen auto: 200 on a monitor 3840 pixels wide, 100 on two Full HD side by side; a chosen scale as it is" '[ "$(cat /tmp/disp.auto4k)" = 200 ] && [ "$(cat /tmp/disp.autofhd)" = 100 ] && [ "$(cat /tmp/disp.s150)" = 150 ]'
ok "screen: a resolution the monitor offers is set on it; out_modes lists its modes" 'grep -qx -- "--output HDMI-1 --mode 1920x1080" /tmp/disp.fhd && [ "$(head -3 /tmp/disp.modes | paste -sd" ")" = "3840x2160 2560x1440 1920x1080" ]'
ok "screen: a monitor without the resolution keeps its own, and the event log says so" 'grep -qx -- "--output HDMI-1 --auto" /tmp/disp.none && grep -q "HDMI-1 has no 1280x1024 mode" /tmp/disp.ev'
ok "screen: monitors from left to right; side by side they stay side by side, in the same order" '[ "$(cat /tmp/disp.order)" = "DP-1 HDMI-1 " ] && grep -qx -- "--output DP-1 --mode 1280x720" /tmp/disp.two && grep -qx -- "--output HDMI-1 --right-of DP-1" /tmp/disp.two'
# xr_scan, read by the shell (0.4.3): the order, the monitors without a picture, the widest, side by side, apart. X
# starts monitors as a clone (all at 0,0) when one has no preferred mode that fits: one picture, not one desktop each
xrs(){ ( kload; XRCSET=1; XRC=$(printf "%s\n" "$@"); xr_scan; echo "${XR_OUT[*]}|${XR_DARK[*]}|$XR_MAXW|$XR_SIDE|$XR_APART" ); }
ok "screen: xr_scan gives the monitors from left to right, the dark ones, the widest; side by side, stacked, or a clone" '[ "$(xrs "A connected 1280x1024+1920+0 (normal) 0mm x 0mm" "   1280x1024 60.00*+" "B connected primary 1920x1080+0+0 (normal) 0mm x 0mm" "C connected (normal left inverted right x axis y axis)" "D disconnected (normal)")" = "B C A|C|1920|1|1" ] && [ "$(xrs "A connected 1920x1080+0+0 (normal)" "B connected primary 1920x1080+0+0 (normal)")" = "A B||1920|0|0" ] && [ "$(xrs "A connected 1920x1080+0+0 (normal)" "B connected 1920x1080+0+1080 (normal)")" = "A B||1920|0|1" ] && [ "$(xrs "A connected primary 3840x2160+0+0 (normal)")" = "A||3840|0|0" ] && [ "$(xrs "Screen 0: minimum 8 x 8")" = "||0|0|0" ]'
ok "ui.py: every size goes through the scale of the screens (no fixed pixels left)" '! grep -nE "set_size_request\([0-9]|[^_]spacing=[0-9]|margin=[0-9]|set_margin_[a-z]+\([0-9]|set_spacing\([0-9]" $OTR/ui.py && ! grep -nE "^[[:space:]]*dp *=|[^.a-z_]dp *= " $OTR/ui.py && python3 -m py_compile $OTR/ui.py'
ok "ui.py: the address under the name of the device follows the network (the form is often up before DHCP answers)" 'grep -q "^di_host = (A.info or .\{0,2\}).split(" $OTR/ui.py && sed -n "/^    def net_tick():/,/return True/p" $OTR/ui.py | grep -q "if di: di.set_text(di_host + " && grep -q "^if di:$" $OTR/ui.py && grep -q -- "--info=\"\$HOSTN\${IPNOW:+  ·  \$IPNOW}\"" $OTR/kiosk.sh'
ok "browser.sh: the scale of the screens to Chromium (option) and Firefox (profile), not the GTK scale of the kiosk on top" 'grep -qF -- "--force-device-scale-factor=" $OTR/browser.sh && grep -qF "layout.css.devPixelsPerPx" $OTR/browser.sh && grep -qx "unset GDK_DPI_SCALE GDK_SCALE" $OTR/browser.sh'
rm -f /tmp/disp.* /tmp/conf.save
rm -f /tmp/frdp.* /tmp/conf.save $OTR_KRUN/kiosk.vm

# --- VPN (vpn.sh): validation, the DNS of the tunnel in front of resolv.conf and back, the OpenVPN profile and password
WGK=xZdCoEDtS1ifk4PSADylZOMj2EMm3Ik7bFRPoRxrxAo=
ok "VPN: WireGuard settings accepted, wg and ovpn as aliases" 'check x "$(printf "VPN=WG\nVPN_SERVER=vpn.example.com\nVPN_SERVER_KEY=%s\nVPN_ADDRESS=10.8.0.15/24\nVPN_ROUTES=192.168.0.0/23, 10.1.0.0/16\nVPN_DNS=192.168.1.10" $WGK)" && printf "VPN=WG\nVPN_ROUTES=192.168.0.0/23, 10.1.0.0/16\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=wireguard" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN_ROUTES=192.168.0.0/23 10.1.0.0/16" && printf "VPN=ovpn\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=openvpn"'
ok "VPN: anything else is off" 'printf "VPN=yes\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "VPN=off"'
ok "VPN: a bad server, key, address, route or DNS is refused" '! check x "VPN_SERVER=vpn example" && ! check x "VPN_SERVER=vpn.example.com:0" && ! check x "VPN_SERVER_KEY=abc=" && ! check x "VPN_SERVER_KEY=${WGK%??}B=" && ! check x "VPN_ADDRESS=10.8.0.15" && ! check x "VPN_ADDRESS=10.8.0.15/33" && ! check x "VPN_ROUTES=192.168.0.0" && ! check x "VPN_DNS=dc1"'
ok "VPN: WireGuard without its settings is no error (the address comes per device)" 'check x "VPN=wireguard"'
(
  RUN=/tmp/vpnrun; RES=/tmp/vpnres; OURS='# OpenThinRDP VPN (vpn.sh)'; DOM=example.test; mkdir -p $RUN
  eval "$(sed -n '/^res_write(){/,/^}/p; /^dns_on(){/,/^}/p; /^dns_off(){/,/^}/p' $OTR/vpn.sh)"
  printf 'search lan\nnameserver 192.0.2.1\nnameserver 192.0.2.2\n' > $RES; cp $RES /tmp/vpnres.orig
  dns_on 10.8.0.1 192.0.2.2; cp $RES /tmp/vpnres.on; cp $RUN/resolv.before /tmp/vpnres.before1
  dns_on 10.8.0.1 192.0.2.2; cmp -s $RES /tmp/vpnres.on && cmp -s $RUN/resolv.before /tmp/vpnres.before1 && echo same > /tmp/vpnres.again
  dns_off; cp $RES /tmp/vpnres.off
  printf 'nameserver 192.0.2.1\n' > $RES; dns_on 10.8.0.1; printf 'nameserver 198.51.100.1\n' > $RES; dns_on 10.8.0.1; cp $RES /tmp/vpnres.dhcp; dns_off; cp $RES /tmp/vpnres.dhcpoff
  dns_on; cp $RES /tmp/vpnres.none
)
ok "VPN DNS: the tunnel's first, the earlier ones after (no duplicate), the domain before the local search" '[ "$(grep ^nameserver /tmp/vpnres.on | tr "\n" " ")" = "nameserver 10.8.0.1 nameserver 192.0.2.2 nameserver 192.0.2.1 " ] && grep -qx "search example.test lan" /tmp/vpnres.on && head -1 /tmp/vpnres.on | grep -qx "# OpenThinRDP VPN (vpn.sh)"'
ok "VPN DNS: applied again, nothing changes and the saved file stays the original" '[ -f /tmp/vpnres.again ]'
ok "VPN DNS: the tunnel down, resolv.conf exactly as before" 'cmp -s /tmp/vpnres.off /tmp/vpnres.orig'
ok "VPN DNS: DHCP rewrote it: the new servers after the tunnel's, and back to them at the end" 'grep -qx "nameserver 198.51.100.1" /tmp/vpnres.dhcp && [ "$(grep -m1 ^nameserver /tmp/vpnres.dhcp)" = "nameserver 10.8.0.1" ] && [ "$(cat /tmp/vpnres.dhcpoff)" = "nameserver 198.51.100.1" ]'
ok "VPN DNS: no DNS of the tunnel, resolv.conf untouched" '[ "$(cat /tmp/vpnres.none)" = "nameserver 198.51.100.1" ]'
rm -rf /tmp/vpnrun /tmp/vpnres*
P='client\r\ndev tun\r\nremote vpn.example.com 1194\r\nauth-user-pass\r\n<key>\r\nKEY\r\n</key>\r\n'
ok "VPN profile: one that runs a command is refused, nothing stored" 'printf "${P}up /tmp/x.sh\r\n" | $OTR/vpn.sh profile | grep -q "^ERROR=" && printf "${P}  Script-Security 2\n" | $OTR/vpn.sh profile | grep -q "^ERROR=" && [ ! -e $OTR_ETC/vpn/openvpn.conf ]'
ok "VPN profile: a file that is no client profile is refused" 'echo hello | $OTR/vpn.sh profile | grep -q "^ERROR=not an OpenVPN"'
ok "VPN profile: stored root-only, without the Windows line ends and the UTF-8 mark" 'printf "\xef\xbb\xbf$P" | $OTR/vpn.sh profile | grep -qx OK=profile && [ "$(stat -c %a $OTR_ETC/vpn/openvpn.conf)" = 600 ] && head -1 $OTR_ETC/vpn/openvpn.conf | grep -qx client && ! grep -q $'"'"'\r'"'"' $OTR_ETC/vpn/openvpn.conf'
ok "VPN password: two lines needed, stored root-only without the UTF-8 mark" '! printf "user\n" | $OTR/vpn.sh auth >/dev/null && printf "\xef\xbb\xbfmario\r\npass word\r\n" | $OTR/vpn.sh auth | grep -qx OK=auth && [ "$(head -1 $OTR_ETC/vpn/openvpn.auth)" = mario ] && [ "$(sed -n 2p $OTR_ETC/vpn/openvpn.auth)" = "pass word" ] && [ "$(stat -c %a $OTR_ETC/vpn/openvpn.auth)" = 600 ]'
# 0.4.0: the WireGuard pre-shared key from the manager (vpn.sh psk), post-quantum
WGK=$(head -c 32 /dev/urandom | base64)
ok "VPN WireGuard key: a pre-shared key stored root-only, a wrong one refused, empty takes it away" '( printf "%s\r\n" "$WGK" | $OTR/vpn.sh psk | grep -qx OK=psk && [ "$(cat $OTR_ETC/vpn/wg.psk)" = "$WGK" ] && [ "$(stat -c %a $OTR_ETC/vpn/wg.psk)" = 600 ] && printf "not a key\n" | $OTR/vpn.sh psk | grep -q "^ERROR=" && [ "$(cat $OTR_ETC/vpn/wg.psk)" = "$WGK" ] && printf "\n" | $OTR/vpn.sh psk | grep -qx OK=psk && [ ! -e $OTR_ETC/vpn/wg.psk ] )'
ok "VPN WireGuard key: used in the tunnel when there is one (/dev/null takes it away), and the status says post-quantum or classic" 'grep -q "preshared-key \"\$psk\"" /src/rootfs/opt/openthinrdp/vpn.sh && grep -q "psk=/dev/null" /src/rootfs/opt/openthinrdp/vpn.sh && grep -q "post-quantum (pre-shared key)" /src/rootfs/opt/openthinrdp/vpn.sh'
# 0.4.0: SSH only with a post-quantum key exchange (SSH_PQ_ONLY), off by default, not changed from the kiosk
ok "SSH post-quantum only: off by default, on/off as the schema, a central-only key for the kiosk, the KexAlgorithms line in apply.sh" '[ "$(cfg SSH_PQ_ONLY)" = off ] && printf "SSH_PQ_ONLY=yes\n" > "$T" && [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^SSH_PQ_ONLY=//p")" = on ] && grep -q " SSH SSH_PQ_ONLY " $OTR/save-config.sh && grep -q "cfg SSH_PQ_ONLY)\" = on \] && echo .KexAlgorithms mlkem768x25519-sha256,sntrup761x25519-sha512" /src/rootfs/opt/openthinrdp/apply.sh'
mkdir -p /usr/local/bin; printf '#!/bin/bash\necho "$*" > /tmp/ovpn.args\necho "AUTH: Received control message: AUTH_FAILED"\n' > /usr/local/bin/openvpn; chmod 755 /usr/local/bin/openvpn
echo VPN_ROUTES=192.168.0.0/23 >> $OTR_CONF; : > $OTR_EVENTS
ok "VPN OpenVPN: profile, password, routes and the scripts of vpn.sh on the command line" '$OTR/vpn.sh openvpn-run >/dev/null; grep -q -- "--config $OTR_ETC/vpn/openvpn.conf --auth-user-pass $OTR_ETC/vpn/openvpn.auth --route 192.168.0.0 255.255.254.0" /tmp/ovpn.args && grep -q -- "--auth-retry none" /tmp/ovpn.args && grep -q -- "--up /opt/openthinrdp/vpn.sh openvpn-up" /tmp/ovpn.args'
ok "VPN OpenVPN: a refused password is not tried again at once (account lockout)" '[ -f /run/openthinrdp/vpn/openvpn.authfail ] && grep -q "refused by the server: next try in an hour" $OTR_EVENTS'
ok "VPN OpenVPN: new credentials from the manager clear the wait" 'printf "mario\nnew\n" | $OTR/vpn.sh auth >/dev/null && [ ! -e /run/openthinrdp/vpn/openvpn.authfail ]'
sed -i '/^VPN_ROUTES=/d' $OTR_CONF; rm -rf /usr/local/bin/openvpn /tmp/ovpn.args $OTR_ETC/vpn /run/openthinrdp/vpn
ok "VPN: status off when off; WireGuard without its settings says what is missing" '[ "$($OTR/vpn.sh status)" = off ] && echo VPN=wireguard >> $OTR_CONF && $OTR/vpn.sh apply && $OTR/vpn.sh status | grep -q "VPN_SERVER, VPN_SERVER_KEY and VPN_ADDRESS are needed"'
sed -i '/^VPN=/d' $OTR_CONF; $OTR/vpn.sh apply; rm -rf /run/openthinrdp/vpn

# --- 802.1X on the cable (dot1x.sh) and Wi-Fi Enterprise (lib/eap.sh): validation, the configurations wpa_supplicant
# gets (parsed by the real one), the secrets, the certificate from the manager, the wait before DHCP and its fallback.
# The protocol itself is tested against hostapd and FreeRADIUS in a lab (docs/configuration.md#8021x-and-wi-fi-enterprise);
# here wpa_supplicant, wpa_cli and systemd are stand-ins and the adapter a directory with its carrier.
ok "802.1X: peap, tls (eap-tls) and off, anything else off; Wi-Fi psk, peap, tls, anything else psk" 'printf "DOT1X=PEAP\nWIFI_SECURITY=EAP-TLS\n" > "$T"; P=$($OTR/save-config.sh "$T" --print 2>&1); echo "$P" | grep -qx DOT1X=peap && echo "$P" | grep -qx WIFI_SECURITY=tls && printf "DOT1X=yes\nWIFI_SECURITY=wpa3\n" > "$T" && P=$($OTR/save-config.sh "$T" --print 2>&1) && echo "$P" | grep -qx DOT1X=off && echo "$P" | grep -qx WIFI_SECURITY=psk'
ok "802.1X: identities DOMAIN\\user, user@domain, host/name, a computer account; quotes and ; refused" 'check x "EAP_IDENTITY=EXAMPLE\\thin-1" && check x "EAP_IDENTITY=host/pc1.example.com" && check x "EAP_IDENTITY=PC1\$" && check x "EAP_ANONYMOUS=anonymous@example.com" && ! check x "EAP_IDENTITY=a\"b" && ! check x "EAP_ANONYMOUS=a;b"'
ok "802.1X: the CA is system (also when empty) or a .crt name of the site folder, never a path" 'printf "EAP_CA=\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx EAP_CA=system && check x "EAP_CA=System" && check x "EAP_CA=corp-root.crt" && ! check x "EAP_CA=../corp.crt" && ! check x "EAP_CA=/etc/ssl/corp.crt" && ! check x "EAP_CA=corp.pem"'
ok "802.1X: server names normalized, a bad one refused" 'printf "EAP_SERVER_NAME=nps1.example.com, nps2.example.com;\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "EAP_SERVER_NAME=nps1.example.com nps2.example.com" && ! check x "EAP_SERVER_NAME=nps_1.example.com"'
ok "802.1X: a missing password or certificate is no error (the device reports it)" 'check x "DOT1X=peap" && check x "DOT1X=tls" && check x "$(printf "WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=peap")"'
# A Wi-Fi whose key is lost (TPM cleared, manager never sent it) used to refuse every save for ever: the settings
# dialog and the Wi-Fi page (--heal) now save the rest and leave the Wi-Fi as it is (tests of 0.3.6 below). Set now
# without a key it is still refused.
ok "Wi-Fi set now with no key: refused" '! check x "$(printf "WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=psk")"'
ok "802.1X password: 256 characters at most, printed only as a hash" '! check x "EAP_PASSWORD=$(printf "%0257d" 0)" && printf "EAP_PASSWORD=Pw|with=all \$tuff\n" > "$T" && P=$($OTR/save-config.sh "$T" --print 2>&1) && ! echo "$P" | grep -q "tuff" && echo "$P" | grep -qx "EAP_PASSWORD=$(printf "Pw|with=all \$tuff" | sha256sum | cut -c1-64)"'
# a test CA, a client of it, and the CA in the site folder
X=/tmp/x509; mkdir -p $X /etc/openthinrdp/ca
openssl req -x509 -newkey rsa:2048 -nodes -keyout $X/ca.key -subj "/CN=Test CA" -days 30 -out $X/ca.crt 2>/dev/null
cli(){ openssl req -new -newkey rsa:2048 -nodes -keyout $X/$1.key -subj "/CN=$2" -out $X/$1.csr 2>/dev/null
  openssl x509 -req -in $X/$1.csr -CA $X/ca.crt -CAkey $X/ca.key -CAcreateserial ${3:--days 30} -out $X/$1.crt 2>/dev/null; }
cli client 'host\/thin1.example.test'; cli other 'host\/thin2.example.test'; cli old 'old' '-not_before 20200101000000Z -not_after 20200201000000Z'
openssl pkey -in $X/client.key -aes256 -passout pass:Key-Pw1 -out $X/client-enc.key
openssl pkcs12 -export -inkey $X/client.key -in $X/client.crt -certfile $X/ca.crt -passout pass:Pfx-Pw1 -out $X/client.p12
cp $X/ca.crt /etc/openthinrdp/ca/test-ca.crt
# stand-ins: wpa_supplicant keeps its configuration and says the lines of /tmp/wpa.script; wpa_cli writes what it is
# asked (terminate ends the supplicant); systemctl runs the unit of dot1x.sh in the background
mkdir -p /usr/local/sbin
cat > /usr/local/sbin/wpa_supplicant <<'STUB'
#!/bin/bash
rm -f /tmp/wpa.stop; IF=x
while [ $# -gt 0 ]; do case "$1" in -c) cp "$2" /tmp/wpa.conf ;; -i) IF=$2 ;; esac; shift; done
echo start >> /tmp/wpa.starts
[ -f /tmp/wpa.script ] && while IFS= read -r l; do sleep 0.2; echo "$IF: $l"; done < /tmp/wpa.script
while [ ! -f /tmp/wpa.stop ]; do sleep 0.2; done
STUB
cat > /usr/local/sbin/wpa_cli <<'STUB'
#!/bin/bash
echo "$*" >> /tmp/wpa_cli.log; case "$*" in *terminate*) touch /tmp/wpa.stop ;; esac
STUB
cat > /usr/local/sbin/systemctl <<'STUB'
#!/bin/bash
u=""; for a in "$@"; do case "$a" in openthinrdp-dot1x@*) u=${a#openthinrdp-dot1x@}; u=${u%.service} ;; esac; done
run(){ pgrep -f "dot1x.sh run $u\$" >/dev/null; }
case "$1" in
  is-active) [ -n "$u" ] && run ;;
  start) [ -n "$u" ] && { run || { setsid /opt/openthinrdp/dot1x.sh run "$u" >> /tmp/d1x-run.log 2>&1 < /dev/null & }; } ;;
  stop) [ -n "$u" ] && { pkill -f "dot1x.sh run $u\$"; touch /tmp/wpa.stop; sleep 0.5; } ;;
  list-units) pgrep -af "dot1x.sh run" | awk '{print "openthinrdp-dot1x@" $NF ".service"}' | sort -u ;;
  *) exit 1 ;;
esac
STUB
chmod 755 /usr/local/sbin/wpa_supplicant /usr/local/sbin/wpa_cli /usr/local/sbin/systemctl
export OTR_DOT1X_SYS=/tmp/sys OTR_DOT1X_NOAUTH=2 OTR_DOT1X_WAIT=10 OTR_DOT1X_HOLD=600
mkdir -p /tmp/sys/eth9; echo 1 > /tmp/sys/eth9/carrier
# one scenario: the lines the "switch" makes the supplicant say, dot1x.sh wait as ifupdown runs it, its duration
scen(){ $OTR/dot1x.sh stop eth9; rm -f /tmp/wpa.* /tmp/wpa_cli.log /run/openthinrdp/dot1x/eth9.*; printf '%s\n' "$@" > /tmp/wpa.script
  [ $# = 0 ] && rm -f /tmp/wpa.script; : > $OTR_EVENTS; S0=$(date +%s); $OTR/dot1x.sh wait eth9; WAITED=$(( $(date +%s) - S0 )); }
st(){ cat /run/openthinrdp-dot1x/eth9 2>/dev/null; }
: > $OTR_CONF
printf 'DOT1X=peap\nEAP_IDENTITY=EXAMPLE\\thin\nEAP_ANONYMOUS=anonymous@example.test\nEAP_CA=test-ca.crt\nEAP_SERVER_NAME=nps1.example.test nps2.example.test\nEAP_PASSWORD=Pw "x" \\ y\n' > "$T"
$OTR/save-config.sh "$T" >/dev/null 2>&1
ok "802.1X password: stored root-only, never in the settings" '[ "$(cat $OTR_ETC/dot1x/password)" = "Pw \"x\" \\ y" ] && [ "$(stat -c %a $OTR_ETC/dot1x/password)" = 600 ] && ! grep -q "Pw " $OTR_CONF && grep -qx "EAP_IDENTITY=EXAMPLE\\\\thin" $OTR_CONF'
printf 'EAP_PASSWORD=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "802.1X password: an empty one keeps the saved one" '[ "$(cat $OTR_ETC/dot1x/password)" = "Pw \"x\" \\ y" ]'
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/O=Test/CN=nps1.example.test' hash=00" \
  "CTRL-EVENT-EAP-SUCCESS EAP authentication completed successfully"
ok "802.1X PEAP: DHCP waits for the authentication, state and event" '[ "$(st)" = "authenticated (PEAP, server nps1.example.test)" ] && [ $WAITED -le 3 ] && grep -q "802.1X: authenticated on eth9 (PEAP, server nps1.example.test)" $OTR_EVENTS'
ok "802.1X PEAP: the configuration of the wired supplicant" 'grep -qx "ap_scan=0" /tmp/wpa.conf && grep -qx "	key_mgmt=IEEE8021X" /tmp/wpa.conf && grep -qx "	eap=PEAP" /tmp/wpa.conf && grep -qx "	identity=\"EXAMPLE\\\\thin\"" /tmp/wpa.conf && grep -qx "	anonymous_identity=\"anonymous@example.test\"" /tmp/wpa.conf && grep -qx "	ca_cert=\"/etc/openthinrdp/ca/test-ca.crt\"" /tmp/wpa.conf && grep -qx "	domain_suffix_match=\"nps1.example.test;nps2.example.test\"" /tmp/wpa.conf && grep -qx "	phase2=\"auth=MSCHAPV2\"" /tmp/wpa.conf'
ok "802.1X PEAP: the password as hex, exactly (quotes, backslash, spaces)" '[ "$(sed -n "s/^	password=//p" /tmp/wpa.conf)" = "$(printf "Pw \"x\" \\\\ y" | od -An -v -tx1 | tr -d " \n")" ] && [ "$(stat -c %a /run/openthinrdp/dot1x/eth9.conf)" = 600 ]'
ok "802.1X: the real wpa_supplicant reads the wired configuration (and refuses a broken one)" '! timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.conf 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:" && sed "s/eap=PEAP/eap=PEAPX/" /tmp/wpa.conf > /tmp/wpa.bad && timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.bad 2>&1 | grep -qE "^Line [0-9]+:"'
ok "802.1X: the state readable by all, without secrets" '[ "$(stat -c %a /run/openthinrdp-dot1x/eth9)" = 644 ] && [ "$($OTR/dot1x.sh status)" = "eth9: authenticated (PEAP, server nps1.example.test)" ]'
scen
ok "802.1X: no authenticator, DHCP after the timeout (with EAPOL-Start again meanwhile)" '[ "$(st)" = "no authenticator: DHCP without 802.1X" ] && [ $WAITED -ge 2 ] && [ $WAITED -le 5 ] && grep -q "802.1X: no authenticator on eth9" $OTR_EVENTS && grep -q "reassociate" /tmp/wpa_cli.log'
echo 0 > /tmp/sys/eth9/carrier; scen
ok "802.1X: no cable, ifup is not held (the supplicant authenticates when it comes)" '[ "$(st)" = "no link" ] && [ $WAITED -le 7 ]'
echo 1 > /tmp/sys/eth9/carrier; sleep 1.5
ok "802.1X: the cable plugged in, authenticating again" '[ "$(st)" = authenticating ] || [ "$(st)" = "no authenticator: DHCP without 802.1X" ]'
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "EAP-MSCHAPV2: failure message: 'FAILED' (retry not allowed, error 691)" "CTRL-EVENT-EAP-FAILURE EAP authentication failed"
sleep 2
ok "802.1X PEAP: a refused password stops the supplicant, not tried again for an hour (account lockout)" 'st | grep -q "^failed: password refused by the server: next try at [0-9][0-9]:[0-9][0-9], or as soon as a new password arrives$" && grep -q terminate /tmp/wpa_cli.log && [ -f /run/openthinrdp/dot1x/eth9.hold ] && [ "$(wc -l < /tmp/wpa.starts)" = 1 ] && [ $WAITED -le 3 ]'
$OTR/dot1x.sh stop eth9; S0=$(date +%s); $OTR/dot1x.sh wait eth9; WAITED=$(( $(date +%s) - S0 ))
ok "802.1X PEAP: the adapter restarted meanwhile: still waiting, said at once, nothing sent" 'st | grep -q "^failed: password refused by the server: next try at" && [ $WAITED -le 3 ] && [ "$(wc -l < /tmp/wpa.starts)" = 1 ]'
ok "802.1X: a new password from the manager clears the wait, stored as a secret" 'printf "\xef\xbb\xbfNew-Pw2\r\n" | $OTR/dot1x.sh password | grep -qx OK=password && [ "$(cat $OTR_ETC/dot1x/password)" = New-Pw2 ] && [ ! -f /run/openthinrdp/dot1x/eth9.hold ] && ! echo | $OTR/dot1x.sh password | grep -q OK'
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-TLS-CERT-ERROR reason=9 depth=0 subject='/CN=rogue.example.test' err='Domain suffix mismatch'" "CTRL-EVENT-EAP-FAILURE EAP authentication failed"
ok "802.1X: a server certificate refused is said, the password was not sent (no wait)" '[ "$(st)" = "failed: certificate of the server not accepted: Domain suffix mismatch (/CN=rogue.example.test)" ] && [ ! -f /run/openthinrdp/dot1x/eth9.hold ] && grep -q "802.1X: failed on eth9: certificate of the server not accepted" $OTR_EVENTS'
# the client certificate from the manager
I(){ $OTR/dot1x.sh client; }
ok "802.1X certificate: a key of another certificate, a wrong password, expired, garbage: refused, nothing stored" 'cat $X/client.crt $X/other.key | I | grep -qx "ERROR=the private key does not belong to the certificate" && { echo PASSWORD=nope; cat $X/client.crt $X/client-enc.key; } | I | grep -q "^ERROR=the private key cannot be read" && cat $X/old.crt $X/old.key | I | grep -q "^ERROR=the certificate expired" && echo hello | I | grep -qx "ERROR=no certificate" && { echo PASSWORD=nope; echo "PKCS12=$(base64 -w0 $X/client.p12)"; } | I | grep -q "^ERROR=the PKCS#12 file cannot be opened" && [ ! -e $OTR_ETC/dot1x/client.crt ] && [ ! -e $OTR_ETC/dot1x/client.key ]'
ok "802.1X certificate: PEM with an encrypted key (Windows line ends), stored decrypted as a secret" '{ echo PASSWORD=Key-Pw1; cat $X/client.crt $X/client-enc.key; } | sed "s/\$/\r/" | I | grep -q "^OK=client CN=host/thin1.example.test" && [ "$(stat -c %a $OTR_ETC/dot1x/client.key)" = 600 ] && [ "$(stat -c %a $OTR_ETC/dot1x/client.crt)" = 644 ] && head -1 $OTR_ETC/dot1x/client.key | grep -qx -- "-----BEGIN PRIVATE KEY-----" && grep -q "802.1X: client certificate received from the manager (CN=host/thin1.example.test" $OTR_EVENTS'
ok "802.1X certificate: a PKCS#12 file (.pfx) with its chain" '{ echo PASSWORD=Pfx-Pw1; echo "PKCS12=$(base64 -w0 $X/client.p12)"; } | I | grep -q "^OK=client" && [ "$(grep -c "BEGIN CERTIFICATE" $OTR_ETC/dot1x/client.crt)" = 2 ] && openssl x509 -in $OTR_ETC/dot1x/client.crt -noout -subject | grep -q thin1'
printf 'DOT1X=tls\nEAP_IDENTITY=\nEAP_ANONYMOUS=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
scen "CTRL-EVENT-EAP-STARTED EAP authentication started" "CTRL-EVENT-EAP-SUCCESS EAP authentication completed successfully"
ok "802.1X EAP-TLS: the certificate and key, the identity from the certificate" '[ "$(st)" = "authenticated (EAP-TLS)" ] && grep -qx "	eap=TLS" /tmp/wpa.conf && grep -qx "	identity=\"host/thin1.example.test\"" /tmp/wpa.conf && grep -qx "	client_cert=\"/etc/openthinrdp/dot1x/client.crt\"" /tmp/wpa.conf && grep -qx "	private_key=\"/etc/openthinrdp/dot1x/client.key\"" /tmp/wpa.conf && ! grep -q "password=" /tmp/wpa.conf && ! timeout 3 /usr/sbin/wpa_supplicant -D wired -i lo -c /tmp/wpa.conf 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:"'
mv $OTR_ETC/dot1x/client.crt /tmp/client.crt.save; scen
ok "802.1X EAP-TLS without a certificate: says what is missing, DHCP at once" 'st | grep -q "^incomplete: no client certificate" && [ $WAITED -le 2 ] && grep -q "802.1X: settings incomplete on eth9: no client certificate" $OTR_EVENTS'
mv /tmp/client.crt.save $OTR_ETC/dot1x/client.crt
printf 'EAP_SERVER_NAME=\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "802.1X: without a server name the status warns" '$OTR/dot1x.sh status | grep -q "WARNING: EAP_SERVER_NAME empty"'
printf 'EAP_SERVER_NAME=nps1.example.test\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
# Wi-Fi: the same EAP block, WPA2/WPA3-Enterprise; the personal network as before
W=/etc/wpa_supplicant/openthinrdp-wifi.conf
printf 'WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=tls\nWIFI_COUNTRY=it\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi Enterprise EAP-TLS: WPA2/WPA3 (WPA-EAP and SHA256, PMF when offered), the 802.1X certificate" 'grep -qx "country=IT" $W && grep -qx "	ssid=\"Corp\"" $W && grep -qx "	key_mgmt=WPA-EAP WPA-EAP-SHA256" $W && grep -qx "	ieee80211w=1" $W && grep -qx "	eap=TLS" $W && grep -qx "	private_key=\"/etc/openthinrdp/dot1x/client.key\"" $W && [ "$(stat -c %a $W)" = 600 ]'
printf 'WIFI_SECURITY=peap\nEAP_IDENTITY=EXAMPLE\\thin\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi Enterprise PEAP: the 802.1X password, read by the real wpa_supplicant" 'grep -qx "	eap=PEAP" $W && grep -q "^	password=$(printf New-Pw2 | od -An -v -tx1 | tr -d " \n")$" $W && ! timeout 3 /usr/sbin/wpa_supplicant -D nl80211 -i lo -c $W 2>&1 | grep -qE "Failed to read or parse|^Line [0-9]+:"'
printf 'WIFI_SECURITY=psk\n' > "$T"
# the key is not there any more: it must be given again
ok "Wi-Fi back to a password: the key must be given again" '! check x "$(printf "WIFI=on\nWIFI_SSID=Corp\nWIFI_SECURITY=psk")"'
printf 'WIFI_SECURITY=psk\nWIFI_PSK=password123\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "Wi-Fi personal: the file exactly as before" '[ "$(cat $W)" = "$(printf "ctrl_interface=/run/wpa_supplicant\ncountry=IT\nnetwork={\n\tssid=\"Corp\"\n\tpsk=%s\n\tkey_mgmt=WPA-PSK\n\tieee80211w=1\n}" "$(wpa_passphrase Corp password123 | sed -n "s/^[[:space:]]*psk=//p")")" ]'
# central settings: the password applied once, compared by hash; a Wi-Fi key left there does not loop on enterprise
printf 'EAP_PASSWORD=Central-Eap1\r\nWIFI_SECURITY=peap\r\nWIFI_PSK=password123\r\n' > $OTR_LIB/central-common.conf; : > $OTR_EVENTS
$OTR/central-apply.sh; $OTR/central-apply.sh
ok "802.1X: the central password applied once (hidden in the events), then in line" '[ "$(cat $OTR_ETC/dot1x/password)" = Central-Eap1 ] && [ "$(grep -c "central configuration applied" $OTR_EVENTS)" = 1 ] && grep -q "EAP_PASSWORD(hidden)" $OTR_EVENTS && grep -q "^in line" $OTR_LIB/central-status'
rm -f $OTR_LIB/central-common.conf; : > $OTR_LIB/central-managed
$OTR/report.sh >/dev/null 2>&1
ok "802.1X: the report has the state, never the password or the key" 'grep -q "^DOT1X=eth9: " /run/openthinrdp-status.txt && grep -qx "CFG_DOT1X=tls" /run/openthinrdp-status.txt && ! grep -qE "Central-Eap1|New-Pw2|PRIVATE KEY|$(printf Central-Eap1 | od -An -v -tx1 | tr -d " \n")" /run/openthinrdp-status.txt $OTR_CONF $OTR_EVENTS && ! grep -q "^CFG_EAP_PASSWORD" /run/openthinrdp-status.txt'
printf 'DOT1X=off\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; $OTR/dot1x.sh apply
ok "802.1X off: the supplicants stopped, the status says off" '! pgrep -f "dot1x.sh run" >/dev/null && [ "$($OTR/dot1x.sh status)" = off ] && [ -z "$(ls /run/openthinrdp-dot1x/)" ]'
# the settings screen of the device (kiosk.sh: the spec ui.py shows, and what comes back from it)
(
  kload; otr_lang
  NETV=(dhcp static) NETL=(a b) USBV=(all) USBL=(a) ONV=(on off) ONL=(a b) STV=(full errors off) STL=(a b c) TRV=(auto) TRL=(a) WEBV=(none) WEBL=(a) LNV=(en) LNL=(a)
  WSECV=(psk peap tls) WSECL=(a b c) D1XV=(off peap tls) D1XL=("$L_OFF" "$L_D1X_PEAP" "$L_D1X_TLS")
  h= u= br= brf= dom= lbi= tr=auto thr= off= sbar=off ckey= nm=dhcp ip= mask= gw= d1= d2= ntp= wf=on ws= wp= um=all ur= ul= wb=none wu= ku= kr=
  pon= poff= pdays= share= mu= mp= su=on an=on tz= ln=en kb=de KBV=(us de) KBL=(a b) ean= epw= SETV=(domain workgroup) SETL=(a b) kind=domain rem=off wmac= found="pc1|192.168.1.20" conns= vpn=off tss= VPNV=(off tailscale) VPNL=(a b) bro=chromium BROV=(chromium firefox) BROL=(a b)
  wsec=peap d1x=tls d1xs="eth0: authenticated (EAP-TLS)" eid='EXAMPLE\thin' eca=system esn=nps.example.test
  dres=native dsc=auto mm=auto RESV=(native 1920x1080) RESL=("Native (3840x2160)" 1920x1080) SCV=(auto 100 200) SCL=(a b c) MMV=(auto off) MML=(a b)
  settings_spec > /tmp/spec
  settings_read "$(printf 'DOT1X=peap\nEAP_PASSWORD=p w=x\nEAP_IDENTITY=EX\\u\nWIFI_SECURITY=tls\nEAP_SERVER_NAME=a.example b.example\nDISPLAY_RESOLUTION=1920x1080\nDISPLAY_SCALE=150\nMULTIMON=off\n')"
  echo "$d1x|$epw|$eid|$wsec|$esn|$dres|$dsc|$mm" > /tmp/spec.read
  kind=workgroup; settings_spec > /tmp/spec.wg
  # SESSION_THRESHOLD: no longer on the screen (0.4.3, a session is open when its desktop shows, 0.3.7), never read back
  thr=keep; settings_read "SESSION_THRESHOLD=30"; echo "$thr" > /tmp/spec.thr
)
ok "settings screen: no SESSION_THRESHOLD on it, nor in what the dialog saves (it stays valid in the files)" '! grep -q SESSION_THRESHOLD /tmp/spec /tmp/spec.wg && [ "$(cat /tmp/spec.thr)" = keep ] && ! sed -n "/^settings_dialog(){/,/^}/p" $KSH | grep -q SESSION_THRESHOLD && grep -q "^SESSION_THRESHOLD" $OTR/settings.schema'
ok "settings screen: an 802.1X section with the state, the method, the identity, an empty password field" 'grep -qP "^S\t802.1X$" /tmp/spec && grep -qP "^F\tDOT1X_STATE\tro\t[^\t]+\teth0: authenticated \(EAP-TLS\)\t" /tmp/spec && grep -qP "^F\tDOT1X\tchoice\t[^\t]+\ttls\toff=Off\|peap=PEAP \(user and password\)\|tls=EAP-TLS \(certificate\)\t" /tmp/spec && grep -qP "^F\tEAP_IDENTITY\ttext\tIdentity\tEXAMPLE\\\\thin\t" /tmp/spec && grep -qP "^F\tEAP_PASSWORD\tpassword\t[^\t]+\t\t" /tmp/spec && grep -qP "^F\tWIFI_SECURITY\tchoice\t[^\t]+\tpeap\t" /tmp/spec'
ok "settings screen: the keyboard right after the language, with its value and its list, in both kinds of setup" 'for s in /tmp/spec /tmp/spec.wg; do grep -A1 -P "^F\tLANGUAGE\t" $s | tail -1 | grep -qP "^F\tKEYBOARD\tchoice\t[^\t]+\tde\tus=a\|de=b\t" || echo "no $s"; done | grep -q no; [ $? = 1 ]'
ok "settings screen: what it gives back" '[ "$(cat /tmp/spec.read)" = "peap|p w=x|EX\\u|tls|a.example b.example|1920x1080|150|off" ]'
ok "settings screen: a Screen section with the resolutions, the scale and the monitors, in both kinds of setup" 'grep -qP "^F\tDISPLAY_RESOLUTION\tchoice\t[^\t]+\tnative\tnative=Native \(3840x2160\)\|1920x1080=1920x1080\t" /tmp/spec && grep -qP "^F\tDISPLAY_SCALE\tchoice\t" /tmp/spec && grep -qP "^F\tMULTIMON\tchoice\t" /tmp/spec && grep -qP "^F\tDISPLAY_SCALE\tchoice\t" /tmp/spec.wg'
ok "settings screen in a workgroup: the PC, the password remembered, Wake-on-LAN; no 802.1X, domain or management folder" 'grep -qP "^F\tSETUP\tchoice\t[^\t]+\tworkgroup\t" /tmp/spec.wg && grep -qP "^F\tREMEMBER_PASSWORD\t" /tmp/spec.wg && grep -qP "^F\tWAKE_MAC\t" /tmp/spec.wg && grep -qP "^F\tBROKER\tcombo\t[^\t]+\t[^\t]*\tpc1\|192\.168\.1\.20\t" /tmp/spec.wg && grep -qP "^F\tVPN\tchoice\t" /tmp/spec.wg && ! grep -qP "^F\t(DOT1X|DOMAIN|MGMT_SHARE|BROKER_FALLBACK)\t" /tmp/spec.wg'
printf 'SETUP=Dominio\nWAKE_MAC=AA-BB-CC-DD-EE-FF\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "environment and Wake-on-LAN normalized (dominio = domain, MAC in lower case with colons), a bad MAC refused" '[ "$(cfg SETUP)" = domain ] && [ "$(cfg WAKE_MAC)" = aa:bb:cc:dd:ee:ff ] && printf "WAKE_MAC=zz\n" > "$T" && ! $OTR/save-config.sh "$T" >/dev/null 2>&1'
printf 'CONNECTIONS=pc2 192.168.1.30:3390,laptop\nVPN=Tailscale\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1
ok "other computers and Tailscale saved; a bad computer refused" '[ "$(cfg CONNECTIONS)" = "pc2 192.168.1.30:3390 laptop" ] && [ "$(cfg VPN)" = tailscale ] && printf "CONNECTIONS=bad_name\n" > "$T" && ! $OTR/save-config.sh "$T" >/dev/null 2>&1'
printf 'BROWSER=Firefox-ESR\nWEB_BUTTON=app\nWEB_URL=https://portal.example.test/home\nWEB_ALLOW=https://docs.example.test/\n' > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; bash /src/rootfs/opt/openthinrdp/browser-policy.sh nostart
ok "browser: Firefox ESR chosen, the same rules for every browser (valid JSON, only the sites allowed)" '[ "$(cfg BROWSER)" = firefox ] && for f in /etc/chromium/policies/managed/openthinrdp.json /etc/brave/policies/managed/openthinrdp.json /etc/opt/edge/policies/managed/openthinrdp.json /etc/firefox/policies/policies.json; do python3 -m json.tool "$f" >/dev/null 2>&1 || echo bad; done | grep -q bad; [ $? = 1 ] && grep -q "\"Exceptions\": \[\"https://portal.example.test/\*\", \"https://docs.example.test/\*\"\]" /etc/firefox/policies/policies.json'
ok "browser: Chrome and Edge refused where they do not exist (arm64)" 'printf "BROWSER=edge\n" > "$T"; ! OTR_ARCH=arm64 $OTR/save-config.sh "$T" >/dev/null 2>&1'
sed -i '/^BROWSER=/d; /^WEB_BUTTON=/d; /^WEB_URL=/d; /^WEB_ALLOW=/d' $OTR_CONF; $OTR/browser-policy.sh nostart
sed -i '/^SETUP=/d; /^WAKE_MAC=/d; /^CONNECTIONS=/d; /^VPN=/d' $OTR_CONF
rm -rf /usr/local/sbin/wpa_supplicant /usr/local/sbin/wpa_cli /usr/local/sbin/systemctl /tmp/sys /tmp/wpa.* /tmp/wpa_cli.log /tmp/spec* $X $OTR_ETC/dot1x /etc/openthinrdp/ca
sed -i '/^WIFI/d; /^DOT1X/d; /^EAP_/d' $OTR_CONF; rm -f $W; unset OTR_DOT1X_SYS OTR_DOT1X_NOAUTH OTR_DOT1X_WAIT OTR_DOT1X_HOLD

# --- Kerberos: a server's own name instead of an alias shared by two brokers, or an address
printf '%s\n' '10.9.9.1 broker1.example.test broker1' '10.9.9.2 broker2.example.test broker2' \
  '10.9.9.1 rdbroker.example.test' '10.9.9.2 rdbroker.example.test' >> /etc/hosts
ok "Kerberos: shared alias becomes one broker's own name" '[[ $(krb_host rdbroker.example.test) =~ ^broker[12]\.example\.test$ ]]'
ok "Kerberos: both brokers get picked" 'for i in $(seq 1 40); do krb_host rdbroker.example.test; done | sort -u | [ $(wc -l) = 2 ]'
ok "Kerberos: an address becomes its server's name" '[ "$(krb_host 10.9.9.2)" = broker2.example.test ]'
# names from /etc/hosts only: the DNS of the CI runners (Azure) sometimes gives a name to any private address, and the
# test failed now and then (24/11/2026)
cp /etc/nsswitch.conf /tmp/nsswitch.keep; sed -i 's/^hosts:.*/hosts: files/' /etc/nsswitch.conf
ok "Kerberos: an address with no name stays" '[ "$(krb_host 10.9.9.9)" = 10.9.9.9 ]'
cp /tmp/nsswitch.keep /etc/nsswitch.conf
ok "Kerberos: an unknown name stays" '[ "$(krb_host nowhere.example.test)" = nowhere.example.test ]'

# --- the broker that answered is kept, the desktop told from the welcome screen, the failed attempt in words (09/12/2026)
(
  kload
  usb_reclaim(){ :; }; usb_reset_id(){ :; }; usb_opt(){ :; }; touch_ids(){ :; }; usb_sound_card(){ return 1; }
  sleep(){ :; }; xrandr(){ :; }; sudo(){ :; }; ev(){ echo "$*" >> /tmp/bp.ev; }; frdp
  HASUDP=0 HASCAM=0 NTLMPKG=n KRBPKG=k MTUDP=() FRCAPS=1 CAMID=""
  cp $OTR_CONF /tmp/conf.save; : > /tmp/bp.ev
  printf 'RDP_AUTH=negotiate\n' > $OTR_CONF
  echo "rdbroker.example.test broker2.example.test" > $OTR_KRUN/kiosk.brpin
  for i in 1 2 3 4 5 6 7 8; do connect u p rdbroker.example.test; grep -h "^/v:" /tmp/frdp.args; done | sort -u > /tmp/bp.pinned
  cp $OTR_KRUN/kiosk.srv /tmp/bp.srv
  echo "other.example.test broker2.example.test" > $OTR_KRUN/kiosk.brpin
  for i in $(seq 1 20); do connect u p rdbroker.example.test; grep -h "^/v:" /tmp/frdp.args; done | sort -u > /tmp/bp.free
  rm -f $OTR_KRUN/kiosk.brpin
  # the failed attempt: what the manager reads up to the parenthesis, then the words, without the Kerberos notice
  att=1 U=frank B=rdbroker.example.test d=22 ec=131 LAST_ERR=vm
  echo "rdbroker.example.test broker1.example.test" > $OTR_KRUN/kiosk.srv
  printf '%s\n' '[07:59:00:001] [1:2] [ERROR][com.winpr.sspi.Kerberos] - [kerberos_QueryContextAttributesCommon]: TODO: QueryContextAttributes implement ulAttribute=0x00000456' \
    '[07:59:16:001] [1:2] [ERROR][com.freerdp.core] - [transport_connect]: ERRCONNECT_CONNECT_TRANSPORT_FAILED [0x0002000D]' > $OTR_KRUN/kiosk.log
  attempt_failed > /tmp/bp.vm
  LAST_ERR=broker; attempt_failed > /tmp/bp.broker
  # the desktop: the text input channel in the log, the VM learned, known only on that VM and never through a gateway
  SHELLSEEN=/tmp/bp.seen; rm -f $SHELLSEEN $OTR_KRUN/kiosk.shell
  echo '[x] [DEBUG][com.freerdp.channels.drdynvc.client] - [drdynvc_process_create_request]: process_create_request: ChannelId=9 ChannelName=Microsoft::Windows::RDS::Input' > $OTR_KRUN/kiosk.log
  echo 192.0.2.20:3389 > $OTR_KRUN/kiosk.vm
  { shell_check && echo yes || echo no; shell_known && echo yes || echo no; } > /tmp/bp.welcome
  echo '[x] [DEBUG][com.freerdp.channels.drdynvc.client] - [drdynvc_process_create_request]: no listener for '"'"'TextInput_ServerToClientDVC'"'"'' >> $OTR_KRUN/kiosk.log
  { shell_check && echo yes || echo no; shell_learn; shell_learn; shell_known && echo yes || echo no; } > /tmp/bp.desktop
  echo 192.0.2.21:3389 > $OTR_KRUN/kiosk.vm; { shell_known && echo yes || echo no; } >> /tmp/bp.desktop
  echo 192.0.2.20:3389 > $OTR_KRUN/kiosk.vm; printf 'RDP_GATEWAY=rdg.example.test\n' > $OTR_CONF; { shell_known && echo yes || echo no; } >> /tmp/bp.desktop
  rm -f $OTR_KRUN/kiosk.shell $OTR_KRUN/kiosk.srv $OTR_KRUN/kiosk.log $OTR_KRUN/kiosk.vm
  cp /tmp/conf.save $OTR_CONF
)
ok "the broker that answered before is taken again: the alias no longer picks the other one" '[ "$(cat /tmp/bp.pinned)" = "/v:broker2.example.test" ] && grep -qx "rdbroker.example.test broker2.example.test" /tmp/bp.srv && grep -q "the broker that answered before" /tmp/bp.ev'
ok "a pin for another alias is ignored: both brokers still get picked" '[ "$(wc -l < /tmp/bp.free)" = 2 ]'
ok "FreeRDP logs the dynamic channels it is asked to open (the text input channel tells the desktop)" 'grep -qx "com.freerdp.channels.drdynvc.client:DEBUG" /tmp/frdp.wlog'
ok "failed attempt: the manager still reads user, broker, code and where; vm says the broker answered, never the Kerberos notice" 'grep -qE "^attempt 1 for frank on rdbroker.example.test failed after 22s \(code 131, vm\): the broker broker1.example.test answered, the virtual machine was not ready - ERRCONNECT_CONNECT_TRANSPORT_FAILED" /tmp/bp.vm && grep -qE "^attempt 1 for frank on rdbroker.example.test failed after 22s \(code 131, broker\): ERRCONNECT_" /tmp/bp.broker && ! grep -q QueryContextAttributes /tmp/bp.vm /tmp/bp.broker'
ok "desktop: not ready on the welcome screen, ready with the text input channel; the VM learned once, unknown elsewhere and through a gateway" '[ "$(tr "\n" " " < /tmp/bp.welcome)" = "no no " ] && [ "$(tr "\n" " " < /tmp/bp.desktop)" = "yes yes no no " ] && [ "$(cat /tmp/bp.seen)" = 192.0.2.20:3389 ]'
# --- the keyboard (#269): it follows the language unless set, can be chosen on the device and applies at once
cp $OTR_CONF /tmp/conf.save
kbt(){ printf '%s\n' "$@" > $OTR_CONF; otr_keyboard; }
ok "keyboard: not set it follows the language (it, de, fr, es; others us), set it wins" '[ "$(kbt LANGUAGE=fr)" = fr ] && [ "$(kbt LANGUAGE=it)" = it ] && [ "$(kbt LANGUAGE=nl)" = us ] && [ "$(kbt LANGUAGE=zh)" = us ] && [ "$(kbt LANGUAGE=en)" = us ] && [ "$(kbt LANGUAGE=fr KEYBOARD=ch)" = ch ]'
cp /tmp/conf.save $OTR_CONF
ok "keyboard and language: none fixed by the site file of the downloadable ISO (the language asked at the first start), no layout by the defaults" 'grep -qx "KEYBOARD=" $OTR/defaults.conf && ! grep -q "^KEYBOARD=" /src/image/site.example/site.conf && ! grep -q "^LANGUAGE=" /src/image/site.example/site.conf && grep -qx "LANGUAGE=en" $OTR/defaults.conf'
# block 4b of install.sh on the site file of the downloadable ISO, on one of a site and on one with a broker
cp /etc/openthinrdp/site.conf /tmp/site.keep; KB4=$(mktemp)
{ echo 'log(){ :; }'; sed -n '/^# 4b)/,/^fi$/p' /src/management/publish/install.sh; } > $KB4
kb4(){ printf '%s\n' "$@" > /etc/openthinrdp/site.conf; bash $KB4; grep "KEYBOARD" /etc/openthinrdp/site.conf; }
ISOHEAD='# The downloadable ISO is built with this file as it is: no broker, so every device opens its settings'
ok "update: the KEYBOARD=us of the downloadable ISO's site file goes, a site's own keyboard and a file with a broker stay" '[ "$(kb4 "$ISOHEAD" LANGUAGE=en KEYBOARD=us)" = "#KEYBOARD=us" ] && [ "$(kb4 "# our site" KEYBOARD=us)" = "KEYBOARD=us" ] && [ "$(kb4 "$ISOHEAD" BROKER=rdcb.example.test KEYBOARD=us)" = "KEYBOARD=us" ] && [ "$(kb4 "$ISOHEAD" KEYBOARD=de)" = "KEYBOARD=de" ]'
kl4(){ printf '%s\n' "$@" > /etc/openthinrdp/site.conf; bash $KB4; grep "LANGUAGE" /etc/openthinrdp/site.conf; }
ok "update: the LANGUAGE=en of the downloadable ISO's site file goes too (a new device asks it), a site's own language and a file with a broker stay" '[ "$(kl4 "$ISOHEAD" LANGUAGE=en KEYBOARD=us)" = "#LANGUAGE=en" ] && [ "$(kl4 "$ISOHEAD" LANGUAGE=it)" = "LANGUAGE=it" ] && [ "$(kl4 "# our site" LANGUAGE=en)" = "LANGUAGE=en" ] && [ "$(kl4 "$ISOHEAD" BROKER=rdcb.example.test LANGUAGE=en)" = "LANGUAGE=en" ]'
# 4c: the keyboard a device in use had before the update (KB_BEFORE, read from the old files) is kept when the
# language's would replace it; a keyboard of its own stays, a malformed one is never written
cp $OTR_CONF /tmp/conf.k4c; KC4=$(mktemp); [ -f $OTR_LIB/central-common.conf ] && mv $OTR_LIB/central-common.conf /tmp/cc.k4c
{ echo 'log(){ :; }'; echo '. /opt/openthinrdp/lib/common.sh'; sed -n '/^# 4c)/,/^fi$/p' /src/management/publish/install.sh; } > $KC4
kc4(){ local b=$1; shift; echo "# our site" > /etc/openthinrdp/site.conf; printf '%s\n' "$@" > $OTR_CONF; KB_BEFORE=$b bash $KC4; echo "$(grep "^KEYBOARD=" $OTR_CONF)|$(otr_keyboard)"; }
ok "update: a device in use keeps its keyboard (an Italian one typing with us stays on us), its own choice stays, a new one follows the language" '[ "$(kc4 us LANGUAGE=it BROKER=rdcb.example.test)" = "KEYBOARD=us|us" ] && [ "$(kc4 us LANGUAGE=it KEYBOARD=de BROKER=rdcb.example.test)" = "KEYBOARD=de|de" ] && [ "$(kc4 us LANGUAGE=en BROKER=rdcb.example.test)" = "|us" ] && [ "$(kc4 us)" = "|us" ] && [ "$(kc4 "us;x" LANGUAGE=it BROKER=rdcb.example.test)" = "|it" ] && [ "$(kc4 "" LANGUAGE=it BROKER=rdcb.example.test)" = "|it" ]'
ok "update: the keyboard kept is a line of its own, also after a file without a final line break" '( printf "LANGUAGE=de\nBROKER=rdcb.example.test" > $OTR_CONF; KB_BEFORE=us bash $KC4; [ "$(grep -cx "BROKER=rdcb.example.test" $OTR_CONF)" = 1 ] && [ "$(grep -cx "KEYBOARD=us" $OTR_CONF)" = 1 ] )'
cp /tmp/conf.k4c $OTR_CONF; rm -f $KC4; [ -f /tmp/cc.k4c ] && mv /tmp/cc.k4c $OTR_LIB/central-common.conf
ok "update: the keyboard before the update is read before the new files are copied" '[ "$(grep -n "^KB_BEFORE=\$(cfg KEYBOARD)$" /src/management/publish/install.sh | cut -d: -f1)" -lt "$(grep -n "^cp -a --no-preserve=ownership rootfs/. /$" /src/management/publish/install.sh | cut -d: -f1)" ]'
cp /tmp/site.keep /etc/openthinrdp/site.conf; rm -f $KB4
ok "keyboard: the settings take it empty (it follows the language) or a layout, never a malformed one" 'check x "KEYBOARD=" && check x "KEYBOARD=fr" && ! check x "KEYBOARD=fr;x" && grep -qx "KEYBOARD            kbd? BAD_KEYBOARD" $OTR/settings.schema'
# the keyboard block of apply.sh, run here (apply.sh is a no-op in the tests): /etc/default/keyboard is what the console
# and every keyboard X adds later take (64-xorg-xkb.rules of xserver-xorg-core imports it into the device)
KBD0=$(cat /etc/default/keyboard 2>/dev/null); cp $OTR_CONF /tmp/conf.kb
kba(){ printf '%s\n' "$@" > $OTR_CONF; ( set +u; setupcon(){ :; }; eval "$(sed -n '/^# --- keyboard (console + X/,/^fi$/p' /src/rootfs/opt/openthinrdp/apply.sh)" ); sed -n 's/^XKBLAYOUT="\(.*\)"$/\1/p' /etc/default/keyboard; }
ok "keyboard: apply.sh writes the layout in use for the console and new keyboards (the language's, or the one set)" '[ "$(kba LANGUAGE=fr)" = fr ] && [ "$(kba LANGUAGE=fr KEYBOARD=ch)" = ch ] && [ "$(kba LANGUAGE=nl)" = us ] && [ "$(kba LANGUAGE=de)" = de ]'
if [ -n "$KBD0" ]; then printf '%s\n' "$KBD0" > /etc/default/keyboard; else rm -f /etc/default/keyboard; fi; cp /tmp/conf.kb $OTR_CONF
# the screen of the kiosk (0.4.3): a service, no longer the automatic login on tty1 (#270: Debian's ~/.xinitrc,
# openbox-session and /etc/xdg/openbox/autostart ran with dash, common.sh is bash: sourced by dash it stopped and X
# fell back to us). systemd -> kiosk.sh -> Xorg: no startx, no xinit, no shell of Debian in between, nothing of the
# home folder (no ~/.bash_profile, no ~/.config/openbox/rc.xml) runs at the start; Openbox beside the kiosk
SVC=/src/rootfs/etc/systemd/system/openthinrdp-session.service
ok "screen of the kiosk: a service on tty1 (a PAM session of its own) running kiosk.sh, which starts X; no session.sh" 'grep -qx "User=kiosk" $SVC && grep -qx "PAMName=openthinrdp-session" $SVC && [ -f /src/rootfs/etc/pam.d/openthinrdp-session ] && grep -qx "TTYPath=/dev/tty1" $SVC && grep -qx "Conflicts=getty@tty1.service plymouth-quit.service" $SVC && grep -qx "Restart=always" $SVC && grep -qx "StartLimitIntervalSec=0" $SVC && grep -qx "TimeoutStopSec=10" $SVC && grep -qx "ExecStart=/opt/openthinrdp/kiosk.sh" $SVC && grep -qx "ExecStartPre=-+/usr/bin/plymouth deactivate" $SVC && grep -qx "ExecStartPost=-+/usr/bin/plymouth quit --retain-splash" $SVC && ! grep -qE "^[^#]*(startx|xinit|session\.sh)" $SVC && grep -q "<openbox_config" $OTR/openbox-rc.xml && head -1 $OTR/kiosk.sh | grep -qx "#!/bin/bash" && [ -x /src/rootfs/opt/openthinrdp/kiosk.sh ] && [ ! -e /src/rootfs/opt/openthinrdp/session.sh ] && ! grep -rq "session\.sh" /src/rootfs/etc/systemd /src/rootfs/etc/sudoers.d'
# the X server as kiosk.sh starts it, with a stand-in Xorg: what it is given, the signals it gets as xinit gives them
# (SIGUSR1, SIGTTIN and SIGTTOU ignored, SIGPIPE not), its SIGUSR1 to its parent when it takes connections; one that
# never sends it (a wait of 15 s, then xset), one that ends at once (the kiosk ends with it, systemd starts both again)
XS=$(mktemp -d); mkdir -p $XS/bin; printf '#!/bin/sh\necho "$*" > %s/xset.calls\nexit 0\n' $XS > $XS/bin/xset
printf '#!/bin/bash\necho $$ > %s/pid; printf "%%s\\n" "$@" > %s/args; grep "^SigIgn:" /proc/self/status > %s/sigign\n[ "$XUP" = 1 ] && kill -USR1 $PPID\n[ "$XUP" = die ] && exit 3\nexec sleep 30\n' $XS $XS $XS > $XS/Xorg; chmod +x $XS/Xorg $XS/bin/xset
xst(){ rm -f $XS/args $XS/sigign $XS/xset.calls $XS/res $XS/err; ( kload; XORG=$XS/Xorg; HOME=$XS; XAUTHORITY=$XS/Xauthority; PATH=$XS/bin:$PATH; t=$EPOCHSECONDS
  x_key; x_start 2>$XS/err; x_wait; r=$?; echo "rc=$r s=$(( EPOCHSECONDS - t )) fd=$([ -e /proc/$BASHPID/fd/$XFD ] && echo open || echo closed)" > $XS/res
  kill "$(cat $XS/pid)" 2>/dev/null; command sleep 1; echo "still running" >> $XS/res ); echo "exit=$?" >> $XS/res; }
XUP=1 xst; cp $XS/res $XS/res.up; cp $XS/args $XS/args.up; cp $XS/sigign $XS/sigign.up; [ -e $XS/xset.calls ] && cp $XS/xset.calls $XS/xset.up
ok "X start: the key of X written for any name of the device (FamilyWild, MIT-MAGIC-COOKIE-1 of 16 random bytes), private, ~/.Xauthority on it" 'xauth -f $XS/Xauthority nlist | grep -qxE "ffff 0000 +0001 30 0012 4d49542d4d414749432d434f4f4b49452d31 0010 [0-9a-f]{32}" && [ "$(xauth -f $XS/Xauthority nlist | wc -l)" = 1 ] && [ "$(stat -c %a $XS/Xauthority)" = 600 ] && [ "$XS/.Xauthority" -ef "$XS/Xauthority" ]'
ok "X start: Xorg on vt1 with the key, no TCP, no reset; SIGUSR1, SIGTTIN and SIGTTOU ignored, SIGPIPE not (as xinit starts it)" '[ "$(tr "\n" " " < $XS/args.up)" = ":0 vt1 -keeptty -background none -nolisten tcp -noreset -auth $XS/Xauthority " ] && m=$((16#$(sed "s/^SigIgn:[[:space:]]*//" $XS/sigign.up))) && (( m & (1 << 9) )) && (( m & (1 << 20) )) && (( m & (1 << 21) )) && ! (( m & (1 << 12) ))'
ok "X start: the signal of Xorg ends the wait at once, the end of the pipe is closed after it, no xset asked; Xorg ending ends the kiosk" 'grep -qE "^rc=0 s=[0-2] fd=closed$" $XS/res.up && [ ! -e $XS/xset.up ] && ! grep -q "still running" $XS/res.up && grep -qx "exit=143" $XS/res.up'
XUP=die xst; cp $XS/res $XS/res.die; cp $XS/err $XS/err.die
ok "X start: an Xorg that ends at once ends the kiosk (systemd starts it again), said on stderr" '[ "$(cat $XS/res.die)" = exit=143 ] && grep -q "the X server ended (code 3): the kiosk ends with it" $XS/err.die'
XUP=0 xst; cp $XS/res $XS/res.none
ok "X start: an Xorg that never signals: 15 s, then xset tells when X takes connections" 'grep -qE "^rc=0 s=1[5-7] fd=closed$" $XS/res.none && [ -e $XS/xset.calls ]'
# x_fail: said on stderr each time, in the events once per reason (and boot), then 10 s and the kiosk ends
xf(){ ( kload; XFAIL=$XS/xfail; sleep(){ echo "sleep $*" >> $XS/xf.sleep; }; ev(){ echo "$*" >> $XS/xf.ev; }; x_fail "$1" ) 2>>$XS/xf.err; echo $?; }
ok "X start: a failure in the events once per reason, every time on stderr, 10 s before the kiosk ends" '[ "$(xf "no X server after 2 minutes")$(xf "no X server after 2 minutes")$(xf "the key of X could not be written: /x")" = 111 ] && [ "$(wc -l < $XS/xf.ev)" = 2 ] && [ "$(grep -c "no X server after 2 minutes" $XS/xf.err)" = 2 ] && [ "$(sort -u $XS/xf.sleep)" = "sleep 10" ] && grep -q "kiosk tries again every 10 s (said once)" $XS/xf.ev'
rm -rf $XS
# the key of X is for any name: X no longer waits for the rename of a new device (boot.sh marked it before 0.4.3)
ok "X start: no wait for the name of the device, nothing marks it" '! grep -q "name-ready" $OTR/boot.sh $KSH $SVC'
ok "screen of the kiosk: nothing of the old start left in the image (no automatic login, no files in the home folder, no sh)" '[ ! -e /src/rootfs/etc/skel/.xinitrc ] && [ ! -e /src/rootfs/etc/skel/.bash_profile ] && [ ! -e /src/rootfs/etc/skel/.config/openbox/rc.xml ] && [ ! -e /src/rootfs/etc/xdg/openbox/autostart ] && [ ! -e /src/rootfs/etc/systemd/system/getty@tty1.service.d/autologin.conf ] && grep -q "openthinrdp-session.service" $OTR/lib/units.sh'
ok "screen of the kiosk: the screens run Python without the kiosk's own site folder" '( unset PYTHONNOUSERSITE; kload; [ "$(env | grep "^PYTHONNOUSERSITE=")" = PYTHONNOUSERSITE=1 ] && [ "$DISPLAY" = :0 ] )'
ok "screen of the kiosk: an update enables it, the automatic login no longer at boot, the switch through otr_session_restart" 'grep -q "^\. \$OTR/lib/units.sh; units_set " /src/management/publish/install.sh && grep -q "log \"restarting the X session with the new kiosk\"; sleep 1; otr_session_restart; fi" /src/management/publish/install.sh && ! grep -q "pkill -x Xorg" /src/management/publish/install.sh $OTR/kiosk-after-session.sh && grep -qx "    otr_session_restart" $OTR/kiosk-after-session.sh && grep -qxF "grep -qs '"'"'/opt/openthinrdp/kiosk.sh'"'"' /etc/xdg/openbox/autostart && rm -f /etc/xdg/openbox/autostart" /src/management/publish/install.sh && grep -qx "rm -f /etc/systemd/system/getty@tty1.service.d/autologin.conf" $OTR/boot.sh'
# the units: one list for the image and for an update (lib/units.sh), so what a new version enables or masks reaches
# every device; systemctl faked, what it is asked written down
mkdir -p /tmp/fakesc && printf '#!/bin/sh\necho "$*" >> /tmp/fakesc/log\n' > /tmp/fakesc/systemctl && chmod +x /tmp/fakesc/systemctl
( PATH=/tmp/fakesc:$PATH; . $OTR/lib/units.sh; units_set ); r=$?
ok "units: OpenThinRDP's services and the kiosk's screen on, no login on tty1, no sleep, no e2scrub, Debian's updates never masked" '[ $r = 0 ] && L=/tmp/fakesc/log && grep -q "^enable .*openthinrdp-session.service" $L && grep -q "^enable .*openthinrdp-firmware.timer" $L && grep -qx "disable getty@tty1.service" $L && grep -q "^mask sleep.target .*e2scrub_all.timer" $L && grep -qx "unmask apt-daily.timer apt-daily-upgrade.timer" $L'
ok "units: the image and an update set the same list" 'grep -qxF ". \$OTR/lib/units.sh; units_set" /src/image/lb/hook.chroot && grep -q "^\. \$OTR/lib/units.sh; units_set " /src/management/publish/install.sh'
rm -rf /tmp/fakesc
# otr_session_restart with systemctl, pkill and pgrep stand-ins: the order of what it does
sr(){ ( GA=$1; systemctl(){ echo "systemctl $*" >> /tmp/sr.log; [ "$*" != "-q is-active getty@tty1.service" ] || [ "$GA" = 1 ]; }; pkill(){ echo "pkill $*" >> /tmp/sr.log; }; pgrep(){ return 1; }; : > /tmp/sr.log; otr_session_restart ); cat /tmp/sr.log; }
ok "screen of the kiosk: the first switch after an update stops the automatic login and its X, then starts the service" '[ "$(sr 1 | tr "\n" "|")" = "systemctl -q is-active getty@tty1.service|systemctl stop getty@tty1.service|pkill -x Xorg|systemctl start openthinrdp-session.service|" ] && [ "$(sr 0 | tr "\n" "|")" = "systemctl -q is-active getty@tty1.service|pkill -x Xorg|systemctl start openthinrdp-session.service|" ]'
rm -f /tmp/sr.log
ok "after an update with a session open: a Shut down from the kiosk of before (0.4 or 0.3) is respected, X gone is restarted" 'grep -qF "[ -f \$OTR_KRUN/openthinrdp-poweroff-pending ] || [ -f /tmp/openthinrdp-poweroff-pending ] && exit 0" $OTR/kiosk-after-session.sh && grep -qF "|| ! pgrep -x Xorg >/dev/null; then" $OTR/kiosk-after-session.sh'
# the keyboard of the settings at once when X is up (x_desktop, before anything waits for it): setxkbmap stubbed
kbx(){ printf '%s\n' "$@" > $OTR_CONF; rm -f /tmp/kbx.out; ( kload; setxkbmap(){ [ "$1" = -query ] && return 0; echo "$1" > /tmp/kbx.out; }; openbox_loop(){ :; }; x_desktop; wait ) >/dev/null 2>&1; cat /tmp/kbx.out 2>/dev/null; }
ok "keyboard: X gets the layout in use as soon as it is up, never an empty one (#270)" '[ "$(kbx LANGUAGE=fr)" = fr ] && [ "$(kbx LANGUAGE=it KEYBOARD=ch)" = ch ] && [ "$(kbx LANGUAGE=nl)" = us ] && sed -n "/^main(){/,/^}/p" $KSH | grep -A4 "^  x_wait$" | grep -qx "  x_desktop"'
cp /tmp/conf.kb $OTR_CONF
ok "keyboard: the sign-in screen sets it again when it changes, or when setting it failed before" 'sed -n "/^sign_in_loop(){/,/^}/p" $KSH | grep -qxF "    [ \"\$(otr_keyboard)\" = \"\$KBSET\" ] || kbd_set" && [ "$(grep -c "^ *kbd_set$" $KSH)" = 3 ] && [ "$(grep -c "setxkbmap \"\$KBNOW\"" $KSH)" = 1 ] && sed -n "/^kbd_set(){/,/; }$/p" $KSH | grep -qF "setxkbmap \"\$KBNOW\" 2>/dev/null && KBSET=\$KBNOW"'
# kbd_set of the kiosk with an X that has the layout set (or keeps us, as 0.4.0-0.4.2 did), and the status it gives.
# KBSET only when setxkbmap took it (0.4.3): a layout that failed is tried again at the next sign-in screen
XL=us; setxkbmap(){ [ "$1" = -query ] && { printf 'rules:      evdev\nmodel:      pc105\nlayout:     %s\n' "$XL"; return; }; [ -n "${SXFAIL-}" ] && return 1; XL=$1; }
KXL=$(grep -A1 '^ *echo "KEYBOARD=\$(otr_keyboard)"$' $OTR/report.sh)
cp $OTR_CONF /tmp/conf.kx
ok "keyboard: the kiosk writes the layout X really has after setting it, the status sends the one set and that one" '( kload; printf "LANGUAGE=it\n" > $OTR_CONF && KBSET="" && kbd_set && [ "$KBSET" = it ] && [ "$(cat $OTR_KRUN/kiosk.kbd)" = it ] && chown kiosk $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = "$(printf "KEYBOARD=it\nKEYBOARD_X=it")" ] && XL=us && printf "KEYBOARD=ch\n" > $OTR_CONF && KBSET=it && SXFAIL=1 kbd_set && [ -z "${SXFAIL-}" ] && [ "$KBSET" = it ] && [ "$KBNOW" = ch ] && [ "$(eval "$KXL")" = "$(printf "KEYBOARD=ch\nKEYBOARD_X=us")" ] )'
ok "keyboard: the status takes from the file of the kiosk a layout name only, else no line" 'printf "it;touch /tmp/otr-pwnk\n" > $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = KEYBOARD=ch ] && [ ! -e /tmp/otr-pwnk ] && : > $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = KEYBOARD=ch ] && rm -f $OTR_KRUN/kiosk.kbd && [ "$(eval "$KXL")" = KEYBOARD=ch ]'
unset -f setxkbmap; cp /tmp/conf.kx $OTR_CONF
ok "keyboard: in the settings of both kinds of setup, read back, saved through kbd_saved" '[ "$(grep -c "spec_fld KEYBOARD choice \"\$L_F_KEYBOARD\" \"\$kb\" \"\$(spec_chs KBV KBL)\" \"\$L_H_KEYBOARD\"" $KSH)" = 2 ] && grep -qF "KEYBOARD) kb=\$v ;;" $KSH && sed -n "/^settings_dialog(){/,/^}/p" $KSH | grep -qF "\"KEYBOARD=\$(kbd_saved \"\$kb\" \"\$kb0\" \"\$ln\")\")" && for l in $OTR/lang/*.txt; do grep -q "^F_KEYBOARD = " $l && grep -q "^H_KEYBOARD = " $l || echo "missing $l"; done | grep -q missing; [ $? = 1 ]'
# what the settings save: kbd_saved <shown> <shown at the opening> <language saved>, with the file as it was
ks(){ local c=$1; shift; printf '%s\n' $c > $OTR_CONF; printf '[%s]' "$( ( kload; kbd_saved "$@" ) )"; }
ok "keyboard: the settings save what the field shows; only the language changed never changes the layout" '[ "$(ks LANGUAGE=it it it it)" = "[]" ] && [ "$(ks "LANGUAGE=it KEYBOARD=it" it it it)" = "[it]" ] && [ "$(ks LANGUAGE=it it it en)" = "[it]" ] && [ "$(ks LANGUAGE=en us us it)" = "[us]" ] && [ "$(ks LANGUAGE=en de us en)" = "[de]" ] && [ "$(ks "LANGUAGE=it KEYBOARD=de" it de it)" = "[]" ] && [ "$(ks LANGUAGE=en fr us fr)" = "[]" ]'
cp /tmp/conf.kx $OTR_CONF
# the language and the keyboard of the first start (region_question), run with a screen that keeps what it is given
# and answers as told; save-config.sh run as the kiosk's sudo runs it
cp $OTR_CONF /tmp/conf.rq; cp $OTR_SITE /tmp/site.rq
rq(){ : > $OTR_CONF; printf '%s\n' TITLE=x "${@:2}" > $OTR_SITE; rm -f /tmp/rq.in /tmp/rq.kb /tmp/rq.ev /tmp/rq.next
  ( kload; GREETER=${RQG:-1}; RQ_OUT=$1
    ui(){ echo "$*" > /tmp/rq.args; cat > /tmp/rq.in; [ -z "$RQ_OUT" ] || echo "$RQ_OUT"; }; sudo(){ [ "$1" = -n ] && shift; "$@"; }
    ev(){ echo "$*" >> /tmp/rq.ev; }; setxkbmap(){ [ "$1" = -query ] && return 0; echo "$1" > /tmp/rq.kb; }
    otr_lang; region_question; echo "$L_NEXT" > /tmp/rq.next ) >/dev/null 2>&1; }
ok "first start: the screen gets every language in its own words with its usual keyboard, and the keyboards" 'rq "fr fr" && [ "$(grep -c "^L	" /tmp/rq.in)" = "$(otr_langs | wc -l)" ] && grep -qF "$(printf "L\tit\tItaliano\tit\tLingua e tastiera\t")" /tmp/rq.in && grep -q "	Avanti$" /tmp/rq.in && grep -q "^L	zh	.*	us	语言和键盘	.*	下一步$" /tmp/rq.in && grep -qxF "$(printf "K\tch\tSchweiz / Suisse")" /tmp/rq.in && [ "$(grep -c "^K	" /tmp/rq.in)" = "$(otr_kbds | wc -l)" ] && grep -q "^region --kbd=us$" /tmp/rq.args'
ok "first start: the language chosen is saved and in use at once, its usual keyboard not stored (it keeps following the language)" 'rq "fr fr" && grep -qx "LANGUAGE=fr" $OTR_CONF && ! grep -q "^KEYBOARD=" $OTR_CONF && [ "$(cat /tmp/rq.kb)" = fr ] && [ "$(cat /tmp/rq.next)" = Suivant ] && grep -qx "language and keyboard chosen at the first start: fr fr" /tmp/rq.ev'
ok "first start: another keyboard is stored and set" 'rq "it ch" && grep -qx "LANGUAGE=it" $OTR_CONF && grep -qx "KEYBOARD=ch" $OTR_CONF && [ "$(cat /tmp/rq.kb)" = ch ] && [ "$(cat /tmp/rq.next)" = Avanti ]'
ok "first start: no answer (the screen failed) or an unknown language saves nothing, the keyboard of the settings back" 'rq "" && [ ! -s $OTR_CONF ] && [ "$(cat /tmp/rq.kb)" = us ] && [ ! -f /tmp/rq.ev ] && rq "xx us" && [ ! -s $OTR_CONF ] && rq "fr fr;x" && [ ! -s $OTR_CONF ]'
ok "first start: not asked when the site set the language or a broker, or when a kind of setup is chosen, nor without the screens of ui.py" 'rq "fr fr" LANGUAGE=de && [ ! -f /tmp/rq.in ] && rq "fr fr" BROKER=pc1 && [ ! -f /tmp/rq.in ] && rq "fr fr" SETUP=workgroup && [ ! -f /tmp/rq.in ] && RQG=0 rq "fr fr" && [ ! -f /tmp/rq.in ] && [ ! -s $OTR_CONF ]'
ok "first start: the language asked first, after the update check and before the hardware test and the other questions" 'M=$(sed -n "/^main(){/,/^}/p" $KSH); a=$(echo "$M" | grep -nx "  start_update_check" | cut -d: -f1); b=$(echo "$M" | grep -nx "  region_question" | cut -d: -f1); c=$(echo "$M" | grep -n "selftest_dialog$" | cut -d: -f1); f=$(echo "$M" | grep -nx "  first_start" | cut -d: -f1); [ -n "$a" ] && [ "$b" = $((a + 1)) ] && [ "$c" -gt "$b" ] && [ "$f" -gt "$c" ]'
ok "first start: every language has the texts of the screen; ui.py has it, the field names reused" 'for l in $OTR/lang/*.txt; do for k in REGION_T REGION REGION_TRY NEXT; do grep -q "^$k = ..*$" $l || echo "missing $k in $l"; done; done | grep -q missing; [ $? = 1 ] && grep -q "^if MODE == .region.:" $OTR/ui.py && grep -q "subprocess.run(\[.setxkbmap., k\]" $OTR/ui.py && python3 -m py_compile $OTR/ui.py'
cp /tmp/conf.rq $OTR_CONF; cp /tmp/site.rq $OTR_SITE
ok "code 1 before the desktop on a known VM waits for the VM and signs in again, before the rules of an open session, at most 3 times" 'S=$(sed -n "/^session(){/,/^}/p" $KSH); a=$(echo "$S" | grep -nF "if [ \"\$ec\" = 1 ] && [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! shell_check && shell_known && [ \"\$d\" -ge 20 ] && [ \"\$d\" -lt 300 ] && [ \$noshell -lt 3 ]; then" | cut -d: -f1); b=$(echo "$S" | grep -nF "if [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! {" | cut -d: -f1); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ] && echo "$S" | sed -n "$a,$((a+5))p" | grep -q "vm_wait && { att=\$((att-1)); continue; }" && echo "$S" | grep -qF "rm -f \"\$OTR_KRUN/kiosk.vm\" \"\$OTR_KRUN/kiosk.quality\" \"\$OTR_KRUN/kiosk.desktop\" \"\$OTR_KRUN/kiosk.shell\""'
ok "a desktop that was ready ends the wait for the VM: a drop after it reconnects at once, never as a VM not ready" 'S=$(sed -n "/^session(){/,/^}/p" $KSH); r=$(echo "$S" | grep -nxF "    shell_check && { vmwait=0; vmfails=0; }" | cut -d: -f1); a=$(echo "$S" | grep -nF "if [ \"\$ec\" = 1 ] && [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! shell_check" | cut -d: -f1); [ -n "$r" ] && [ -n "$a" ] && [ "$r" -lt "$a" ]'

ok "the secrets unit never pulls tpm2.target (on Debian it waits 90 s for a TPM a device may not have)" '! grep -q "^Wants=.*tpm2.target" /src/rootfs/etc/systemd/system/openthinrdp-secrets.service && grep -q "acpi/tables/TPM2" $OTR/secrets.sh'
ok "apply.sh unmounts only disks on USB when the USB rules change (an internal SATA disk is sd* too: /boot/efi)" 'grep -A2 "only disks on USB" /src/rootfs/opt/openthinrdp/apply.sh | grep -q "usb_of_block.*|| continue"'
ok "apply.sh unmounts only what usb-mount.sh mounted in /media (a Pi booting from USB: /boot/firmware)" 'grep -A1 "only disks on USB" /src/rootfs/opt/openthinrdp/apply.sh | grep -qF "\$2 ~ \"^/media/\""'
ok "a new device gets its name even when another setting is not valid, and the log says why (#80)" 'grep -qF "if R=\$(\"\$OTR/save-config.sh\" \"\$T\" 2>&1)" /src/rootfs/opt/openthinrdp/boot.sh && grep -qF "hostnamectl set-hostname \"\$N\"" /src/rootfs/opt/openthinrdp/boot.sh && grep -q "settings not valid" /src/rootfs/opt/openthinrdp/boot.sh'
# the fallback really renames: an invalid setting in the device file, save-config.sh refuses, the name is set anyway
ok "save-config.sh refuses a rename while another stored setting is invalid (the case the fallback covers)" 'printf "SESSION_THRESHOLD=200\n" > /etc/openthinrdp/openthinrdp.conf; printf "HOSTNAME=thinclient-3af1d7\n" > "$T"; R=$($OTR/save-config.sh "$T" --print 2>&1); rc=$?; : > /etc/openthinrdp/openthinrdp.conf; [ $rc -ne 0 ] && [ -n "$R" ]'
# --- secrets in the TPM (lib/secrets.sh, secrets.sh). A fake TPM: systemd-creds "seals" with base64 while
# /tmp/faketpm exists (and gives back something else while /tmp/fakebad exists); systemd-analyze has-tpm2 answers
# like a full TPM then, like "partial" (16) otherwise
mkdir -p /usr/local/bin
printf '#!/bin/bash\n[ "$1" = has-tpm2 ] || exit 1\n[ -f /tmp/faketpm ] && exit 0 || exit 16\n' > /usr/local/bin/systemd-analyze
printf '#!/bin/bash\nin="${@: -2:1}"; out="${@: -1}"; [ -f /tmp/faketpm ] || exit 1\ncase "$1" in\n  encrypt) { echo SEALED; base64 -w0 "$in"; } > "$out" ;;\n  decrypt) [ "$(head -1 "$in")" = SEALED ] || exit 1; if [ -f /tmp/fakebad ]; then echo garbage > "$out"; else tail -n +2 "$in" | base64 -d > "$out"; fi ;;\n  *) exit 1 ;;\nesac\n' > /usr/local/bin/systemd-creds
chmod 755 /usr/local/bin/systemd-analyze /usr/local/bin/systemd-creds
. $OTR/lib/secrets.sh
C=$OTR_ETC/smb.cred; R=/run/openthinrdp/secrets
rm -rf $OTR_SEALED /run/openthinrdp; printf 'username=svc\npassword=Secret1\n' > $C; chmod 600 $C; otr_krun   # (the directory of the kiosk is in it)
ok "secrets: without a TPM the plain file stays" '$OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && [ "$(secret_path smb.cred)" = $C ] && [ "$(secret_mode)" = "file (no TPM)" ]'
touch /tmp/faketpm; : > $OTR_EVENTS
ok "secrets: with a TPM the plain file moves into it, its path a link to memory" '$OTR/secrets.sh && [ -L $C ] && [ "$(readlink $C)" = $R/smb.cred ] && grep -qx password=Secret1 $C && [ -s $OTR_SEALED/smb.cred.cred ] && ! grep -q Secret1 $OTR_SEALED/smb.cred.cred && grep -q "secrets moved into the TPM: smb.cred" $OTR_EVENTS'
ok "secrets: read back from memory, root only" '[ "$(secret_path smb.cred)" = $R/smb.cred ] && [ "$(stat -c %a $R/smb.cred)" = 600 ] && [ "$(secret_mode)" = tpm ]'
rm -rf /run/openthinrdp; otr_krun
ok "secrets: at the next start out of the TPM again, through the same path" '$OTR/secrets.sh && grep -qx password=Secret1 $C'
rm -f $C; printf 'username=x\npassword=stray\n' > $C
ok "secrets: a stray plain copy is replaced by the link" '$OTR/secrets.sh && [ -L $C ] && grep -qx password=Secret1 $C'
printf 'username=svc\npassword=Secret2\n' > /tmp/new.cred; secret_store smb.cred /tmp/new.cred
ok "secrets: a new value goes into the TPM, never to the plain file" '[ ! -e /tmp/new.cred ] && [ -L $C ] && grep -qx password=Secret2 $C && ! grep -q Secret2 $OTR_SEALED/smb.cred.cred'
touch /tmp/fakebad; printf 'ctrl_interface=/run/wpa_supplicant\n' > /tmp/w.conf; : > $OTR_EVENTS; secret_store wifi.conf /tmp/w.conf; rm -f /tmp/fakebad
ok "secrets: a TPM that does not give it back correctly leaves the plain file" '[ -f /etc/wpa_supplicant/openthinrdp-wifi.conf ] && [ ! -L /etc/wpa_supplicant/openthinrdp-wifi.conf ] && [ ! -e $OTR_SEALED/wifi.conf.cred ] && grep -q "did not give it back correctly" $OTR_EVENTS'
rm -f /etc/wpa_supplicant/openthinrdp-wifi.conf
mkdir -p /etc/ssh/sshd_config.d; printf 'fake host key\n' > /tmp/hk; secret_store ssh_host_ed25519_key /tmp/hk
ok "secrets: sshd is pointed at the host key in memory before it starts" '$OTR/secrets.sh && grep -qx "HostKey $R/ssh_host_ed25519_key" /etc/ssh/sshd_config.d/00-openthinrdp-hostkeys.conf && [ -s $R/ssh_host_ed25519_key ] && [ ! -e /etc/ssh/ssh_host_ed25519_key ]'
mkdir -p $OTR_ETC/dot1x; printf 'KEY\n' > /tmp/k; secret_store eap-client.key /tmp/k
ok "secrets: the 802.1X key in the TPM keeps its path (the Wi-Fi configuration names it), a link to memory" '[ -L $OTR_ETC/dot1x/client.key ] && [ "$(readlink $OTR_ETC/dot1x/client.key)" = $R/eap-client.key ] && grep -qx KEY $OTR_ETC/dot1x/client.key && ! grep -q KEY $OTR_SEALED/eap-client.key.cred'
rm -rf $OTR_SEALED/eap-client.key.cred $R/eap-client.key $OTR_ETC/dot1x
echo TPM_SECRETS=off >> $OTR_CONF; : > $OTR_EVENTS
ok "secrets: TPM_SECRETS=off puts them back in root-only files" '$OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && grep -qx password=Secret2 $C && [ "$(stat -c %a $C)" = 600 ] && [ -f /etc/ssh/ssh_host_ed25519_key ] && [ ! -e $OTR_SEALED/smb.cred.cred ] && [ ! -e /etc/ssh/sshd_config.d/00-openthinrdp-hostkeys.conf ] && grep -q "back to root-only files" $OTR_EVENTS && [ "$(secret_mode)" = "file (TPM_SECRETS=off)" ]'
ok "secrets: TPM_SECRETS=off moves nothing in" '$OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && [ ! -e $OTR_SEALED/smb.cred.cred ]'
sed -i '/^TPM_SECRETS=/d' $OTR_CONF; rm -f /etc/ssh/ssh_host_ed25519_key
printf '\xef\xbb\xbfTPM_SECRETS = off\r\n' > $OTR_LIB/central-common.conf
ok "secrets: off in the central settings counts before they are applied" '[ "$(secret_setting)" = off ] && $OTR/secrets.sh && [ -f $C ] && [ ! -L $C ] && [ ! -e $OTR_SEALED/smb.cred.cred ]'
printf 'TPM_SECRETS=on\n' > $OTR_LIB/central-host.conf
ok "secrets: on for this device in the central settings wins over the common off" '[ "$(secret_setting)" = on ] && $OTR/secrets.sh && [ -L $C ] && [ -s $OTR_SEALED/smb.cred.cred ]'
rm -f $OTR_LIB/central-common.conf $OTR_LIB/central-host.conf
rm -f /tmp/faketpm; rm -rf /run/openthinrdp; : > $OTR_EVENTS; otr_krun
ok "secrets: a TPM that does not give them back is tried three times at a start, kept for the next starts, given up and reported once at the third (#201)" '$OTR/secrets.sh && [ -f $OTR_SEALED/smb.cred.cred ] && [ "$(cat $OTR_SEALED/smb.cred.fails)" = 1 ] && grep -q "not readable from the TPM at this start: smb.cred" $OTR_EVENTS && ! grep -q "NOT readable" $OTR_EVENTS && $OTR/secrets.sh && [ -f $OTR_SEALED/smb.cred.cred ] && $OTR/secrets.sh && [ -f $OTR_SEALED/smb.cred.cred.unreadable ] && [ ! -f $OTR_SEALED/smb.cred.cred ] && [ ! -e $OTR_SEALED/smb.cred.fails ] && [ ! -e $C ] && grep -q "NOT readable from the TPM: smb.cred" $OTR_EVENTS && $OTR/secrets.sh && [ "$(grep -c "NOT readable" $OTR_EVENTS)" = 1 ]'
rm -rf $OTR_SEALED /run/openthinrdp /usr/local/bin/systemd-analyze /usr/local/bin/systemd-creds /etc/ssh/sshd_config.d/00-openthinrdp-hostkeys.conf; otr_krun

# --- USB devices held until the desktop is up (usb-hold.sh runs as root through sudo from the kiosk)
ok "usb-hold: only VID:PID ids are accepted" '! $OTR/usb-hold.sh hold "abcd:1234" "1-1;reboot" 2>/dev/null && ! $OTR/usb-hold.sh hold ../x 2>/dev/null'
ok "usb-hold: a held entry that is not a hub port is never written" 'mkdir -p /tmp/x-port1; echo 1 > /tmp/x-port1/disable; printf "%s\n" /sys/devices/../../tmp/x-port1 /tmp/x-port1 > /run/openthinrdp-usb-held; $OTR/usb-hold.sh release && [ "$(cat /tmp/x-port1/disable)" = 1 ] && [ ! -e /run/openthinrdp-usb-held ]'
ok "usb-hold: the kiosk may run it through sudo" 'grep -q "/opt/openthinrdp/usb-hold.sh" /etc/sudoers.d/openthinrdp'

# #80: the address of the device comes from the default route when its main adapter has none
. /opt/openthinrdp/lib/netif.sh
RN=$(route_nic)
ok "netif: route_nic names the adapter of the default route" '[ -z "$(ip -4 route show default)" ] || [ -n "$RN" ]'
ok "netif: nic_ipv4 of that adapter is an IPv4 with prefix" '[ -z "$RN" ] || [[ $(nic_ipv4 "$RN") =~ ^[0-9]+(\.[0-9]+){3}/[0-9]+$ ]]'
ok "netif: nic_ipv4 of a missing adapter is empty" '[ -z "$(nic_ipv4 nosuchnic0)" ]'
ok "report: falls back to the route when the main adapter has no address" 'grep -q "IPC=\$(nic_ipv4 \"\$R\")" /opt/openthinrdp/report.sh'

# a FreeRDP that no longer reads: data waits in its socket (kiosk.sh recvq), and what it was doing is kept (hang_report)
: # recvq and hang_report come from lib/common.sh
python3 -c 'import socket,time
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 47123)); s.listen(2)
for i in range(2):
    c,_=s.accept(); c.sendall(b"x" * 60000)
time.sleep(30)' & SRV=$!
sleep 1
python3 -c 'import socket,time; s=socket.create_connection(("127.0.0.1", 47123)); time.sleep(30)' & DEAF=$!
python3 -c 'import socket,time
s=socket.create_connection(("127.0.0.1", 47123))
while s.recv(65536): pass' & READER=$!
sleep 2
ok "watchdog: recvq sees the bytes a process does not read" '[ "$(recvq $DEAF)" -gt 0 ]'
ok "watchdog: recvq is 0 for a process that reads" '[ "$(recvq $READER)" -eq 0 ]'
OTR_LOG=$(mktemp -d); touch $OTR_KRUN/kiosk.log; hang_report $DEAF
ok "watchdog: hang_report keeps its sockets and threads in session-hang.log" 'grep -q "^=== .* FreeRDP $DEAF" $OTR_LOG/session-hang.log && grep -q "unread [1-9]" $OTR_LOG/session-hang.log && grep -q "wchan=" $OTR_LOG/session-hang.log'
kill $SRV $DEAF $READER 2>/dev/null; rm -rf "${OTR_LOG:?}"; OTR_LOG=/var/log/openthinrdp
ok "kiosk: no systemctl is-active on the collected update unit (journal noise every 5 s)" '! grep -q "is-active -q openthinrdp-update" $KSH && grep -q "^updating()" $OTR/lib/common.sh'

# a connection can always be left: Cancel while it connects, a time limit, a stopped FreeRDP, never an empty user
# Cancel on the connecting screen (session_screen, with its screen standing in): the FreeRDP of this attempt killed (a
# child of connect, here a sleep named xfreerdp3), the mark left for session, which goes back to the sign-in (5)
CX=$(mktemp -d); cp /bin/sleep $CX/xfreerdp3
ok "kiosk: Cancel on the connecting screen kills the attempt and goes back to the sign-in" '( kload; rm -f $OTR_KRUN/kiosk.cancel; ui(){ cat > /dev/null; return 30; }; ( $CX/xfreerdp3 30; true ) & xp=$!; command sleep 0.3; t=$EPOCHSECONDS; echo 10 | session_screen; wait $xp; [ $(( EPOCHSECONDS - t )) -lt 5 ] && [ -f $OTR_KRUN/kiosk.cancel ] ); r=$?; rm -f $OTR_KRUN/kiosk.cancel; [ $r = 0 ] && sed -n "/^session(){/,/^}/p" $KSH | grep -qF "if [ -f \"\$OTR_KRUN/kiosk.cancel\" ]; then rm -f" && sed -n "/^sign_in_loop(){/,/^}/p" $KSH | grep -qF "[ \$res -eq 5 ] && break"'
ok "kiosk: without the screens of ui.py the attempt runs without one, nothing is cancelled" '( kload; rm -f $OTR_KRUN/kiosk.cancel; GREETER=0; ( $CX/xfreerdp3 2; true ) & xp=$!; echo 10 | session_screen; wait $xp; [ ! -f $OTR_KRUN/kiosk.cancel ] )'
rm -rf $CX
# ui: GREETER=0 starts nothing, gives UI_NONE (125) and keeps the message for the emergency form; ui.py failing is
# UI_NONE too (an event), its own answers (Cancel 1, a button) pass as they are; never a Cancel made up
ok "ui: no screen = UI_NONE, the message kept for the emergency form; ui.py failing = UI_NONE with an event, its answers as they are" '( kload; ev(){ echo "EV $*" >> /tmp/ui.ev; }; : > /tmp/ui.ev; python3(){ echo RAN >> /tmp/ui.ev; return ${PYRC:-1}; }; GREETER=0; UI_LAST=""; ui message --heading="No network" --text="Check the cable" --timeout=2; [ $? = 125 ] && [ "$UI_LAST" = "No network - Check the cable" ] && ! grep -q RAN /tmp/ui.ev && GREETER=1 && PYRC=125 && { ui message --text=x; [ $? = 125 ]; } && grep -q "EV screen message of ui.py failed (code 125)" /tmp/ui.ev && PYRC=1 && { ui question --text=x; [ $? = 1 ]; } && PYRC=30 && { ui progress; [ $? = 30 ]; } && [ "$(grep -c "^EV" /tmp/ui.ev)" = 1 ] ); r=$?; rm -f /tmp/ui.ev; [ $r = 0 ]'
ok "kiosk: every pgrep and pkill limited to the kiosk account (-u), never another account's processes" '[ -z "$(grep -E "^[^#]*\<(pgrep|pkill)\>" $KSH | grep -v -- "-u \"\?\$UID")" ] && grep -qE "^[^#]*\<pkill\>" $KSH'
ok "ui text helpers: plain drops the Pango tags, markup escapes & < >" '( kload; [ "$(plain "<b>Hello</b> <i>a</i> & b")" = "Hello a & b" ] && [ "$(markup "a & <b>")" = "a &amp; &lt;b&gt;" ] )'
ok "kiosk: no desktop after the time limit, or FreeRDP stopped (state T): killed, said, not retried" 'W=$(sed -n "/^session_watch(){/,/^}/p" $KSH); echo "$W" | grep -qF ": > \"\$OTR_KRUN/kiosk.timeout\"" && echo "$W" | grep -qF ": > \"\$OTR_KRUN/kiosk.stopped\"" && echo "$W" | grep -qF "if [ -n \"\$fp\" ]; then kill -9 \"\$fp\" 2>/dev/null; else pkill -TERM -u \"\$UID\" -P \"\$xp\" 2>/dev/null; fi" && sed -n "/^session(){/,/^}/p" $KSH | grep -q "return 6"'
ok "kiosk: FreeRDP without a console (setsid, stdin /dev/null): it can never wait for an answer on tty1" 'grep -qF "setsid -w stdbuf -oL xfreerdp3 /args-from:fd:3 3< <(printf '"'"'%s'"'"' \"\$v\")" $KSH && grep -qF "< /dev/null > \"\$OTR_KRUN/kiosk.log\" 2>&1" $KSH'
ok "kiosk: the arguments of FreeRDP through a pipe whatever their length (a here-string longer than the pipe is a file in /tmp)" '! grep -q "3<<<" $KSH && ( v=$(head -c 200000 /dev/zero | tr "\0" a); n=$(bash -c "wc -c <&3" 3< <(printf "%s" "$v")); [ "$n" = 200000 ] )'
ok "kiosk: the signature of the sign-in screen written also when a file it looks at is missing (no update offered, no logos)" '( kload; OTR_SITE=/nonexistent/site.conf; form_sig > /dev/null )'
ok "kiosk: a start of the screen forgets a session of the kiosk before it (the watcher would leave the screen alone)" 'sed -n "/^main(){/,/^}/p" $KSH | grep -qF "rm -f \"\$XFAIL\" \"\$INSESSION\""'
ok "kiosk: the FreeRDP lines reach kiosk.log while the session runs (line by line, not in blocks of 4 KB)" 'command -v stdbuf >/dev/null && grep -q "setsid -w stdbuf -oL xfreerdp3" $KSH && { { echo early; sleep 2; echo late; } | stdbuf -oL tr x y > /tmp/lb.on & { echo early; sleep 2; echo late; } | tr x y > /tmp/lb.off & sleep 1; [ "$(cat /tmp/lb.on)" = early ] && [ ! -s /tmp/lb.off ]; }; r=$?; wait; [ $r = 0 ]'
ok "kiosk: an empty user is the default one read again, else the name is asked" 'L=$(sed -n "/^sign_in_loop(){/,/^}/p" $KSH); echo "$L" | grep -qF "[ -z \"\$U\" ] && cfgv U DEFAULT_USER; [ -z \"\$P\" ] && continue" && echo "$L" | grep -q "L_E_NOUSER"'
# what the sign-in screen gives back ("user|password|", the yad form too) and the password remembered (user TAB password):
# a password with | in it, or ending with one, is kept whole (0.4.3: the remembered one lost a | at its end)
ok "kiosk: user and password from the sign-in screen and from the password remembered, | in the password kept" 'L=$(sed -n "/^sign_in_loop(){/,/^}/p" $KSH); s=$(echo "$L" | grep -xF "    U=\${OUT%%|*}; P=\${OUT#*|}; P=\${P%|}"); a=$(echo "$L" | grep -F "OUT=\"\${AUTOL%%\$'"'"'\t'"'"'*}|\${AUTOL#*\$'"'"'\t'"'"'}|\"; rc=10"); [ -n "$s" ] && [ -n "$a" ] && ( ev(){ :; }; OUT="anna|pa|ss|"; eval "$s"; [ "$U/$P" = "anna/pa|ss" ] && AUTOL=$(printf "bruno\tpw|"); eval "${a%%; ev *}"; eval "$s"; [ "$U/$P" = "bruno/pw|" ] && OUT="|x|"; eval "$s"; [ "$U/$P" = "/x" ] )'
# setsid really leaves no console: a program that opens /dev/tty fails at once instead of waiting
ok "setsid: no controlling terminal for the child" '! setsid -w sh -c "exec 3</dev/tty" 2>/dev/null'

# the file of a device gone from the folder: its last settings stay (21/10: a default user and a kiosk lost)
ok "report: no file of this device = its last central settings kept, said once" 'grep -q "central-host.missing" $OTR/report.sh && grep -q "its last settings kept" $OTR/report.sh'

ok "ui: the buttons of a progress screen take no keyboard (an Enter after the password never presses Cancel)" 'grep -q "if A.progress: bt.set_can_focus(False)" $OTR/ui.py'

ok "kiosk: a session disconnected from the manager goes back to the sign-in, never reconnects" 'sed -n "/^session(){/,/^}/p" $KSH | grep -qF "if [ -f \"\$OTR_KRUN/kiosk.disconnect\" ]; then rm -f \"\$OTR_KRUN/kiosk.disconnect\"; ev \"session of \$U disconnected from the manager after \$(duration \$d)\"; return 5; fi"'

# the Wi-Fi page: what iw scan says, read right (strongest first, one line per name, security, hidden names out)
SCAN='BSS 11:22:33:44:55:66(on wlp2s0)
	capability: ESS Privacy ShortSlotTime (0x0411)
	signal: -71.00 dBm
	SSID: Office Work
	RSN:	 * Version: 1
		 * Authentication suites: PSK
BSS 11:22:33:44:55:77(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -52.00 dBm
	SSID: Office Work
	RSN:	 * Version: 1
		 * Authentication suites: PSK
BSS aa:bb:cc:dd:ee:01(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -60.00 dBm
	SSID: Office Corp
	RSN:	 * Version: 1
		 * Authentication suites: IEEE 802.1X
BSS aa:bb:cc:dd:ee:02(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -80.00 dBm
	SSID: Old Router
BSS aa:bb:cc:dd:ee:03(on wlp2s0)
	capability: ESS (0x0401)
	signal: -66.00 dBm
	SSID: Guest
BSS aa:bb:cc:dd:ee:04(on wlp2s0)
	capability: ESS Privacy (0x0411)
	signal: -40.00 dBm
	SSID: 
	RSN:	 * Version: 1'
WS=$(eval "$(sed -n '/^parse_scan(){/,/^}/p' $OTR/wifi.sh)"; printf '%s\n' "$SCAN" | parse_scan)
ok "wifi.sh: scan read right: strongest first, one line per name, psk/eap/open/wep, hidden names out" '[ "$(printf "%s\n" "$WS" | head -1)" = "$(printf "%s\t%s\t%s" -52 psk "Office Work")" ] && [ $(printf "%s\n" "$WS" | grep -c "Office Work") -eq 1 ] && printf "%s\n" "$WS" | grep -q "eap	Office Corp" && printf "%s\n" "$WS" | grep -q "open	Guest" && printf "%s\n" "$WS" | grep -q "wep	Old Router" && [ $(printf "%s\n" "$WS" | grep -c .) -eq 4 ]'
ok "wifi.sh: the kiosk may run it through sudo; a wrong password changes nothing (tried before save-config)" 'grep -q "/opt/openthinrdp/wifi.sh" /etc/sudoers.d/openthinrdp && [ $(grep -n "step test" $OTR/wifi.sh | cut -d: -f1) -lt $(grep -n "save-config.sh\" \"\$f\" --heal 2>&1" $OTR/wifi.sh | cut -d: -f1) ]'
ok "ui.py: compiles, with the Wi-Fi page and the network on the sign-in screen" 'python3 -m py_compile $OTR/ui.py && grep -q "^if MODE == .wifi.:" $OTR/ui.py && grep -q "leave(8)" $OTR/ui.py'
# the time zones of the settings dialog: tz_list() of ui.py run alone (UTC and every zone of tzdata, sorted)
TZN=$(python3 - "$OTR/ui.py" <<'PY'
import ast, os, sys
t = ast.parse(open(sys.argv[1]).read())
f = [n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == 'tz_list'][0]
ns = {}; exec(compile(ast.Module([f], []), sys.argv[1], 'exec'), ns)
z = ns['tz_list']()
need = 300 if os.path.exists('/usr/share/zoneinfo/zone1970.tab') else 1
print('ok' if 'UTC' in z and len(z) >= need and z == sorted(z) else 'bad %d' % len(z))
PY
)
ok "settings dialog: the time zone chosen from the list of tzdata, with a search" '[ "$TZN" = ok ] && grep -q "fld TIMEZONE tz " $KSH && grep -q "elif typ in (.tz., .combo.):" $OTR/ui.py'

# --- anonymous data: full by default, errors only, off; what each sends; nothing reaches PostHog (a local stand-in)
# has_all TEXT EVENT ITEM...: every item is a line "EVENT ITEM" of TEXT; the missing ones are named
has_all(){ local s=$1 e=$2 x m=""; shift 2; for x in "$@"; do printf "%s
" "$s" | grep -qx "$e $x" || m="$m [$x]"; done; [ -z "$m" ] || echo "missing:$m"; [ -z "$m" ]; }
ok "anonymous data: full by default; on is full, no is off, errori is errors (save-config)" '[ "$(cfg ANON_STATS)" = full ] && printf "ANON_STATS=No\n" > "$T" && $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=off" && printf "ANON_STATS=on\n" > "$T" && $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=full" && printf "ANON_STATS=Errori\n" > "$T" && $OTR/save-config.sh "$T" --print 2>/dev/null | grep -qx "ANON_STATS=errors"'
cp $OTR_EVENTS /tmp/events.keep; : > $OTR_EVENTS
SP=$($OTR/stats.sh --print)
AK='version|freerdp|model|cpu|ram_gb|arch|mode|language|first|wifi_adapter|wifi_networks|tpm|managed|setup|target|gateway|vpn|update_from|transport|remember_password|wake_on_lan|bluetooth_paired|network|web|browser|monitors|resolution_class|resolution_setting|scale_setting|usb|live_saved_settings|live_persistence|alongside_windows|sessions|days_used|session_hours|sessions_udp|sessions_tcp|latency_ms|signin_s|signin_broker_s|signin_vm_s|signin_windows_s|start_to_signin_s|problems'
ok "anonymous data, full: one week event with only the listed items, no address, no name of the device; a week with no problem has no error event" '[ -n "$SP" ] && ! printf "%s\n" "$SP" | grep -vE "^otr_week ($AK)=" | grep -q . && printf "%s\n" "$SP" | grep -qx "otr_week problems=0" && printf "%s\n" "$SP" | grep -qx "otr_week sessions=0" && ! printf "%s\n" "$SP" | grep -q "^otr_errors" && ! printf "%s\n" "$SP" | grep -qE "([0-9]{1,3}\.){3}[0-9]{1,3}|([0-9a-f]{2}:){5}[0-9a-f]{2}|$(hostname)"'
ok "anonymous data, errors only: nothing at all in a week with no problem" '[ -z "$(OTR_STATS_ANON=errors $OTR/stats.sh --print)" ] && [ -z "$(OTR_STATS_ANON=off $OTR/stats.sh --print)" ]'
# how the device was used and how fast it was: numbers from its event log, medians
n=$(date '+%Y-%m-%d %H:%M:%S')
{ echo "$n sign-in screen ready 41 s after power on"
  echo "$n sign-in of mario.rossi: 2.0 s (broker 1.0 s, VM 0.5 s, Windows 0.5 s)"
  echo "$n session of mario.rossi opened (broker srv-secret.example)"
  echo "$n session quality of mario.rossi: latency 10.0 ms (max 20.0 ms), 900 kbit/s average (peak 4000 kbit/s), 25 min, over UDP"
  echo "$n sign-in of mario.rossi: 4.0 s (broker 2.0 s, VM 1.0 s, Windows 1.0 s)"
  echo "$n session of mario.rossi opened (broker srv-secret.example)"
  echo "$n session quality of mario.rossi: latency 30.0 ms (max 60.0 ms), 500 kbit/s average (peak 2000 kbit/s), 300 s, over TCP"; } > $OTR_EVENTS
SPU=$($OTR/stats.sh --print)
ok "anonymous data, full: sessions, days, hours, UDP or TCP, latency, sign-in by step and start time; nothing of the messages" 'has_all "$SPU" otr_week sessions=2 days_used=1 session_hours=0.5 sessions_udp=1 sessions_tcp=1 latency_ms=20.0 signin_s=3.0 signin_broker_s=1.5 signin_vm_s=0.8 signin_windows_s=0.8 start_to_signin_s=41 &&! printf "%s\n" "$SPU" | grep -qi "mario\|srv-secret"'
# problems: counted by kind, with the exit code; older than the last send left out; users and servers never leave
{ echo "2000-01-01 00:00:00 software update 0.0.1 FAILED (code 1): old"
  echo "$n watchdog: FreeRDP connected but no longer reading for 60 s (5 bytes waiting), killed (session-hang.log)"
  echo "$n session of mario.rossi DROPPED after 2 min (error 145, code 145): reconnecting - [x]: srv-secret.example"
  echo "$n session of mario.rossi DROPPED after 5 min (network lost, code 147): reconnecting"
  echo "$n attempt 1 for mario.rossi on srv-secret.example failed after 3s (code 131, ERRCONNECT_X): refused"
  echo "$n connection of mario.rossi: no desktop after 150 s, stopped"; } > $OTR_EVENTS
SP=$($OTR/stats.sh --print)
SPE=$(OTR_STATS_ANON=errors $OTR/stats.sh --print)
ok "anonymous data: what went wrong by kind and code, with version and model; nothing of the messages" 'has_all "$SP" otr_errors e_session_frozen=1 e_session_dropped=2 e_connect_failed=1 e_connect_timeout=1 "detail=session-dropped 145" "detail=session-dropped 147" "detail=connect-failed 131" "version=$(cat $OTR/VERSION)" &&printf "%s\n" "$SP" | grep -qx "otr_week problems=4" && ! printf "%s\n" "$SP" | grep -q "update_failed" && ! printf "%s\n" "$SP" | grep -qi "mario\|srv-secret\|ERRCONNECT\|refused"'
ok "anonymous data, errors only: the same error event, and no week event" 'printf "%s\n" "$SPE" | grep -qx "otr_errors e_session_dropped=2" && ! printf "%s\n" "$SPE" | grep -q "^otr_week" && [ "$(printf "%s\n" "$SP" | grep "^otr_errors")" = "$SPE" ]'
# the hardware test: the names of the checks that failed and of the firmware missing, never what a check found
mkdir -p "$OTR_LOG"; cp "$OTR_LOG/selftest.md" /tmp/selftest.keep 2>/dev/null
printf '%s\n' '### Network' '- `FAIL` **IP address**: none on the main card (192.0.2.77 expected)' '- `FAIL` **DNS**: names do not resolve' \
  '- `WARN` **Sound**: no sound card' '- `WARN` **Internet**: GitHub not reachable' \
  '- `WARN` **Missing firmware**: firmware: failed to load iwlwifi-8265-36.ucode (-2);firmware load for i915/kbl_dmc_ver1_04.bin failed with error -2;' > "$OTR_LOG/selftest.md"
SPN=$($OTR/stats.sh --print | grep "^otr_errors")
echo "$n hardware test: 20 OK, 3 warnings, 2 problems" > $OTR_EVENTS
SPH=$($OTR/stats.sh --print | grep "^otr_errors")
ok "anonymous data: the hardware test by the names of its failed checks, sound or graphics missing and the firmware files; no address, nothing when it did not run" 'has_all "$SPH" otr_errors "detail=hardware-test-fail ip-address" "detail=hardware-test-fail dns" "detail=hardware-test-warn sound" "detail=missing-firmware iwlwifi-8265-36.ucode" "detail=missing-firmware i915_kbl_dmc_ver1_04.bin" e_hardware_test_fail=2 &&! printf "%s\n" "$SPH" | grep -qi "192.0.2\|internet\|github" && ! printf "%s\n" "$SPN" | grep -q "hardware-test"'
if [ -f /tmp/selftest.keep ]; then mv /tmp/selftest.keep "$OTR_LOG/selftest.md"; else rm -f "$OTR_LOG/selftest.md"; fi
echo "$n watchdog: FreeRDP received nothing over UDP for 75 s while it sent 40 datagrams, killed: TCP until the device restarts (session-hang.log)" > $OTR_EVENTS
echo "$n power off with a session still open (FreeRDP 123): its threads in session-hang.log, its log in last-session.log" >> $OTR_EVENTS
SP=$($OTR/stats.sh --print | grep "^otr_errors")
ok "anonymous data: a UDP stall and a power off in a session are kinds of their own" 'printf "%s\n" "$SP" | grep -qx "otr_errors e_udp_stalled=1" && printf "%s\n" "$SP" | grep -qx "otr_errors e_switched_off_in_session=1" && ! printf "%s\n" "$SP" | grep -q session_frozen'
# the help to connect (0.3.7, #222): why a computer could not be reached, the check after saving, a sign-in refused and
# a connection that worked after the help, by kind; never the computer or the user
{ echo "$n connection check of 192.0.2.5: rdp-off"
  echo "$n connection help shown (connect): rdp-off"
  echo "$n connection check after saving: name"
  echo "$n sign-in refused for mario.rossi (code 134)"
  echo "$n connected after the connection help (rdp-off)"; } > $OTR_EVENTS
SP=$($OTR/stats.sh --print | grep "^otr_errors")
ok "anonymous data: cannot-connect, setup-check, sign-in-refused and connected-after-help by kind; no computer, no user" 'has_all "$SP" otr_errors e_cannot_connect=1 "detail=cannot-connect rdp-off" e_setup_check=1 "detail=setup-check name" e_sign_in_refused=1 "detail=sign-in-refused 134" e_connected_after_help=1 "detail=connected-after-help rdp-off" && ! printf "%s\n" "$SP" | grep -qi "192.0.2\|mario"'
echo "$n connection check after saving: rdp-answers" > $OTR_EVENTS
ok "anonymous data: the check after saving that finds the computer answering is the good outcome, not a problem" '! $OTR/stats.sh --print | grep -q "setup-check"'
# the first desktop of the device: once, with the minutes from its first start, the attempts that failed and the help
# seen; a device that had a desktop before its version (an update) sends nothing; --print changes nothing
FS=/var/lib/openthinrdp/stats-first-connection; rm -f $FS
t0=$(date -d "$n 7 minutes ago" '+%Y-%m-%d %H:%M:%S')
{ echo "$t0 sign-in screen ready 30 s after power on"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 21s (code 147, broker): x"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 3s (code 141, broker): x"
  echo "$n connection help shown (connect): rdp-off"
  echo "$n session of mario.rossi opened (broker pc-casa)"
  echo "$n attempt 1 for mario.rossi on pc-casa failed after 3s (code 141, broker): later"; } > $OTR_EVENTS
SPF=$($OTR/stats.sh --print | grep "^otr_first")
ok "anonymous data: the first desktop, its minutes, failed attempts before it and the help seen; nothing of the messages" 'has_all "$SPF" otr_first minutes=7 failed_attempts=2 help=rdp-off "version=$(cat $OTR/VERSION)" && ! printf "%s\n" "$SPF" | grep -qi "mario\|pc-casa" && OTR_STATS_ANON=errors $OTR/stats.sh --print | grep -q "^otr_first minutes=7" && ! OTR_STATS_ANON=off $OTR/stats.sh --print | grep -q . && [ ! -f $FS ]'
sed -i "s/^$n session of/2000-01-01 00:00:00 session of/" $OTR_EVENTS
ok "anonymous data: a device whose first desktop came before its version sends no first desktop" '! $OTR/stats.sh --print | grep -q "^otr_first" && [ ! -f $FS ]'
# the network helpers the kiosk reads by the shell (lib/netif.sh, 0.4.3), with ip standing in
nf(){ ip(){ case "$*" in "-4 route show default") [ -z "$RT" ] || echo "$RT" ;; "-4 -o addr show scope global"|"-4 -o addr show dev eth0") [ -z "$AD" ] || echo "$AD" ;; esac; }; }
ok "netif: the address, the gateway (also after proto), the address of an adapter with its prefix" '( nf; RT="default via 10.0.0.1 dev eth0 proto dhcp src 10.0.0.5 metric 100"; AD="2: eth0    inet 10.0.0.5/23 brd 10.0.1.255 scope global dynamic eth0"; [ "$(default_gw)" = 10.0.0.1 ] && [ "$(ipv4)" = 10.0.0.5 ] && [ "$(nic_addr eth0)" = 10.0.0.5/23 ] && [ -z "$(nic_addr "")" ] && RT="default proto static via 10.0.0.9 dev eth0 metric 50" && [ "$(default_gw)" = 10.0.0.9 ] && RT="" && [ -z "$(default_gw)" ] )'
ok "netif: pfx2mask for every prefix, garbage refused" '[ "$(pfx2mask 23)" = 255.255.254.0 ] && [ "$(pfx2mask 0)" = 0.0.0.0 ] && [ "$(pfx2mask 32)" = 255.255.255.255 ] && [ "$(pfx2mask 25)" = 255.255.255.128 ] && [ "$(pfx2mask 8)" = 255.0.0.0 ] && ! pfx2mask 33 && ! pfx2mask x && ! pfx2mask ""'
# a host and a port go to bash as arguments: a $( ) in a name from the settings or from DNS never runs (0.4.3)
ok "netif: tcp_open runs nothing of the host or the port it is given, and tells open from closed" '! tcp_open "\$(touch /tmp/otr-pwnt)" 3389 1 2>/dev/null && ! tcp_open "x;touch /tmp/otr-pwnt" 3389 1 2>/dev/null && ! tcp_open 127.0.0.1 "1;touch /tmp/otr-pwnt" 1 2>/dev/null && [ ! -e /tmp/otr-pwnt ] && ! tcp_open 127.0.0.1 1 1 2>/dev/null && ! grep -nE "bash -c [\"][^\"]*/dev/tcp/\\\$" $KSH $OTR/lib/*.sh'
# why a computer cannot be reached (connect_diag, lib/netif.sh), with the name, the port, ARP and ping simulated
diag(){ ( getent(){ [ "$RES" = 1 ] && echo "10.0.0.7 STREAM pc"; }
  timeout(){ shift; case "$1" in bash) case "$TCP" in ok) return 0 ;; refused) echo "bash: connect: Connection refused" >&2; return 1 ;; *) return 124 ;; esac ;; *) "$@" ;; esac; }
  ip(){ case "$1 $2" in "route get") if [ "$VIA" = 1 ]; then echo "$3 via 10.0.0.1 dev eth0"; else echo "$3 dev eth0 src 10.0.0.2"; fi ;; "neigh show") [ -n "$NEIGH" ] && echo "$3 dev eth0 $NEIGH" ;; esac; }
  ping(){ [ "$PING" = 1 ]; }; sleep(){ :; }
  connect_diag "$1" ); }
ok "connect_diag: a name that does not resolve" '[ "$(RES=0 diag pc-casa)" = name ]'
ok "connect_diag: a name that resolves, with its port, and the port answers" '[ "$(RES=1 TCP=ok diag pc-casa:3390)" = rdp-answers ] && [ "$(TCP=ok diag 10.0.0.5)" = rdp-answers ]'
ok "connect_diag: the port refused at once: a device is there, Remote Desktop is not" '[ "$(TCP=refused diag 10.0.0.5)" = rdp-off ]'
ok "connect_diag: same network, no answer on the port, ARP answered: Remote Desktop off" '[ "$(TCP=drop NEIGH="lladdr 52:54:00:12:34:56 REACHABLE" diag 10.0.0.5)" = rdp-off ]'
ok "connect_diag: same network, nobody answers ARP: off or a wrong address" '[ "$(TCP=drop NEIGH=FAILED diag 10.0.0.5)" = off ] && [ "$(TCP=drop NEIGH= diag 10.0.0.5)" = off ] && [ "$(TCP=drop NEIGH="lladdr 52:54:00:12:34:56 STALE" diag 10.0.0.5)" = off ]'
ok "connect_diag: another network: far, or Remote Desktop off when it answers ping" '[ "$(TCP=drop VIA=1 PING=0 diag 10.9.0.5)" = far ] && [ "$(TCP=drop VIA=1 PING=1 diag 10.9.0.5)" = rdp-off ]'
# a session is open when its desktop appeared, not after SESSION_THRESHOLD seconds (#222)
ok "kiosk: open = the desktop appeared (no threshold), the mark cleared at every attempt, the help to connect offered" 'grep -qF "if [ -f \"\$OTR_KRUN/kiosk.desktop\" ] && ! {" $KSH && ! grep -q "\"\$d\" -ge \"\$thr\"" $KSH && grep -qF "rm -f \"\$OTR_KRUN/kiosk.vm\" \"\$OTR_KRUN/kiosk.quality\" \"\$OTR_KRUN/kiosk.desktop\"" $KSH && grep -q "help_screen \"\$DIAG\"" $KSH'
ok "the QR codes of the help: one per case, each a picture" '( for k in name off rdp-off far rdp-answers password; do [ "$(head -c 4 $OTR/help/qr-$k.png | tail -c 3)" = PNG ] || exit 1; done )'
: > $OTR_EVENTS
# a local server in place of PostHog records what really arrives (one JSON request per send)
SB=$(mktemp -d); rm -f /var/lib/openthinrdp/stats-sent; GU=http://127.0.0.1:18099/batch/
python3 -c '
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = s.rfile.read(int(s.headers.get("Content-Length", 0)))
        open(sys.argv[1], "ab").write(b + b"\n")
        s.send_response(200); s.end_headers(); s.wfile.write(b"{\"status\":\"Ok\"}")
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", 18099), H).serve_forever()' "$SB/sent" & GS=$!
for i in $(seq 20); do python3 -c 'import socket; socket.create_connection(("127.0.0.1", 18099), 1)' 2>/dev/null && break; sleep 0.5; done
sent(){ local n; n=$(grep -c . "$SB/sent" 2>/dev/null); echo "${n:-0}"; }
printf 'ANON_STATS=off\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: off = nothing sent" '[ ! -e "$SB/sent" ] && [ ! -e /var/lib/openthinrdp/stats-sent ]'
: > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: a new device that has not chosen yet (no broker, no choice) sends nothing before the question" '[ ! -e "$SB/sent" ] && [ ! -e /var/lib/openthinrdp/stats-sent ]'
OTR_STATS_ANON=full OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: also with its own setting passed by report.sh, nothing before the question" '[ ! -e "$SB/sent" ]'
printf 'ANON_STATS=full\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh; n1=$(sent); OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: full = one request to PostHog the first time, then not again within the week" '[ "$n1" = 1 ] && [ "$(sent)" = 1 ] && [ -e /var/lib/openthinrdp/stats-sent ]'
ok "anonymous data: the request has the public project key, a random id of its own, no person profile and no place" 'python3 -c "
import json, sys, re
b = json.loads(open(sys.argv[1]).readline())
e = b[\"batch\"][0]; p = e[\"properties\"]
assert b[\"api_key\"].startswith(\"phc_\") and e[\"event\"] == \"otr_week\"
assert re.fullmatch(r\"[0-9a-f-]{36}\", e[\"distinct_id\"])
assert p[\"\$process_person_profile\"] is False and p[\"\$geoip_disable\"] is True and isinstance(p[\"ram_gb\"], int)
" "$SB/sent"'
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; printf 'ANON_STATS=errors\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data, errors only: a week with no problem sends nothing and counts as checked" '[ "$(sent)" = 0 ] && [ -e /var/lib/openthinrdp/stats-sent ]'
# a new device: its first data with its own setting, before the central settings (ANON_STATS=off there) are applied
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; printf 'ANON_STATS=off\n' > $OTR_CONF; OTR_STATS_ANON=full OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: a new device sends its first data with its own setting, before the central off arrives" '[ "$(sent)" = 1 ]'
rm -f /var/lib/openthinrdp/stats-sent; : > "$SB/sent"; OTR_STATS_ANON=off OTR_STATS_URL=$GU $OTR/stats.sh; : > $OTR_CONF
ra=$(grep -n '|| stats_start "$(cfg ANON_STATS)"' $OTR/report.sh | cut -d: -f1); rb=$(grep -n 'central-apply.sh"$' $OTR/report.sh | cut -d: -f1)
ok "report.sh: a new device (no data sent, no central settings taken) sends before the central settings; off on the device = nothing" '[ ! -s "$SB/sent" ] && [ -n "$ra" ] && [ -n "$rb" ] && [ "$ra" -lt "$rb" ]'
ok "report.sh: the anonymous data in a unit of their own (systemd-run): the oneshot service stops what it leaves in the background" 'grep -qF "systemd-run --no-block --quiet --collect" $OTR/report.sh && [ $(grep -c "stats_start" $OTR/report.sh) -eq 3 ]'
kill $GS 2>/dev/null; wait $GS 2>/dev/null; rm -f /var/lib/openthinrdp/stats-sent; printf 'ANON_STATS=full\n' > $OTR_CONF; OTR_STATS_URL=$GU $OTR/stats.sh; : > $OTR_CONF
ok "anonymous data: no answer = not marked as sent, tried again at the next report" '[ ! -e /var/lib/openthinrdp/stats-sent ]'
ok "no client script calls curl (not in the image)" '! grep -nE "^[^#]*\bcurl " $OTR/*.sh $OTR/lib/*.sh'
ok "kiosk: a new device is asked about the anonymous data once (full ready), and the session quality says UDP or TCP" 'grep -qF "if ! anon_decided && [ \"\$GREETER\" = 1 ]; then" $KSH && grep -qF -- "--primary=31 --default=31" $KSH && grep -qF ", over \$([ \"\${q[7]:-0}\" = 1 ] && echo UDP || echo TCP)" $KSH && grep -qF "sign-in screen ready" $KSH'
# the two questions of the first start with the answers given; a screen that could not open (UI_NONE) saves nothing
# (0.4.3: it was saved as "without a domain" and as full anonymous data), and without the screens nothing is asked
fs(){ cp $OTR_CONF /tmp/fs.conf; cp $OTR_SITE /tmp/fs.site; : > $OTR_CONF; : > $OTR_SITE; rm -f /tmp/fs.saved /tmp/fs.asked; ( kload; GREETER=$1; shift; FSR=("$@")
  ui(){ echo asked >> /tmp/fs.asked; local r=${FSR[0]}; FSR=("${FSR[@]:1}"); return $r; }; save_keys(){ echo "$*" >> /tmp/fs.saved; }
  settings_dialog(){ :; }; host_read(){ HOSTN=tc-1; }; ev(){ :; }; first_start ) >/dev/null 2>&1; cp /tmp/fs.conf $OTR_CONF; cp /tmp/fs.site $OTR_SITE
  echo "$(cat /tmp/fs.asked 2>/dev/null | wc -l)|$(paste -sd" " /tmp/fs.saved 2>/dev/null)"; }
ok "first start: the kind of setup and the anonymous data saved as answered, nothing when no screen opened or without the screens" '[ "$(fs 1 22 32)" = "2|SETUP=domain ANON_STATS=errors" ] && [ "$(fs 1 21 31)" = "2|SETUP=workgroup ANON_STATS=full" ] && [ "$(fs 1 125 125)" = "2|" ] && [ "$(fs 0)" = "0|" ]'
rm -rf "$SB" /var/lib/openthinrdp/stats-sent; mv /tmp/events.keep $OTR_EVENTS
# at shutdown (openthinrdp-keep-log.service): the FreeRDP log kept, a FreeRDP still running said and its threads kept
: > $OTR_EVENTS; rm -f $OTR_KRUN/kiosk.log.prev; cp /bin/sleep /tmp/xfreerdp3; /tmp/xfreerdp3 30 & XF=$!; echo "session log line" > $OTR_KRUN/kiosk.log
$OTR/keep-session-log.sh
ok "at shutdown: the FreeRDP log kept as last-session.log; a session still open is said, its threads kept" 'grep -q "session log line" /var/log/openthinrdp/last-session.log && grep -q "power off with a session still open (FreeRDP $XF)" $OTR_EVENTS && grep -q "^=== .* FreeRDP $XF" /var/log/openthinrdp/session-hang.log'
kill $XF 2>/dev/null; rm -f /tmp/xfreerdp3 $OTR_KRUN/kiosk.log $OTR_KRUN/kiosk.log.prev; : > $OTR_EVENTS; $OTR/keep-session-log.sh
ok "at shutdown with no session since the start: the last kept log stays, nothing said" 'grep -q "session log line" /var/log/openthinrdp/last-session.log && ! grep -q "power off" $OTR_EVENTS && grep -q "openthinrdp-keep-log.service" /src/management/publish/install.sh'
rm -f /var/log/openthinrdp/last-session.log; mv /tmp/events.keep $OTR_EVENTS


# --- diagnostics (diag-bundle.sh): one file for the administrator, without the secrets; asked by the manager
printf 'WIFI_PSK=supersecretpsk\nEAP_PASSWORD=hunter2pw\nSETTINGS_PIN_SHA256=abcabc\nDEFAULT_USER=mario\n' >> $OTR_CONF; echo "$(date '+%F %T') an event" >> $OTR_EVENTS
rm -rf $OTR_LIB/diag /tmp/db; DB=$($OTR/diag-bundle.sh requested); mkdir -p /tmp/db; tar -xzf "$DB" -C /tmp/db 2>/dev/null
ok "diagnostics: one file with summary, events, journal and settings; passwords, keys and PIN removed, names kept" '[ -f /tmp/db/summary.txt ] && grep -q "an event" /tmp/db/events.log && [ -f /tmp/db/journal-this-start.txt ] && grep -qx "WIFI_PSK=(removed)" /tmp/db/settings.txt && grep -qx "EAP_PASSWORD=(removed)" /tmp/db/settings.txt && grep -qx "SETTINGS_PIN_SHA256=(removed)" /tmp/db/settings.txt && ! grep -rqE "supersecretpsk|hunter2pw|abcabc" /tmp/db && grep -qx "DEFAULT_USER=mario" /tmp/db/settings.txt && [ "$(stat -c %a "$DB")" = 600 ]'
$OTR/diag-bundle.sh watchdog >/dev/null; $OTR/diag-bundle.sh watchdog >/dev/null
ok "diagnostics: an automatic one (a frozen session) at most once an hour" '[ $(ls $OTR_LIB/diag/*-watchdog.tar.gz | wc -l) -eq 1 ] && grep -q "diagnostics collected (watchdog)" $OTR_EVENTS'
ok "diagnostics: asked by the manager (diag\<hostname>.request), sent to diag\ of the folder; automatic after a watchdog and at a power off in a session" 'grep -q "MNT/diag/\$H.request\" -nt \"\$OTR_LIB/diag-request-done\"" $OTR/report.sh && grep -q "cp \"\$f\" \"\$MNT/diag/\"" $OTR/report.sh && grep -q "diag-bundle.sh\" watchdog" $OTR/lib/common.sh && grep -q "diag-bundle.sh\" power-off" $OTR/keep-session-log.sh && grep -q "/opt/openthinrdp/diag-bundle.sh" /etc/sudoers.d/openthinrdp'
sed -i '/^WIFI_PSK=supersecretpsk/d; /^EAP_PASSWORD=hunter2pw/d; /^SETTINGS_PIN_SHA256=abcabc/d; /^DEFAULT_USER=mario/d' $OTR_CONF; rm -rf $OTR_LIB/diag /tmp/db


# --- 0.2.23: the scheduled jobs of the manager (schedule.sh, section 2), run by the device with the manager closed
S=/tmp/sched; rm -rf $S; mkdir -p $S/bin; cp /src/rootfs/opt/openthinrdp/schedule.sh $S/schedule.sh
# systemctl: what it was asked; is-active = nothing running (no update to wait for)
printf '#!/bin/bash\ncase "$1" in is-active) exit 3 ;; esac\necho "$*" >> /tmp/sched/systemctl.log\n' > $S/bin/systemctl; chmod +x $S/bin/systemctl
# a remote session as the kiosk starts it since 0.4.3: a process called xfreerdp3 with only /args-from:fd:3 on its
# command line, its user in kiosk.user (lib/kiosk-rdp.sh connect). Before 0.4.4 these tests used /u:alice, the form of
# 0.4.2 and earlier: they passed while the devices no longer saw any session (manager #12)
printf '#!/bin/bash\nsleep 300\n' > $S/xfreerdp3; chmod +x $S/xfreerdp3
sess_on(){ echo alice > $OTR_KRUN/kiosk.user; $S/xfreerdp3 /args-from:fd:3 & XP=$!; sleep 0.3; }
sess_off(){ pkill -P $XP; kill $XP 2>/dev/null; wait $XP 2>/dev/null; rm -f $OTR_KRUN/kiosk.user; }
ME=$(hostname); PAST=$(date -d '-1 min' '+%Y-%m-%d %H:%M'); PASTHM=$(date -d '-1 min' '+%H:%M'); JF=$OTR_LIB/jobs.conf
sched(){ rm -f $S/systemctl.log; PATH=$S/bin:$PATH bash $S/schedule.sh >/dev/null 2>&1; }
$S/xfreerdp3 --version & XP=$!; sleep 0.3
ok "session: an xfreerdp3 without /args-from (FreeRDP asked its version, its options) is no session" '! otr_session >/dev/null'
kill $XP 2>/dev/null; wait $XP 2>/dev/null
sess_on
ok "session: FreeRDP started by the kiosk is a session, its user from kiosk.user" '[ "$(otr_session)" = alice ]'
printf 'al\033]0;x\007ice\nsecond\n' > $OTR_KRUN/kiosk.user
ok "session: the user read as data: one line, no control characters" '[ "$(otr_session)" = "al]0;xice" ]'
rm -f $OTR_KRUN/kiosk.user
ok "session: a session whose user the kiosk did not say (started by the kiosk of before an update) is still one" 'otr_session >/dev/null && [ -z "$(otr_session)" ]'
echo alice > $OTR_KRUN/kiosk.user; $OTR/report.sh >/dev/null 2>&1
ok "report: a session open is in the status with its user, and the transport in use (manager #12)" 'grep -qx "SESSION=active (alice)" /run/openthinrdp-status.txt && grep -q "^TRANSPORT=.*(in use: tcp" /run/openthinrdp-status.txt'
sess_off; $OTR/report.sh >/dev/null 2>&1
ok "report: no session, SESSION=none" 'grep -qx "SESSION=none" /run/openthinrdp-status.txt && grep -q "^TRANSPORT=.*(in use: no session" /run/openthinrdp-status.txt'
ok "session: one check for the report and the schedule, nothing looks for /u: on the command line of FreeRDP any more" 'grep -qF "SU=\$(otr_session) && INS=1" $OTR/report.sh && grep -qxF "in_session(){ otr_session >/dev/null; }" $S/schedule.sh && ! grep -rnE "\^/u:|#\^/u:#" $OTR --include=*.sh'
rm -f $OTR_LIB/jobs-state $OTR_LIB/jobs-last; : > $OTR_EVENTS
printf '#@j1 Riavvio\nj1|%s|once||restart|*|0|\nj2|%s|once||poweroff|other-device|0|\n' "$PAST" "$PAST" > $JF; sched
ok "jobs: a restart for all runs at its time (after the 60 s warning, nobody there to see it); one for another device does not" 'grep -qx "reboot" $S/systemctl.log && ! grep -q poweroff $S/systemctl.log && grep -q "^j1=done@" $OTR_LIB/jobs-last && grep -q "job j1 (restart): done" $OTR_EVENTS'
sched
ok "jobs: a job done is not done again" '[ ! -s $S/systemctl.log ]'
sess_on
printf 'j3|%s|daily||restart|%s|0|\n' "$PASTHM" "$ME" > $JF; sched
ok "jobs: with a remote session open a restart waits for it to end, said in the report" '[ ! -s $S/systemctl.log ] && grep -q "^j3=waiting@" $OTR_LIB/jobs-last && grep -q "job j3 (restart): waiting, remote session open" $OTR_EVENTS'
printf 'j4|%s|daily||restart|%s|1|\n' "$PASTHM" "$ME" > $JF; sched
ok "jobs: forced, a restart goes also with a session open (after the warning the user can cancel)" 'grep -qx "reboot" $S/systemctl.log && grep -q "^j4=done@" $OTR_LIB/jobs-last'
sess_off
printf 'j3|%s|daily||restart|%s|0|\n' "$PASTHM" "$ME" > $JF; sched
ok "jobs: the session ended, the restart that waited runs" 'grep -qx "reboot" $S/systemctl.log && grep -q "^j3=done@" $OTR_LIB/jobs-last'
echo shop > $OTR_LIB/central-group-name
printf 'j5|%s|weekly|%s|update|g:SHOP|0|\nj6|%s|weekly|%s|poweroff|g:shop|0|\n' "$PASTHM" "$(date -d '-1 min' +%u)" "$PASTHM" "$(date -d '+1 day' +%u)" > $JF; sched
ok "jobs: a group by its name (any case), on its days only; an update job asks now, past the window and the 3 hours; the results of jobs gone from the file dropped" 'grep -q "start --no-block openthinrdp-report.service" $S/systemctl.log && ! grep -q poweroff $S/systemctl.log && [ -f /run/openthinrdp-update-now ] && grep -q "^j5=done@" $OTR_LIB/jobs-last && ! grep -q "^j[34]=" $OTR_LIB/jobs-last'
rm -f $OTR_LIB/central-group-name /run/openthinrdp-update-now
printf 'j7|%s|once||restart|*|0|\n' "$(date -d '-4 hours' '+%Y-%m-%d %H:%M')" > $JF; sched
ok "jobs: past the 3 hours a job that never started is not run" '[ ! -s $S/systemctl.log ] && ! grep -q "^j7=" $OTR_LIB/jobs-last'
printf 'bad;id|%s|once||restart|*|0|\nj8|%s|once||format-disk|*|0|\n' "$PAST" "$PAST" > $JF; sched
ok "jobs: a line with a wrong name or an action it does not know is ignored" '[ ! -s $S/systemctl.log ] || { cat $S/systemctl.log; false; }'
rm -f $JF $OTR_LIB/jobs-state $OTR_LIB/jobs-last
# --- 0.3.4: switched on outside the hours (#194), schedule.sh section 3. The time since the start, the screen and the
# answer to the warning are fakes: /tmp/sched/uptime, xorg (0 = running), askrc (1 = Cancel, 70 = no answer)
sed -i 's|/proc/uptime|/tmp/sched/uptime|g; s|touch \$BF; sleep 10$|touch $BF|' $S/schedule.sh
printf '#!/bin/bash\n[ "$1 $2" = "-x Xorg" ] && exit "$(cat /tmp/sched/xorg)"; exec /usr/bin/pgrep "$@"\n' > $S/bin/pgrep
printf '#!/bin/bash\n[ "$1" = kiosk ] && exit 0; exec /usr/bin/id "$@"\n' > $S/bin/id
printf '#!/bin/bash\necho "$*" >> /tmp/sched/ask.log; exit "$(cat /tmp/sched/askrc)"\n' > $S/bin/runuser; chmod +x $S/bin/*
hm(){ date -d "$1" +%H:%M; }
# $1 $2 = POWER_ON_TIME POWER_OFF_TIME, $3 = seconds since the start, $4 = screen (0 = on), $5 = answer
back(){ sed -i '/^POWER_\(ON\|OFF\)_TIME=/d' $OTR_CONF; printf 'POWER_ON_TIME=%s\nPOWER_OFF_TIME=%s\n' "$1" "$2" >> $OTR_CONF
  echo "$3.00 1.00" > $S/uptime; echo "$4" > $S/xorg; echo "${5:-70}" > $S/askrc; rm -f /run/openthinrdp-schedule-boot $S/ask.log; : > $OTR_EVENTS; sched; }
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 0
ok "outside the hours: a device started 2 minutes ago outside its hours warns (with Cancel) and switches off, the alarm set before" 'grep -qx poweroff $S/systemctl.log && grep -q "Cancel:1" $S/ask.log && grep -q "switched on outside the hours (.*): switched off, on again" $OTR_EVENTS && [ -f /run/openthinrdp-schedule-boot ]'
rm -f $S/ask.log; sched
ok "outside the hours: once per start" '[ ! -s $S/systemctl.log ] && [ ! -s $S/ask.log ]'
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 0 1
ok "outside the hours: Cancel keeps it on (switched on by hand)" '! grep -q poweroff $S/systemctl.log 2>/dev/null && grep -q "kept on by the user" $OTR_EVENTS'
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 1
ok "outside the hours: no screen yet, it waits for it (nothing done, asked again at the next minute)" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -f /run/openthinrdp-schedule-boot ]'
back "$(hm '+2 hours')" "$(hm '+3 hours')" 1000 0
ok "outside the hours: not after 15 minutes from the start" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -s $S/ask.log ] && [ -f /run/openthinrdp-schedule-boot ]'
back "$(hm '-1 hour')" "$(hm '+1 hour')" 120 0
ok "outside the hours: started inside its hours, nothing" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -s $S/ask.log ]'
back "$(hm '-3 hours')" "$(hm '-6 minutes')" 600 0
ok "outside the hours: started inside the hours and still on after them, section 3 leaves it to the scheduled power off" '! grep -q poweroff $S/systemctl.log 2>/dev/null && [ ! -s $S/ask.log ]'
back "$(hm '+2 hours')" "$(hm '+2 hours')" 120 0
ok "outside the hours: the same time to switch on and off, nothing" '! grep -q poweroff $S/systemctl.log 2>/dev/null'
sess_on
back "$(hm '+2 hours')" "$(hm '+3 hours')" 120 0
ok "outside the hours: a remote session open, it stays on" '! grep -q poweroff $S/systemctl.log 2>/dev/null && grep -q "a session is open, it stays on" $OTR_EVENTS'
sess_off
ok "outside the hours: the hours over midnight (on 22:00, off 06:00)" '( ON=22:00; OFFT=06:00; DAYS=1234567; eval "$(sed -n "/^in_hours(){/,/; fi; }$/p" $S/schedule.sh)"; in_hours $(date -d "today 23:00" +%s) && in_hours $(date -d "today 05:59" +%s) && ! in_hours $(date -d "today 06:00" +%s) && ! in_hours $(date -d "today 12:00" +%s) && DAYS=1 && in_hours $(date -d "next monday 23:00" +%s) && in_hours $(date -d "next tuesday 03:00" +%s) && ! in_hours $(date -d "next tuesday 23:00" +%s) )'
ok "outside the hours: the question at the top as high as its text (the width of a wrapped text is its minimum too)" 'grep -q "def fixed(l, text, chars): l.set_width_chars(min(chars, max(len(s) for s in text.split(" $OTR/ui.py && grep -q "tx = fixed(label(TX" $OTR/ui.py'
sed -i '/^POWER_\(ON\|OFF\)_TIME=/d' $OTR_CONF; rm -f /run/openthinrdp-schedule-boot; : > $OTR_EVENTS
rm -rf $S
ok "jobs: copied from the folder only signed as the settings, removed with the file only when signing is off" 'grep -qF "elif [ -n \"\$JF\" ] && ! signed_ok \"\$JF\" config/jobs.conf; then unsigned config/jobs.conf" $OTR/report.sh && grep -qF "JF=\$(take config/jobs.conf) || JF=keep" $OTR/report.sh && grep -qF "elif ! gone_keep config/jobs.conf; then rm -f \"\$OTR_LIB/jobs.conf\"; fi" $OTR/report.sh'
# --- the hours of the updates (UPDATE_HOURS), the report for the inventory and the peripherals, the sign-in times
ok "UPDATE_HOURS: from-to hours or empty" 'printf "UPDATE_HOURS=2-5\n" > "$T"; $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "UPDATE_HOURS=2-5" && printf "UPDATE_HOURS=02:00\n" > "$T" && ! $OTR/save-config.sh "$T" --print >/dev/null 2>&1'
ok "UPDATE_HOURS: outside the hours a managed device keeps the update downloaded for later; an update job installs at once" 'grep -q "installs between \$a:00 and \$b:00 (UPDATE_HOURS)" $OTR/auto-update.sh && grep -q "find /run/openthinrdp-update-now -mmin -60" $OTR/auto-update.sh'
$OTR/report.sh >/dev/null 2>&1
ok "report: what a Dell does when the power comes back (FW_AC_RECOVERY), read through dell-wmi-sysman" 'grep -q "echo \"FW_AC_RECOVERY=\$(cat \$F/AcPwrRcvry/current_value)\"" $OTR/report.sh'
ok "report: model, serial number and BIOS for the inventory, the peripherals by kind, the jobs" 'grep -q "^HW_MODEL=" /run/openthinrdp-status.txt && grep -q "^HW_SERIAL=" /run/openthinrdp-status.txt && grep -q "^BIOS=" /run/openthinrdp-status.txt && grep -q "^PERIPHERALS=" /run/openthinrdp-status.txt && grep -q "^JOBS=" /run/openthinrdp-status.txt'
ok "kiosk: the sign-in in its phases and the quality of the session, in events the manager reads" 'grep -q "ev \"sign-in of \$U: \$(tenths \$((t3 - t0))) s (broker \$(tenths \$((t1 - t0))) s, VM \$(tenths \$((t2 - t1))) s, Windows \$(tenths \$((t3 - t2))) s)" $KSH && grep -q "^    quality_event \"\$U\"" $KSH'
ok "kiosk: the quality event from the samples (latency in tenths of a ms, kbit/s over the session), none for a short session" '( kload; : > $OTR_EVENTS; echo "8 200 90 1000 3001000 9000 400" > $OTR_KRUN/kiosk.quality; quality_event alice; echo "2 20 10 0 0 0 10" > $OTR_KRUN/kiosk.quality; quality_event bob; [ "$(grep -c "session quality" $OTR_EVENTS)" = 1 ] && grep -q "session quality of alice: latency 2.5 ms (max 9.0 ms), 60 kbit/s average (peak 9000 kbit/s), 6 min" $OTR_EVENTS && [ ! -f $OTR_KRUN/kiosk.quality ] )'
# the samples as the watch of the session takes them (0.4.3: by the shell): the latency of ss in tenths of a ms, the
# time in tenths of a second whatever the decimal separator of the locale, the bytes in of the adapters
ok "kiosk: latency and clock of the samples read by the shell: ms10 rounds as awk did, t10 and tms with any separator" '( kload; ms10 a 12.345; ms10 b 0.04; ms10 c 7; ms10 d 3.25; ms10 e x; ms10 f ""; [ "$a $b $c $d $e $f" = "123 0 70 33 0 0" ] && unset EPOCHREALTIME && EPOCHREALTIME=1700000000,123456 && t10 t && tms m && [ "$t" = 17000000001 ] && [ "$m" = 1700000000123 ] && EPOCHREALTIME=1700000000.987654 && t10 t && [ "$t" = 17000000009 ] )'
ok "kiosk: the bytes in of the adapters without lo, read by the shell" '( kload; rx_bytesv v; e=$(awk -F"[: ]+" "NR > 2 && \$2 != \"lo\" {s += \$3} END {print s + 0}" /proc/net/dev); [ "$v" = "$e" ] && [ "$(rx_bytes)" = "$e" ] )'
# --- 0.3.1: parts installed only where they are used
ok "browser: only with a web button or a kiosk page in the settings" '! web_used && printf "WEB_BUTTON=browser\nWEB_URL=https://example.com\n" > "$T" && $OTR/save-config.sh "$T" >/dev/null 2>&1 && web_used; r=$?; printf "WEB_BUTTON=none\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null 2>&1; [ $r = 0 ] && ! web_used'
ok "need.sh: only the parts it knows, none of them in the package list of the image" '$OTR/need.sh foo 2>/dev/null; [ $? = 2 ] && ! grep -qx -E "pcscd|bluez|openvpn|wireguard-tools|chromium" /src/image/lb/packages.list'
# --- 0.3.5: the cable in and no address yet (#197): the sign-in waits, it does not say to check the cable
NS=/tmp/netsys; rm -rf $NS; mkdir -p $NS/lo $NS/enp1s0 $NS/wlan0; WIFIV=off
ns(){ ( . $OTR/lib/netif.sh; NETSYS=$NS; cfg(){ [ "$1" = WIFI ] && echo "$WIFIV"; }; net_state ); }
echo 1 > $NS/enp1s0/carrier
ok "network: the cable in and no address yet = cable (the address is on its way)" '[ "$(ns)" = cable ]'
echo 0 > $NS/enp1s0/carrier
ok "network: no cable and Wi-Fi off = none (check the cable)" '[ "$(ns)" = none ]'
WIFIV=on
ok "network: no cable, Wi-Fi on and an adapter for it = wifi (connecting)" '[ "$(ns)" = wifi ]'
rm -rf $NS/wlan0
ok "network: Wi-Fi on but no adapter = none" '[ "$(ns)" = none ]'
rm -rf $NS
ok "kiosk: with the cable in it waits for the address up to 2 minutes on one screen with Cancel, the attempts not spent" 'grep -q "if \[ \"\$ns\" != none \]; then" $KSH && grep -q "\[ \$n -lt 120 \] && ! net_ok; do" $KSH && grep -q "att=\$((att-1)); continue" $KSH && grep -q "ui message --progress --icon=busy --heading=\"\$(plain \"\$L_P_NETWAIT_T\")\"" $KSH'
ok "kiosk: still no address after the wait, the message says the cable is fine (noaddr), the cable only without cable" 'grep -qF "noaddr) t=\"\$L_T_NOADDR" $KSH && grep -qF "if [ \"\$LAST_ERR\" = net ]; then printf -v t \"\$L_P_NONET\" \"\$att\" \"\$max\"; else printf -v t \"\$L_P_NOADDR\" \"\$att\" \"\$max\"; fi" $KSH && grep -qF "IPC=\$L_NO_ADDR" $KSH'
ok "kiosk: a default route on an adapter with its link down (dhcpcd persistent, linkdown) is no network" '( nf; AD="2: eth0    inet 10.0.0.5/24 brd 10.0.0.255 scope global eth0"; RT="default via 10.0.0.1 dev eth0 proto dhcp linkdown"; ! net_ok && RT=$(printf "%s\n" "default via 10.0.0.1 dev eth0 linkdown" "default via 192.168.1.1 dev wlan0") && net_ok && AD="" && ! net_ok && AD="2: eth0    inet 10.0.0.5/24 scope global eth0" && RT="" && ! net_ok )'
# --- 0.3.5: the sign-in screen first on a device without a management folder (#199)
ok "start: no wait for the network or the update source in front of the sign-in screen (only at the first start, 0.3.6)" '[ "$(grep -c "for ((i = 0; i < 90; i++)); do \[ -f /run/openthinrdp-update-offer \]" $KSH)" = 1 ] && sed -n "/^first_update(){/,/^}/p" $KSH | grep -q "for ((i = 0; i < 90; i++)); do \[ -f /run/openthinrdp-update-offer \]" && ! grep -q offer_watch $KSH'
# the sign-in screen closed to be drawn again (an offer, new settings or pictures, a monitor woken up): only after 10 s
# without input, never under somebody typing; during a connection or a session nothing is closed
FC=$(mktemp -d)
ok "kiosk: the sign-in screen is closed to be drawn again only after 10 s without input, never during a session" '( kload; INSESSION=$FC/ins; pkill(){ echo "pkill $*" >> $FC/pk; }; xprintidle(){ echo 3000; }; ! form_close && [ ! -e $FC/pk ] && xprintidle(){ echo 12000; } && form_close && [ "$(cat $FC/pk)" = "pkill -u $UID -f -- --class=OtrLogin" ] && rm $FC/pk && : > $INSESSION && form_close && [ ! -e $FC/pk ] )'
rm -rf $FC
ok "start: the sign-in screen ready event only within 10 minutes of power on" 'grep -qF "[ \"\$up\" -lt 600 ] && ev \"sign-in screen ready \$up s after power on\"" $KSH'
# --- 0.3.6: a saved value no longer valid blocked every save, and the Wi-Fi page dropped the Wi-Fi (#201)
printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=anna\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=abc\nDEFAULT_USER=bruno\n' > "$T"
ok "settings: a saved value not valid any more and not changed now is back to the default, the rest saved, said with NOTE" 'out=$($OTR/save-config.sh "$T" --heal 2>&1) && grep -qx "DEFAULT_USER=bruno" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ] && echo "$out" | grep -q "^NOTE: .*SHUTDOWN_SECS" && grep -q "back to the project default: SHUTDOWN_SECS" $OTR_EVENTS'
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'DEFAULT_USER=bruno\n' > "$T"
ok "settings: without --heal (central settings, first boot) a saved value not valid still refuses the save" '! $OTR/save-config.sh "$T" >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF'
ok "settings: also when the saved value is not in the input at all (the Wi-Fi page)" '$OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=xyz\nDEFAULT_USER=bruno\n' > "$T"
ok "settings: a value not valid typed now is still refused, nothing saved" '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF && ! grep -q bruno $OTR_CONF'
printf 'SHUTDOWN_SECS=abc\n' > $OTR_CONF; printf 'DEFAULT_USER=bruno\n' > "$T"
ok "settings: --print heals the same way and changes nothing" 'P=$($OTR/save-config.sh "$T" --print --heal 2>&1) && echo "$P" | grep -qx "SHUTDOWN_SECS=10" && ! echo "$P" | grep -q "^NOTE" && grep -qx "SHUTDOWN_SECS=abc" $OTR_CONF'
rm -f /etc/wpa_supplicant/openthinrdp-wifi.conf; printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\n' > $OTR_CONF
printf 'WIFI=on\nWIFI_SSID=Office\nDEFAULT_USER=carla\n' > "$T"
ok "settings: Wi-Fi on and its key no longer readable: the other settings saved, the Wi-Fi left as it is, said with NOTE" 'out=$($OTR/save-config.sh "$T" --heal 2>&1) && grep -qx "DEFAULT_USER=carla" $OTR_CONF && grep -qx "WIFI=on" $OTR_CONF && grep -qx "WIFI_SSID=Office" $OTR_CONF && echo "$out" | grep -q "^NOTE: .*Office" && grep -q "Wi-Fi key of Office is not readable" $OTR_EVENTS'
printf 'WIFI=on\nWIFI_SSID=Other\n' > "$T"
ok "settings: another Wi-Fi network without its password is still refused" '! $OTR/save-config.sh "$T" --heal >/dev/null 2>&1 && grep -qx "WIFI_SSID=Office" $OTR_CONF'
: > $OTR_CONF
ok "kiosk: the dialog and the Wi-Fi page save with --heal (only they), after Save the NOTE lines are shown; the Wi-Fi line of the settings uses /usr/sbin/iw (not in the kiosk path)" '( kload; sudo(){ [ "$1" = -n ] && shift; echo "$*" > /tmp/sk.args; cat "$2" > /tmp/sk.in; echo "NOTE: kept"; return 3; }; settings_load(){ :; }; ! save_keys "A=1" "B=x y" && [ "$SAVE_MSG" = "NOTE: kept" ] && grep -qx "$OTR/save-config.sh $OTR_KRUN/kiosk.save.[A-Za-z0-9]* --heal" /tmp/sk.args && [ "$(cat /tmp/sk.in)" = "$(printf "A=1\nB=x y")" ] && [ -z "$(ls $OTR_KRUN/kiosk.save.* 2>/dev/null)" ] ) && grep -q "save-config.sh\" \"\$f\" --heal 2>&1" $OTR/wifi.sh && ! grep -q -- "--heal" $OTR/central-apply.sh $OTR/boot.sh && grep -qF "[[ \$l == \"NOTE: \"* ]] && note+=" $KSH && grep -q "elif iwl=\$(/usr/sbin/iw dev" $KSH && ! grep -qE "[ (]iw dev" $KSH'
ok "Wi-Fi page: wpa_supplicant and the DHCP client started without its lock (it said busy at every later try until a restart)" 'grep -q "^up(){ systemd-run --scope --quiet --collect ifup \"\$WL\" >/dev/null 2>&1 < /dev/null 9>&- || ifup \"\$WL\" >/dev/null 2>&1 9>&-; }" $OTR/wifi.sh'
ok "apply.sh: Wi-Fi on with its key not readable keeps the Wi-Fi block (a save does not cut the connection still running)" 'grep -q "elif \[ \"\$(cfg WIFI)\" = on \] && \[ -n \"\$(wifi_nics | head -1)\" \] && grep -qx \"allow-hotplug \$(wifi_nics | head -1)\" /etc/network/interfaces" /src/rootfs/opt/openthinrdp/apply.sh'
ok "Wi-Fi page: the settings checked (save-config --print) before the Wi-Fi of now is stopped" 'a=$(grep -n "save-config.sh\" \"\$f\" --print --heal" $OTR/wifi.sh | cut -d: -f1); b=$(grep -n "echo \"step stop\"" $OTR/wifi.sh | cut -d: -f1); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]'
# --- 0.3.6: the first start of a device without a management folder installs the newest version first
ok "kiosk: first start = no remote computer yet, not managed, updates on, a network: looks, then installs without asking; once per start" 'f=$(sed -n "/^first_update(){/,/^}/p" $KSH); echo "$f" | grep -qF "cfgv b BROKER; [ -z \"\$b\" ] || return 0" && echo "$f" | grep -qF "managed || [ \"\$u\" = off ] && return 0" && echo "$f" | grep -q "net_ok || return 0" && echo "$f" | grep -q "update_install \"\$v\" \"at the first start" && echo "$f" | grep -q "\$OTR_KRUN/openthinrdp-first-update"'
ok "kiosk: the first start looks again after the Wi-Fi page (settings and sign-in screen)" 'grep -q "13) wifi_page; first_update; settings_dialog; return ;;" $KSH && grep -q "pin_ok && { wifi_page; first_update; }; continue;" $KSH'
ok "auto-update: a check skipped because GitHub answered within 3 hours still says it is checked (no 45 s wait)" 'grep -q "lt 10800 \] && { touch /run/openthinrdp-update-checked; exit 0; }" $OTR/auto-update.sh'
# --- 0.3.6: the live system from a USB stick
ok "kiosk: on a live stick no countdown at the end of a session (Back to sign-in), and power off writes to the stick with a message first" 'grep -q "if live_stick; then OFF=0; BOPT=(--button=\"\$L_BACK_LOGIN:1\"); fi" $KSH && sed -n "/^power_off(){/,/^}/p" $KSH | grep -q "L_LIVE_SAVING" && grep -q "live_unsaved && KTXT=" $KSH'
ok "kiosk: a stick that cannot keep the settings (Ventoy, CD, no room) is told on the sign-in screen; installed never" '( otr_installed(){ false; }; mkdir -p /run/live/medium; echo "not a live stick" > /run/openthinrdp-persist; live_unsaved && echo on > /run/openthinrdp-persist && ! live_unsaved && echo "no room" > /run/openthinrdp-persist && live_unsaved && otr_installed(){ true; } && ! live_unsaved ); r=$?; rm -rf /run/live /run/openthinrdp-persist; [ $r = 0 ]'
for l in en de fr it nl; do ok "language $l: the texts of 0.3.6" '( otr_lang_load $OTR/lang/'$l'.txt; [ -n "$L_BAD_HEALED" ] && [ -n "$L_BAD_WIFIKEYLOST" ] && [ -n "$L_LIVE_UNSAVED" ] && [ -n "$L_LIVE_SAVING" ] && [ -n "$L_LIVE_SAVING_T" ] )'; done
# --- 0.3.6: the new logo; the project's boot picture on its dark card on light background colours
ok "logo: the project ships the transparent boot picture, the same on its card, and a dialog logo within 240 x 90" 'python3 -c "
import struct, sys
def size(f):
    b = open(f, \"rb\").read(32); assert b[:8] == b\"\\x89PNG\\r\\n\\x1a\\n\"; return struct.unpack(\">II\", b[16:24]), b[25]
for f in (\"splash\", \"splash-card\"):
    (w, h), t = size(\"/src/image/branding/%s.png\" % f); assert t == 6 and w <= 640 and h <= 400, (f, w, h, t)
(w, h), t = size(\"/src/image/branding/logo.png\"); assert w <= 240 and h <= 90, (w, h)
"'
ok "logo: dark colours (the default, #1b2533 to black) = transparent picture, light ones = the card, a site picture always as it is" '( . $OTR/lib/common.sh; D=$(mktemp -d); OTR=$D; mkdir -p $D/branding; touch $D/branding/splash.png $D/branding/splash-card.png
  [ "$(otr_image_splash "#1b2533" "#000000")" = $D/branding/splash.png ] && [ "$(otr_image_splash "#eef2f6" "#c8d2dc")" = $D/branding/splash-card.png ] &&
  [ "$(otr_image_splash "" "")" = $D/branding/splash.png ] && bg_light "#ffffff" "#808080" && ! bg_light "#336699" "#000000" &&
  rm $D/branding/splash-card.png && [ "$(otr_image_splash "#ffffff" "#ffffff")" = $D/branding/splash.png ]; r=$?; rm -rf $D; exit $r )'
ok "logo: the boot splash, the ISO menu and the update follow the same choice; the card never next to a site picture" 'grep -q "IMG_SPLASH=\$(otr_image_splash \"\$(img_cfg BG_TOP)\" \"\$(img_cfg BG_BOTTOM)\")" $OTR/branding.sh && grep -q "\[ -f \$S/splash.png \] || cp \$B/image/branding/splash-card.png" /src/image/lb/inside.sh && grep -q "otr_image_splash \"\$(get BG_TOP)\" \"\$(get BG_BOTTOM)\"" /src/image/lb/inside.sh /src/image/rpi/customize.sh && grep -q "if cmp -s project-branding/splash.png \$OTR/branding/splash.png; then install -m644 project-branding/splash-card.png" /src/management/publish/install.sh && grep -q "image/branding/splash-card.png \"\$STAGE/project-branding/\"" /src/management/publish/make-update.sh'
ok "screens: on light background colours dark text and icons, by the same rule as the logo; white icon on the red network pill" 'python3 - <<"PY"
import re
s = open("/opt/openthinrdp/ui.py").read()
assert "s // n > 127500" in s and "LIGHT = light_bg()" in s and "FG = (0.06, 0.09, 0.16) if LIGHT else (1, 1, 1)" in s
assert ".clock { color: #0f172a; }" in s and "nic.st[\"color\"] = (1, 1, 1) if down else FG".replace("\"", chr(39)) in s
assert "def icon(kind, size=22, color=None" in s and "def net_icon(kind=" in s and "if color is None: color = FG" in s
c = open("/opt/openthinrdp/lib/common.sh").read(); assert "-gt 127500 ]" in c
PY'
ok "logo: the pictures replaced by 0.3.6 are known to install.sh (a device still showing them gets the new ones)" 'grep -q db53949e775da810e22110aaea8c70f927da77d8bd43b5fcbe09a49bc8590366 /src/management/publish/install.sh && grep -q 502303aede93b009d1dd7dfb294478de11da555a7bf8817d0c2d53ea43f05270 /src/management/publish/install.sh'
# --- 0.3.6: found in #201: the device file froze site.conf and the defaults; unknown choices; interfaces
: > $OTR_CONF; printf 'SHUTDOWN_SECS=10\nDEFAULT_USER=dora\nANON_STATS=full\nTRANSPORT=auto\n' > "$T"
ok "settings: a value equal to what the device inherits is not written into the device file (site.conf and the defaults keep counting); ANON_STATS always" '$OTR/save-config.sh "$T" >/dev/null 2>&1 && grep -qx "DEFAULT_USER=dora" $OTR_CONF && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && ! grep -q "^TRANSPORT=" $OTR_CONF && grep -qx "ANON_STATS=full" $OTR_CONF'
printf 'SHUTDOWN_SECS=30\n' > $OTR_CONF; printf 'SHUTDOWN_SECS=10\n' > "$T"
ok "settings: a key of the device file set back to the inherited value is dropped from it (it follows site.conf and the defaults again)" '$OTR/save-config.sh "$T" >/dev/null 2>&1 && ! grep -q "^SHUTDOWN_SECS=" $OTR_CONF && [ "$(cfg SHUTDOWN_SECS)" = 10 ]'
: > $OTR_CONF
# (0.4.3: the yad settings dialog is gone, so its combo/unlabel helpers too; the screens are ui.py only)
ok "screens: a value a choice list does not know stays selected as it is (ui.py), never the first item; no yad dialog helpers left" 'grep -A3 "if not w.set_active_id(val):" $OTR/ui.py | grep -q "w.append(val, val)" && ! grep -qE "^(combo|unlabel)\(\)" $KSH'
ok "apply.sh: /etc/network/interfaces written whole or not at all (a copy next to it, then renamed)" 'grep -q "if install -m 644 \"\$NEW\" \"\$OLD.new\" 2>/dev/null && { sync \"\$OLD.new\" 2>/dev/null; mv -f \"\$OLD.new\" \"\$OLD\" 2>/dev/null; }; then" /src/rootfs/opt/openthinrdp/apply.sh && ! grep -q "|| cp \"\$NEW\" \$OLD$" /src/rootfs/opt/openthinrdp/apply.sh'
# --- 0.3.6: closing the session from the device, both off by default
ck(){ printf 'SESSION_CLOSE_KEY=%s\n' "$1" > "$T"; $OTR/save-config.sh "$T" --print 2>/dev/null | sed -n 's/^SESSION_CLOSE_KEY=//p'; }
ok "session bar and close key: off and empty by default" '[ "$(cfg SESSION_BAR)" = off ] && [ -z "$(cfg SESSION_CLOSE_KEY)" ]'
ok "close key: written in FreeRDP's form (lower case, shift ctrl alt super, then the key); Control and Win understood" '[ "$(ck "Ctrl+Alt+Q")" = ctrl+alt+q ] && [ "$(ck "alt + control + F12")" = ctrl+alt+f12 ] && [ "$(ck "Win+E")" = super+e ] && [ "$(ck "Ctrl+Shift+End")" = shift+ctrl+end ] && [ -z "$(ck "")" ]'
ok "close key: Shift alone, no key, two keys or garbage refused" '! check x "SESSION_CLOSE_KEY=shift+q" && ! check x "SESSION_CLOSE_KEY=ctrl+alt+" && ! check x "SESSION_CLOSE_KEY=ctrl+x+q" && ! check x "SESSION_CLOSE_KEY=q" && ! check x "SESSION_CLOSE_KEY=ctrl+alt+é"'
printf 'SESSION_CLOSE_KEY=ctrl+alt+q\n' > $OTR_CONF; rm -f $OTR_KRUN/kiosk.userclose
ok "rdp-action.sh: lists the combination, a press of it leaves the flag and keeps the keys from Windows, another combination nothing" '[ "$(bash $OTR/rdp-action.sh key)" = ctrl+alt+q ] && [ -z "$(bash $OTR/rdp-action.sh key ctrl+alt+x)" ] && [ ! -e $OTR_KRUN/kiosk.userclose ] && [ "$(bash $OTR/rdp-action.sh key ctrl+alt+q)" = key-local ] && [ -e $OTR_KRUN/kiosk.userclose ] && [ -z "$(bash $OTR/rdp-action.sh xevent)" ]'
rm -f $OTR_KRUN/kiosk.userclose; : > $OTR_CONF
ok "rdp-action.sh: without a combination it watches nothing" '[ -z "$(bash $OTR/rdp-action.sh key)" ]'
# (the options themselves: the connect tests above, /tmp/frdp.cam and /tmp/frdp.none)
ok "kiosk: closed with the bar or the key = a disconnect (end page, no reconnection); the flag cleared at each attempt" 'grep -qF "if [ -f \"\$OTR_KRUN/kiosk.userclose\" ] || { [ \"\$v\" = on ] && [ \"\$ec\" = 145 ] && grep -q CONNECT_CANCELLED \"\$OTR_KRUN/kiosk.log\"; }; then" $KSH && grep -qF "\"\$OTR_KRUN/kiosk.disconnect\" \"\$OTR_KRUN/kiosk.userclose\"" $KSH'
for l in en de fr it nl; do ok "language $l: the texts of the session bar and of the close key" '( otr_lang_load $OTR/lang/'$l'.txt; [ -n "$L_F_SESSIONBAR" ] && [ -n "$L_H_SESSIONBAR" ] && [ -n "$L_F_CLOSEKEY" ] && [ -n "$L_H_CLOSEKEY" ] && [ -n "$L_BAD_CLOSEKEY" ] )'; done
ok "kiosk: Ctrl+Alt+Enter does not take the session out of full screen (-toggle-fullscreen; RDP_EXTRA=+toggle-fullscreen gives it back)" 'grep -q " /f -toggle-fullscreen /smartcard " $KSH && grep -q "\"\${extra\[@\]}\"" $KSH'
ok "kiosk: a minimized session is brought back also without the session bar" 'grep -B1 -F "for w in \$(xdotool search --pid \"\$fp\" 2>/dev/null); do [[ \$(xprop -id \"\$w\" WM_STATE 2>/dev/null) == *Iconic* ]] && xdotool windowactivate" $KSH | grep -q "if \[ \$s3 -eq 1 \]; then$"'
ok "kiosk: the error names the computer of this connection (the one chosen in the list), with words for a broker and a PC" 'grep -qF "printf -v t \"\$L_T_DNS\" \"\${CONN:-\$b}\"" $KSH && ( otr_lang_load $OTR/lang/en.txt $OTR/lang/it.txt; [[ $L_T_DNS != *broker* ]] && [[ $L_E_DNS != *Broker* ]] )'
# --- 0.3.6: more Wi-Fi networks (the main one, three more of the settings, up to 10 of the device itself)
WC=/etc/wpa_supplicant/openthinrdp-wifi.conf; rm -f $WC /etc/openthinrdp/wifi-known; : > $OTR_CONF
wf(){ ( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; "$@" ); }
ok "Wi-Fi: a network name to hex and back, spaces and accents included" '[ "$(wf wifi_unhex "$(wf wifi_hex "Caffè Wi-Fi 5G")")" = "Caffè Wi-Fi 5G" ] && [ "$(wf wifi_hex AB)" = 4142 ]'
K1=$(printf 'a%.0s' $(seq 64)); K2=$(printf 'b%.0s' $(seq 64)); K3=$(printf 'c%.0s' $(seq 64))
wf wifi_known_add "Home" "$K1"; wf wifi_known_add "Phone hotspot" "$K2"; wf wifi_known_add "Home" "$K3"
ok "Wi-Fi: the device's own networks, the last joined first, a name once (its new key)" '[ "$(wf wifi_known_names | paste -sd "|")" = "Home|Phone hotspot" ] && wf wifi_known | head -1 | grep -q "	$K3$" && [ "$(stat -c %a /etc/openthinrdp/wifi-known)" = 600 ]'
for i in $(seq 1 12); do wf wifi_known_add "Net $i" "$K1"; done
ok "Wi-Fi: at most 10 networks of the device, the oldest dropped" '[ "$(wf wifi_known | grep -c .)" = 10 ] && wf wifi_known_names | head -1 | grep -qx "Net 12" && ! wf wifi_known_names | grep -qx Home'
for i in $(seq 1 12); do wf wifi_known_forget "Net $i"; done
ok "Wi-Fi: forgetting the last one removes the secret" '[ -z "$(wf wifi_known)" ] && [ ! -e /etc/openthinrdp/wifi-known ]'
printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\nWIFI_SSID_2=Office B\n' > $OTR_CONF
declare -A WIFI_NEWKEY 2>/dev/null
( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; declare -A WIFI_NEWKEY=([2]=$K2); wifi_known_add "Home" "$K3"; wifi_known_add "Office" "$K1"; wifi_conf_update "$K1" )
ok "Wi-Fi: the file has the main network, the other one of the settings, the device's own; a name only once" '[ "$(grep -c "^network={" $WC)" = 3 ] && grep -q "ssid=\"Office\"" $WC && grep -q "ssid=$(wf wifi_hex "Office B")" $WC && grep -q "ssid=$(wf wifi_hex Home)" $WC && grep -q "psk=$K3" $WC'
ok "Wi-Fi: the key of each network found by its name, in clear or in hex" '[ "$(wf wifi_saved_psk Office)" = "$K1" ] && [ "$(wf wifi_saved_psk "Office B")" = "$K2" ] && [ "$(wf wifi_saved_psk Home)" = "$K3" ] && [ -z "$(wf wifi_saved_psk Nowhere)" ]'
printf 'WIFI_SSID_3=Branch\nWIFI_PSK_3=branchpass1\n' > "$T"
ok "settings: another network with its password: kept as a hash for the comparison, never in clear" 'P=$($OTR/save-config.sh "$T" --print 2>&1) && echo "$P" | grep -qx "WIFI_SSID_3=Branch" && echo "$P" | grep -Eq "^WIFI_PSK_3=[0-9a-f]{64}$" && ! echo "$P" | grep -q branchpass1 && echo "$P" | grep -Eq "^WIFI_PSK_2=[0-9a-f]{64}$"'
ok "settings: another network new without its password, or a password too short, refused" '! check x "WIFI_SSID_4=Nokey" && ! check x "$(printf "WIFI_SSID_4=X\nWIFI_PSK_4=short")" && ! check x "WIFI_SSID_4=a\"b"'
ok "central settings: the keys of the other networks are secrets like WIFI_PSK (compared by hash, never shown)" 'grep -q "^SECRETS=\"WIFI_PSK WIFI_PSK_2 WIFI_PSK_3 WIFI_PSK_4 MGMT_PASSWORD EAP_PASSWORD\"" $OTR/central-apply.sh && grep -q "WIFI_PSK WIFI_PSK_2 WIFI_PSK_3 WIFI_PSK_4 MGMT_PASSWORD EAP_PASSWORD\"$" $OTR/central-apply.sh'
ok "wifi.sh known: the main network, the other ones of the settings, the device's own" '[ "$(bash $OTR/wifi.sh known | paste -sd "|")" = "$(printf "main\tOffice|extra\tOffice B|personal\tOffice|personal\tHome")" ]'
ok "wifi.sh forget: only a network of the device; the others say so" '[ "$(printf "Office B\n" | bash $OTR/wifi.sh forget)" = "result notpersonal" ] && [ "$(printf "Home\n" | bash $OTR/wifi.sh forget)" = "result forgotten" ] && ! wf wifi_known_names | grep -qx Home && ! grep -q "ssid=$(wf wifi_hex Home)" $WC'
rm -f /etc/openthinrdp/wifi-known; ( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; wifi_known_add "Home" "$K3" )
rm -f $WC; printf 'WIFI=on\nWIFI_SSID=Office\nWIFI_SECURITY=psk\n' > $OTR_CONF; wf wifi_conf_update ""
ok "Wi-Fi: the main network set but its key not readable: the file left as it is; written when the device's networks change" '[ ! -e $WC ] && ( . $OTR/lib/secrets.sh; . $OTR/lib/eap.sh; WIFI_FORCE=1 wifi_conf_update "" ) && grep -q "ssid=$(wf wifi_hex Home)" $WC && ! grep -q "ssid=\"Office\"" $WC'
ok "wifi.sh connect: with a main network another one is added to the device (result added), one of the settings gets its key again" 'grep -q "mode=personal slot=\"\"" $OTR/wifi.sh && grep -q "wifi_known_add \"\$SSID\" \"\$key\"; WIFI_FORCE=1 wifi_conf_update \"\"" $OTR/wifi.sh && grep -q "printf .WIFI_PSK_%s=%s\\\\n. \"\$slot\" \"\$PSK\"" $OTR/wifi.sh && grep -q "ok=ok; \[ \$mode = personal \] && ok=added" $OTR/wifi.sh'
ok "Wi-Fi page: saved networks marked (also when not around), Forget only for the device's own, the added one said" 'python3 - <<"PY"
s = open("/opt/openthinrdp/ui.py").read()
for x in ("WIFI + [\"known\"]", "WIFI + [\"forget\"]", "\"away\": True", "t(\"known_\" + k)", "== \"personal\")", "t(\"added\", s,"):
    assert x.replace("\"", chr(39)) in s, x
PY'
for l in en de fr it nl; do ok "language $l: the texts of the saved Wi-Fi networks" '( otr_lang_load $OTR/lang/'$l'.txt; for v in L_WP_ADDED L_WP_FORGET L_WP_FORGOTTEN L_WP_AWAY L_WP_KNOWN_MAIN L_WP_KNOWN_EXTRA L_WP_KNOWN_PERSONAL; do [ -n "${!v}" ] || exit 1; done )'; done
ok "report and anonymous data: the networks by name in the status, by number only in the anonymous data" 'grep -q "echo \"WIFI_NETWORKS=" $OTR/report.sh && grep -q "p \$e wifi_networks" $OTR/stats.sh'
rm -f $WC /etc/openthinrdp/wifi-known; : > $OTR_CONF
# --- 0.3.6: a secret the TPM does not give back at one start is kept and tried again (#201)
ok "secrets: three tries at a start, given up only after 3 starts in a row, the event says so" 'grep -q "if ! { secret_unseal \"\$n\" || { sleep 2; secret_unseal \"\$n\"; } || { sleep 5; secret_unseal \"\$n\"; }; }; then" $OTR/secrets.sh && grep -q "if \[ \$f -ge 3 \]; then" $OTR/secrets.sh && grep -q "secrets not readable from the TPM at this start" $OTR/secrets.sh && grep -q "^  \[wifi-known\]=" $OTR/lib/secrets.sh'
# --- 0.3.6: what went wrong sent at once, the week after an update
cp $OTR_EVENTS /tmp/events.keep; : > $OTR_EVENTS; L=/var/lib/openthinrdp
SB=$(mktemp -d); GU=http://127.0.0.1:18098/batch/
python3 -c '
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(s):
        b = s.rfile.read(int(s.headers.get("Content-Length", 0)))
        open(sys.argv[1], "ab").write(b + b"\n")
        s.send_response(200); s.end_headers(); s.wfile.write(b"{\"status\":\"Ok\"}")
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", 18098), H).serve_forever()' "$SB/sent" & GS=$!
for i in $(seq 20); do python3 -c 'import socket; socket.create_connection(("127.0.0.1", 18098), 1)' 2>/dev/null && break; sleep 0.5; done
evs(){ python3 -c "import json,sys; print(' '.join(e['event'] for e in json.loads(open(sys.argv[1]).read().splitlines()[-1])['batch']))" "$SB/sent"; }
sent(){ local n; n=$(grep -c . "$SB/sent" 2>/dev/null); echo "${n:-0}"; }
drop(){ echo "$(date '+%F %T') session of u DROPPED after 5 s (error 147, code 147): x" >> $OTR_EVENTS; }
rm -f $L/stats-sent $L/stats-version $L/stats-errors-sent $L/stats-errors-checked; printf 'ANON_STATS=full\n' > $OTR_CONF
OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the first week sent, its version kept" '[ "$(sent)" = 1 ] && [ "$(cat $L/stats-version)" = "$(cat $OTR/VERSION)" ]'
touch -d "-5 sec" $L/stats-sent; sleep 1; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: an error sent at once, alone (no week)" '[ "$(sent)" = 2 ] && [ "$(evs)" = otr_errors ]'
sleep 1; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: another error within 10 minutes waits" '[ "$(sent)" = 2 ]'
touch -d "-11 min" $L/stats-errors-sent; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: after 10 minutes the waiting error is sent" '[ "$(sent)" = 3 ] && [ "$(evs)" = otr_errors ]'
OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: nothing new, nothing sent" '[ "$(sent)" = 3 ]'
echo 0.0.1 > $L/stats-version; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: after an update the week is sent at once" '[ "$(sent)" = 4 ] && [ "$(evs)" = otr_week ] && [ "$(cat $L/stats-version)" = "$(cat $OTR/VERSION)" ]'
rm -f $L/stats-version; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: a device updated from 0.3.2 or earlier (stamp of GoatCounter, no version) sends its week at once" '[ "$(sent)" = 5 ]'
printf 'ANON_STATS=errors\n' > $OTR_CONF; sleep 1; touch -d "-11 min" $L/stats-errors-sent; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data, errors only: the error at once too" '[ "$(sent)" = 6 ] && [ "$(evs)" = otr_errors ]'
rm -f $L/stats-first-connection; sleep 1; touch -d "-11 min" $L/stats-errors-sent; echo "$(date '+%F %T') session of u opened (broker x)" >> $OTR_EVENTS; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the first desktop sent at once, then marked" '[ "$(sent)" = 7 ] && evs | grep -qw otr_first && [ -f $L/stats-first-connection ]'
sleep 1; touch -d "-11 min" $L/stats-errors-sent; drop; OTR_STATS_URL=$GU $OTR/stats.sh
ok "anonymous data: the first desktop never again" '[ "$(sent)" = 8 ] && ! evs | grep -qw otr_first'
kill $GS 2>/dev/null; wait $GS 2>/dev/null; rm -rf "$SB" $L/stats-sent $L/stats-version $L/stats-errors-sent $L/stats-errors-checked $L/stats-first-connection; : > $OTR_CONF; mv /tmp/events.keep $OTR_EVENTS
ok "kiosk: Connect after the session ended asks the password again, the name filled in; the remembered password connects (#240)" 'grep -qF "remember.sh\" get 2>/dev/null)\" = \"\$U\"" $KSH && grep -qF "NEXTU=\$U; P=\"\"; OUT=\"\"; break" $KSH && grep -qF -- "--user=\"\${NEXTU:-\$DEF}\"" $KSH'
ok "power: the kiosk switches off and restarts through sudo (no polkit in the image: Access denied), these two commands only; a refusal is written in the events (#239)" 'grep -qF "sudo -n /usr/bin/systemctl \$act" $KSH && grep -qF ", /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot" /src/rootfs/etc/sudoers.d/openthinrdp && ! grep -qE "systemctl( \*|\$|,)" /src/rootfs/etc/sudoers.d/openthinrdp && grep -q "|| ev \"\$act refused" $KSH'
ok "kiosk: the USB speaker on otrcard (FreeRDP opens its mixer: none on plughw, no sound at all; no dmix: crackles), named in the events" 'grep -q "^ctl.otrcard" /etc/alsa/conf.d/60-openthinrdp-card.conf && grep -qF "snd=/sound:sys:alsa,dev:otrcard:CARD=" $KSH && ! grep -qF "/sound:sys:alsa,dev:plughw" $KSH && grep -q "ev \"speaker: USB (\$card)\"" $KSH'
ok "remote screen: a blue frame on every screen while it is on, clicks going through; the notice can be hidden, the frame stays; both again after X restarts (#4)" 'grep -q "OtrFrame" $OTR/ui.py && grep -q "input_shape_combine_region(cairo.Region())" $OTR/ui.py && grep -q "get_n_monitors" $OTR/ui.py && grep -q "lambda _b: win.hide()" $OTR/ui.py && grep -q -- "--t-hide=\"\$L_REMOTE_HIDE\"" $OTR/remote-screen.sh && grep -q "while \[ -f \"\$ON\" \]; do" $OTR/remote-screen.sh && for l in $OTR/lang/*.txt; do grep -q "^REMOTE_HIDE = " $l || exit 1; done'
# system files owned by the kiosk account (ISOs built from a copied cache): back to root, su set-user-ID again, what the
# kiosk owns by design left alone; a second run changes nothing
id kiosk >/dev/null 2>&1 || useradd -M kiosk
mkdir -p /home/kiosk; chown kiosk: /home/kiosk /etc/shells /usr/bin/su /var/log/openthinrdp/events.log; chmod 755 /usr/bin/su
# run as the update runs it: in a systemd service, SIGPIPE ignored (a pipe into grep -q wrote "Broken pipe" in its log)
( trap '' PIPE; $OTR/fix-owners.sh ) 2>/tmp/fix-owners.err
ok "fix-owners: system files of the kiosk back to root, su set-user-ID again, its home and events.log left (#239)" '[ "$(stat -c %u:%g /etc/shells)" = 0:0 ] && [ "$(stat -c %u:%a /usr/bin/su)" = 0:4755 ] && [ "$(stat -c %U /home/kiosk)" = kiosk ] && [ "$(stat -c %U /var/log/openthinrdp/events.log)" = kiosk ] && grep -q "owned by the kiosk account given back to root" $OTR_EVENTS'
ok "fix-owners: no \"Broken pipe\" with SIGPIPE ignored, the list read without a pipe" '! grep -q "Broken pipe" /tmp/fix-owners.err && grep -q "^was(){ grep -qzxF -- \"\$1\" \"\$L\"; }" $OTR/fix-owners.sh'
n1=$(grep -c "given back to root" $OTR_EVENTS); $OTR/fix-owners.sh
# (a /src owned by uid 1000, the kiosk here, is mounted read-only: found every time, the only file then)
ok "fix-owners: nothing to do the second time, no event" '[ "$(grep -c "given back to root" $OTR_EVENTS)" = "$n1" ] || { [ "$(stat -c %u /src)" = "$(id -u kiosk)" ] && tail -1 $OTR_EVENTS | grep -q "given back to root: 1 (ISO"; }'
# done once: the mark once every file went back (not with the read-only /src of uid 1000 left), then no search at all
ok "fix-owners: the mark of a device gone through it, written only when every file went back" '[ -f /var/lib/openthinrdp/fix-owners-done ] || [ "$(stat -c %u /src)" = "$(id -u kiosk)" ]'
touch /var/lib/openthinrdp/fix-owners-done /etc/otr-fixowners-probe; chown kiosk: /etc/otr-fixowners-probe; n1=$(grep -c "given back to root" $OTR_EVENTS); $OTR/fix-owners.sh
ok "fix-owners: with the mark, no search over the disk at the next updates" '[ "$(stat -c %U /etc/otr-fixowners-probe)" = kiosk ] && [ "$(grep -c "given back to root" $OTR_EVENTS)" = "$n1" ]'
rm -f /etc/otr-fixowners-probe /var/lib/openthinrdp/fix-owners-done
chown root: /var/log/openthinrdp/events.log
# USB_MODE=list (#245): usb_opt with the devices of the machine replaced
(
  kload
  usb_all_ids(){ echo "1111:2222"; }; usb_system_ids(){ :; }; usb_scard_ids(){ :; }; CAMID=""; USBFILTER=",filter:03"
  printf 'USB_MODE=list\nUSB_REDIRECT=AAAA:0001 bbbb:0002\n' > $OTR_CONF; usb_opt > /tmp/usb.list
  printf 'USB_MODE=list\n' > $OTR_CONF; usb_opt > /tmp/usb.empty
  printf 'USB_MODE=all\nUSB_REDIRECT=aaaa:0001\n' > $OTR_CONF; usb_opt > /tmp/usb.all
  : > $OTR_CONF
)
ok "USB_MODE=list: only the listed devices, no auto, no class filter; nothing listed = no USB option; all as before (#245)" '[ "$(cat /tmp/usb.list)" = "/usb:id:aaaa:0001#bbbb:0002" ] && [ ! -s /tmp/usb.empty ] && grep -qx "/usb:auto,id:1111:2222#aaaa:0001,filter:03" /tmp/usb.all'
ok "USB_MODE=list: no drives unless USB_LOCAL; saved from list or elenco; offered on the screen (#245)" 'grep -qF "DRIVES=(/drive:hotplug,'"'"'*'"'"'); [ \"\$m\" = list ] && [ -z \"\$loc\" ] && DRIVES=()" $KSH && grep -qF "\"\${DRIVES[@]}\"" $KSH && printf "USB_MODE=Elenco\n" > "$T" && $OTR/save-config.sh "$T" --print 2>&1 | grep -qx "USB_MODE=list" && grep -q "USBV=(auto all disks list)" $KSH'
# --- 0.4.0: hardening
# the session quality in the status comes from a file the kiosk writes: numbers only, never evaluated as code (an
# array index in bash arithmetic runs $(...) as root)
QL=$(grep -A1 '^ *Q=(); read -r -a Q <<< "\$(kread kiosk.quality 256)"' $OTR/report.sh)
ok "status: the session quality only from numbers; a quality file with code in it runs nothing and gives no line" '( INS=1; printf "%s\n" "5 x[\$(touch /tmp/otr-pwnq)] 1 1 1 1 1" > $OTR_KRUN/kiosk.quality; o=$(eval "$QL" 2>&1); [ -z "$o" ] && [ ! -e /tmp/otr-pwnq ] && printf "10 5000 0 1000 26000 0 5\n" > $OTR_KRUN/kiosk.quality && o=$(eval "$QL") && [ "$o" = "SESSION_QUALITY=50.0 ms 40 kbit/s" ]; r=$?; rm -f $OTR_KRUN/kiosk.quality /tmp/otr-pwnq; exit $r )'
# (0.4.3: the session service stops plymouth as root, ExecStartPre/Post: the kiosk account needs no plymouth at all)
ok "sudo: no plymouth for the kiosk account (plymouth with other arguments runs commands as root), the kiosk calls none" '! grep -qE "^[^#]*plymouth" /src/rootfs/etc/sudoers.d/openthinrdp &&! grep -qE "^[^#]*plymouth" $KSH && { ! command -v visudo >/dev/null || visudo -cqf /src/rootfs/etc/sudoers.d/openthinrdp; }'
ok "the live system boots with noroot (live-config gives the kiosk account no sudo)" 'grep -q -- "--bootappend-live \".* username=kiosk noroot " /src/image/lb/inside.sh'
BL=$(sed -n '/^# The live system gives its user sudo for everything/,/gpasswd -d/p' $OTR/boot.sh)
ok "boot: the sudo of the live system taken from the kiosk account (a stick with persistence from before noroot), other lines left" '( mkdir -p /etc/sudoers.d; printf "kiosk ALL=(ALL) NOPASSWD: ALL\n" > /etc/sudoers.d/live; groupadd -f sudo; usermod -aG sudo kiosk; eval "$BL"; [ ! -e /etc/sudoers.d/live ] && ! id -nG kiosk | tr " " "\n" | grep -qx sudo && grep -q "security: the sudo of the live system taken away from the kiosk account" $OTR_EVENTS || exit 1; printf "kiosk ALL=(ALL) NOPASSWD: ALL\nadmin ALL=(ALL) ALL\n" > /etc/sudoers.d/live; eval "$BL"; [ "$(cat /etc/sudoers.d/live)" = "admin ALL=(ALL) ALL" ]; r=$?; rm -f /etc/sudoers.d/live; exit $r )'
ok "management folder and NETLOGON mounted for root only (0600/0700, no noperm): the kiosk can neither read nor swap the files root takes" '! grep -q noperm $OTR/report.sh && [ $(grep -c "uid=0,gid=0,file_mode=0600,dir_mode=0700" $OTR/report.sh) = 2 ] && grep -qF "mountpoint -q \"\$MNT\" || chmod 700 \"\$MNT\"" $OTR/report.sh'
# USB storage (usb-mount.sh with blkid, udevadm and systemd-mount standing in)
UB=$(mktemp -d)
printf '#!/bin/bash\ncase "$*" in *TYPE*) cat %s/type ;; *LABEL*) echo STICK ;; esac\n' $UB > $UB/blkid
printf '#!/bin/bash\nexit 0\n' > $UB/udevadm; printf '#!/bin/bash\necho "$*" > %s/mount\n' $UB > $UB/systemd-mount; chmod +x $UB/*
um(){ echo $1 > $UB/type; rm -f $UB/mount; printf 'USB_MODE=disks\n' > $OTR_CONF; PATH=$UB:$PATH $OTR/usb-mount.sh sdz1; : > $OTR_CONF; cat $UB/mount 2>/dev/null; }
ok "USB storage: FAT, exFAT and NTFS mounted nosuid,nodev,noexec for the kiosk, discs read-only as well" '[ "$(um vfat)" = "--no-block --collect -t vfat -o nosuid,nodev,noexec,uid=$(id -u kiosk),gid=$(id -g kiosk),umask=022,utf8,flush /dev/sdz1 /media/STICK" ] && um exfat | grep -q -- "-t exfat -o nosuid,nodev,noexec," && um ntfs | grep -q -- "-t ntfs3 -o nosuid,nodev,noexec,uid=" && um iso9660 | grep -q -- "-t iso9660 -o nosuid,nodev,noexec,ro /dev/sdz1"'
ok "USB storage: ext4 and other Linux file systems not mounted (a set-user-ID shell on a stick), said in the events" '[ -z "$(um ext4)" ] && [ -z "$(um xfs)" ] && grep -q "USB storage sdz1 (ext4, STICK) not mounted: only FAT, exFAT, NTFS and discs (ISO 9660, UDF)" $OTR_EVENTS'
rm -rf $UB /media/STICK; unset -f um
# the browser outside app mode: no local files, no internal pages, no file dialogs (the real script: the installed one is a no-op here)
bash /src/rootfs/opt/openthinrdp/browser-policy.sh nostart
ok "browser outside app mode: file://, view-source and the internal pages blocked (print and new tab left), no file dialogs, about:config closed; valid JSON" 'C=/etc/chromium/policies/managed/openthinrdp.json; F=/etc/firefox/policies/policies.json; python3 -m json.tool $C >/dev/null && python3 -m json.tool $F >/dev/null && grep -qF "\"URLBlocklist\": [\"file://*\", \"view-source:*\", \"chrome://*\", \"edge://*\", \"brave://*\"]" $C && grep -qF "\"URLAllowlist\": [\"chrome://print\"" $C && grep -qF "\"AllowFileSelectionDialogs\": false" $C && grep -qF "\"Block\": [\"file:///*\"]" $F && grep -qF "\"BlockAboutConfig\": true" $F && grep -qF "\"BlockAboutProfiles\": true" $F'
ok "no names of devices or people of a real site in the code, the issues are named by number" '! grep -rqiE "soso192|VM-MARIA|vendite" /src/rootfs /src/image'
# --- 0.4.0: the kiosk account. Its scripts run as root through sudo, which sets SUDO_UID (the kiosk cannot): asK calls
# them as sudo does for the kiosk; root's own callers have no SUDO_UID
KU=$(id -u kiosk); KG=$(id -g kiosk)
asK(){ SUDO_UID=$KU SUDO_GID=$KG SUDO_USER=kiosk "$@"; }
kf(){ local f; f=$(mktemp); printf "$1" > $f; chown kiosk: $f; echo $f; }
ok "the directory of the files the kiosk writes for root: /run/openthinrdp of root, the kiosk's own inside, made at boot and by an update" '[ "$(stat -c %U:%a /run/openthinrdp)" = root:755 ] && [ "$(stat -c %U:%a $OTR_KRUN)" = kiosk:700 ] && grep -q "^otr_krun" $OTR/boot.sh && grep -q "otr_krun" /src/management/publish/install.sh'
ok "kread: what the kiosk wrote, read with its rights: a link it put there to a file of root gives nothing, a size limit" '( printf "secret-of-root\n" > /root/otr-secret; chmod 600 /root/otr-secret; ln -sf /root/otr-secret $OTR_KRUN/kiosk.log; [ -z "$(kread kiosk.log 100)" ] && rm -f $OTR_KRUN/kiosk.log && printf "line\n%.0s" $(seq 1 100) > $OTR_KRUN/kiosk.log && [ "$(kread kiosk.log 10 | wc -c)" = 10 ] && [ "$(kread ../../../root/otr-secret 100)" = "" ]; r=$?; rm -f /root/otr-secret $OTR_KRUN/kiosk.log; exit $r )'
# the one exception: kiosk-after-session.sh, right after an update, asks only whether the kiosk of before (0.3.x)
# left its Shut down mark there ([ -f ]): nothing read, nothing written
ok "no script of root reads or writes the files of the kiosk in /tmp any more" '! grep -n "/tmp/kiosk\.\|/tmp/openthinrdp-\|/tmp/otr-policy" $OTR/*.sh $OTR/lib/*.sh $OTR/ui.py | grep -vxF "$OTR/kiosk-after-session.sh:10:  [ -f \$OTR_KRUN/openthinrdp-poweroff-pending ] || [ -f /tmp/openthinrdp-poweroff-pending ] && exit 0" && grep -q "kread kiosk.log" $OTR/keep-session-log.sh && grep -q "kread kiosk.log" $OTR/diag-bundle.sh && grep -q "kread openthinrdp-update-accepted" $OTR/auto-update.sh'
# install.sh runs with the kiosk of before the update: Shut down pressed during the install is in /run/openthinrdp/kiosk
# (0.4.0 and later) or /tmp (older), either way X is not restarted under the notice
ok "update: Shut down pressed during the install, by a kiosk of 0.4 or of 0.3, keeps X running for the power off" '[ "$(grep -c "openthinrdp-poweroff-pending" /src/management/publish/install.sh)" = 1 ] && grep -qF "if [ -f /run/openthinrdp/kiosk/openthinrdp-poweroff-pending ] || [ -f /tmp/openthinrdp-poweroff-pending ]; then" /src/management/publish/install.sh && [ "$OTR_KRUN" = /run/openthinrdp/kiosk ]'
printf '10 5000 0 1000 26000 0 5\n' > /root/otr-q; chmod 600 /root/otr-q; ln -sf /root/otr-q $OTR_KRUN/kiosk.quality
ok "status: a quality file that is a link to a file of root is not read" '( SU=x; [ -z "$(eval "$QL")" ] )'
rm -f /root/otr-q $OTR_KRUN/kiosk.quality
# save-config.sh for the kiosk: the PIN, its own file only, nothing of the management folder
PINH=$(printf 1234 | sha256sum | cut -c1-64); printf 'SETTINGS_PIN_SHA256=%s\n' "$PINH" > $OTR_SITE; : > $OTR_CONF; rm -f $OTR_LIB/pin-fails
ok "kiosk: with a PIN set, a save without it or with a wrong one is refused, with the right one taken; the PIN is never stored" 'f=$(kf "TITLE=a\n"); asK $OTR/save-config.sh $f | grep -q "PIN of the settings is missing or wrong" && [ "$(cfg TITLE)" != a ] && f=$(kf "TITLE=a\nSETTINGS_PIN=9999\n") && ! asK $OTR/save-config.sh $f >/dev/null && f=$(kf "TITLE=a\nSETTINGS_PIN=1234\n") && asK $OTR/save-config.sh $f >/dev/null && [ "$(cfg TITLE)" = a ] && ! grep -q "^SETTINGS_PIN=" $OTR_CONF && grep -q "settings: wrong PIN (save-config.sh for the kiosk account)" $OTR_EVENTS'
ok "kiosk: the same save from root (central-apply.sh, the first boot) needs no PIN" 'printf "TITLE=b\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null && [ "$(cfg TITLE)" = b ]'
ok "kiosk: five wrong PINs lock the PIN for a minute, the right one included" 'for i in 1 2 3 4 5; do asK $OTR/save-config.sh $(kf "TITLE=x\nSETTINGS_PIN=0000\n") >/dev/null; done; asK $OTR/save-config.sh $(kf "TITLE=c\nSETTINGS_PIN=1234\n") | grep -q "Too many wrong PINs" && [ "$(cfg TITLE)" = b ] && rm -f $OTR_LIB/pin-fails && asK $OTR/save-config.sh $(kf "TITLE=c\nSETTINGS_PIN=1234\n") >/dev/null && [ "$(cfg TITLE)" = c ]'
ok "kiosk: a file of root named by the kiosk is not read (its own rights), nothing saved" '( f=$(mktemp); printf "TITLE=from-root\nSETTINGS_PIN=1234\n" > $f; chmod 600 $f; asK $OTR/save-config.sh $f | grep -q "Settings data missing" && [ "$(cfg TITLE)" = c ]; r=$?; rm -f $f; exit $r )'
: > $OTR_CONF
: > $OTR_CONF
ok "kiosk: the language and the keyboard of the first start without the PIN while that question is open; then the PIN again" 'asK $OTR/save-config.sh $(kf "LANGUAGE=it\nKEYBOARD=ch\n") >/dev/null && [ "$(cfg LANGUAGE)" = it ] && [ "$(cfg KEYBOARD)" = ch ] && ! asK $OTR/save-config.sh $(kf "LANGUAGE=de\n") > /tmp/pl.out && grep -q PIN /tmp/pl.out && [ "$(cfg LANGUAGE)" = it ] && ! asK $OTR/save-config.sh $(kf "LANGUAGE=it\nTITLE=z\n") > /tmp/pl.out && grep -q PIN /tmp/pl.out && [ "$(cfg TITLE)" != z ]'
ok "first start: the question of the language is open only on a new device without a management folder, a language of its own or of the site" ': > $OTR_CONF && region_open && printf "SETUP=workgroup\n" > $OTR_CONF && ! region_open && printf "LANGUAGE=en\n" > $OTR_CONF && ! region_open && : > $OTR_CONF && printf "x=1\n" > $OTR_LIB/central-common.conf && ! region_open && rm -f $OTR_LIB/central-common.conf && cp $OTR_SITE /tmp/site.ro && printf "BROKER=pc1\n" >> $OTR_SITE && ! region_open && cp /tmp/site.ro $OTR_SITE && printf "LANGUAGE=fr\n" >> $OTR_SITE && ! region_open && cp /tmp/site.ro $OTR_SITE && region_open'
ok "kiosk: the two questions of the first start without the PIN, each once; after that the PIN again" 'asK $OTR/save-config.sh $(kf "SETUP=workgroup\n") >/dev/null && asK $OTR/save-config.sh $(kf "ANON_STATS=errors\n") >/dev/null && [ "$(cfg SETUP)" = workgroup ] && [ "$(cfg ANON_STATS)" = errors ] && asK $OTR/save-config.sh $(kf "SETUP=domain\n") | grep -q "PIN of the settings" && [ "$(cfg SETUP)" = workgroup ]'
cp $OTR_CONF /tmp/conf.fq; cp $OTR_SITE /tmp/site.fq
ok "kiosk: not without the PIN on a device set up (a broker), nor against the anonymous data the site chose" 'printf "BROKER=pc1\n" > $OTR_CONF && asK $OTR/save-config.sh $(kf "SETUP=domain\n") | grep -q "PIN of the settings" && [ -z "$(cfg SETUP)" ] && asK $OTR/save-config.sh $(kf "ANON_STATS=full\n") | grep -q "PIN of the settings" && : > $OTR_CONF && printf "ANON_STATS=off\n" >> $OTR_SITE && asK $OTR/save-config.sh $(kf "ANON_STATS=full\n") | grep -q "PIN of the settings" && [ "$(cfg ANON_STATS)" = off ]'
cp /tmp/conf.fq $OTR_CONF; cp /tmp/site.fq $OTR_SITE
P2=$(python3 -c "import hashlib;print('pbkdf2-sha256:1000:'+'00'*16+':'+hashlib.pbkdf2_hmac('sha256',b'4321',bytes(16),1000).hex())")
ok "PIN: the salted form and the plain SHA-256 both checked, in constant time (hmac)" 'printf 4321 | otr_pin_match "$P2" && ! printf 4322 | otr_pin_match "$P2" && printf 1234 | otr_pin_match "$PINH" && ! printf 12345 | otr_pin_match "$PINH" && grep -q "hmac.compare_digest" $OTR/lib/common.sh && grep -q "pin_match(){ otr_pin_match" $KSH'
ok "PIN: the dialog and the Wi-Fi and Bluetooth pages send what was typed, never stored" 'grep -qF "[ -n \"\${PIN_TYPED-}\" ] && kv+=(\"SETTINGS_PIN=\$PIN_TYPED\")" $KSH && [ $(grep -cF "pinvalue \"\${PIN_TYPED-}\"" $KSH) = 2 ] && grep -qF "PIN = T.pop('"'"'pinvalue'"'"', '"'"''"'"')" $OTR/ui.py && grep -qF "input=PIN + " $OTR/ui.py'
ok "wifi.sh and bt.sh for the kiosk: the PIN checked again (a wrong one: result pin), the right one goes on" 'printf "net\n9999\n" | asK $OTR/wifi.sh forget | grep -qx "result pin" && printf "net\n1234\n" | asK $OTR/wifi.sh forget | grep -qx "result notpersonal" && grep -q "otr_pin_check \"\$PIN\" || exit 5" $OTR/bt.sh'
ok "PIN: each new round of five wrong ones waits twice as long (second round two minutes), at most an hour" 'n=$(date +%s); echo "5 $((n - 90)) 1" > $OTR_LIB/pin-fails && asK $OTR/save-config.sh $(kf "TITLE=r\nSETTINGS_PIN=1234\n") | grep -q "Too many wrong PINs" && echo "5 $((n - 130)) 1" > $OTR_LIB/pin-fails && asK $OTR/save-config.sh $(kf "TITLE=r\nSETTINGS_PIN=1234\n") >/dev/null && [ "$(cfg TITLE)" = r ] && echo "5 $((n - 3500)) 40" > $OTR_LIB/pin-fails && otr_pin_check 1234; [ $? = 2 ] && echo "5 $((n - 3601)) 40" > $OTR_LIB/pin-fails && otr_pin_check 1234 && [ ! -e $OTR_LIB/pin-fails ]'
ok "wifi.sh: what it hands to save-config.sh for the kiosk is a file of the kiosk (read with its rights), both times" '[ $(grep -cF "if otr_from_kiosk; then chown \"\$SUDO_UID\" \"\$f\"; fi" $OTR/wifi.sh) = 2 ]'
rm -f $OTR_LIB/pin-fails
ok "save-config.sh --print for the kiosk: valid or not and nothing else (no value, no hash of a secret); for root the hashes as before" '[ -z "$(asK $OTR/save-config.sh $(kf "TITLE=p\n") --print)" ] && asK $OTR/save-config.sh $(kf "TITLE=p\n") --print && printf "TITLE=p\n" > "$T" && $OTR/save-config.sh "$T" --print | grep -q "^MGMT_PASSWORD=" && grep -q "OTR_HEALING_KIOSK=\"\$KIOSK\"" $OTR/save-config.sh'
rm -f $OTR_LIB/pin-fails; : > $OTR_SITE; : > $OTR_CONF
# a device with central settings: the kiosk changes nothing the folder sets, and none of the keys that decide who runs it
printf 'BROKER=central.example.test\n' > $OTR_LIB/central-common.conf; printf 'BROKER=central.example.test\n' > $OTR_CONF
ok "kiosk with central settings: a key of the folder not changed, said" 'asK $OTR/save-config.sh $(kf "BROKER=other.example.test\n") | grep -q "Set by the management folder, not changed on the device: BROKER" && [ "$(cfg BROKER)" = central.example.test ] && grep -q "settings from the kiosk refused" $OTR_EVENTS'
ok "kiosk with central settings: the management folder, the updates, SSH, the PIN, the name refused even when the folder does not set them" 'o=$(asK $OTR/save-config.sh $(kf "MGMT_SHARE=//evil.example.test/share\nUPDATE_FROM=off\nSSH=on\nSETTINGS_PIN_SHA256=$(printf 1 | sha256sum | cut -c1-64)\nHOSTNAME=another1\n")); echo "$o" | grep -q "MGMT_SHARE" && echo "$o" | grep -q "UPDATE_FROM" && echo "$o" | grep -q "SSH" && echo "$o" | grep -q "SETTINGS_PIN_SHA256" && echo "$o" | grep -q "HOSTNAME" && [ -z "$(cfg MGMT_SHARE)" ] && [ "$(cfg SSH)" != on ]'
ok "kiosk with central settings: the rest saved, the keys of the folder sent back unchanged too (the dialog sends every field)" 'asK $OTR/save-config.sh $(kf "BROKER=central.example.test\nTITLE=desk\nHOSTNAME=$(hostname)\n") >/dev/null && [ "$(cfg TITLE)" = desk ]'
ok "root with central settings: unchanged (central-apply.sh writes the folder's values)" 'printf "BROKER=other.example.test\n" > "$T"; $OTR/save-config.sh "$T" >/dev/null && [ "$(cfg BROKER)" = other.example.test ]'
rm -f $OTR_LIB/central-common.conf; : > $OTR_CONF
# the other scripts of the kiosk in sudoers
ok "diag-bundle.sh for the kiosk: only its reasons, the button at most once a minute" 'rm -rf $OTR_LIB/diag; asK $OTR/diag-bundle.sh requested >/dev/null; asK $OTR/diag-bundle.sh device >/dev/null; [ $(ls $OTR_LIB/diag/*-device.tar.gz 2>/dev/null | wc -l) = 1 ] && ! ls $OTR_LIB/diag/*-requested.tar.gz >/dev/null 2>&1'
rm -rf $OTR_LIB/diag
ok "remember.sh mac: a name and a MAC address only, at most 256 computers" '( mkdir -p $OTR_LIB/wake; for i in $(seq 1 256); do echo aa:bb:cc:dd:ee:ff > $OTR_LIB/wake/pc$i; done; ! asK $OTR/remember.sh mac newpc aa:bb:cc:dd:ee:01 && [ ! -e $OTR_LIB/wake/newpc ] && ! asK $OTR/remember.sh mac "../x" aa:bb:cc:dd:ee:01 && ! asK $OTR/remember.sh mac pc1 "zz"; r=$?; rm -rf $OTR_LIB/wake; exit $r )'
ok "sudoers: the scripts of the kiosk with their arguments checked (usb-hold VID:PID, need.sh only chromium, bt.sh a MAC)" '! printf x | asK $OTR/usb-hold.sh hold "1234:abcd;id" 2>/dev/null && grep -qF "/opt/openthinrdp/need.sh chromium," /src/rootfs/etc/sudoers.d/openthinrdp && grep -q "macok \"\$m\" || exit 2" $OTR/bt.sh'
unset -f asK kf
# --- 0.4.0: settings.schema, the one description of the settings (save-config.sh and the manager read it)
SCH=$OTR/settings.schema
ok "schema: one line for every key of defaults.conf, plus HOSTNAME and the Wi-Fi keys (never stored as settings), and nothing else" '[ "$(awk "/^[A-Z]/{print \$1}" $SCH | sort)" = "$( { cfg_keys; printf "WIFI_PSK\nWIFI_PSK_2\nWIFI_PSK_3\nWIFI_PSK_4\n"; } | sort)" ]'
ok "schema: every message named is a text of the device, every pattern kind has its pattern" '( for m in $(awk "/^[A-Z]/ && \$3 ~ /^BAD_/ {print \$3}" $SCH | sort -u) $(sed -n "s/^\[\([A-Za-z_]*\)\]$/\1/p" $SCH | grep -vx -- -); do grep -q "^$m = " $OTR/lang/en.txt || { echo "no $m"; exit 1; }; done; for p in $(awk "/^[A-Z]/ && \$3 ~ /^BAD_/ && \$2 !~ /^(int|text)\$/ {sub(/\\?\$/, \"\", \$2); print \$2}" $SCH | sort -u); do grep -q "^@$p " $SCH || { echo "no @$p"; exit 1; }; done )'
ok "schema: the 802.1X identity and the times of the jobs use the same patterns as the schema" '[ "$(sed -n "s/^@eapid *//p" $SCH)" = "$(sed -n "s/^EAP_IDRE=.\(.*\).$/\1/p" /src/rootfs/opt/openthinrdp/lib/eap.sh)" ] && [ "$(sed -n "s/^@time *//p" $SCH)" = "$(sed -n "s/^TIMERE=.\(.*\).$/\1/p" /src/rootfs/opt/openthinrdp/schedule.sh)" ]'
ok "schema: on/off and the anonymous data as the device reads them at run time (onoff, anon_level)" '( for v in on yes true 1 si sì attivo acceso ON off no x ""; do printf "SSH=%s\n" "$v" > "$T"; [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^SSH=//p")" = "$(case "$(echo "$v" | tr A-Z a-z)" in on|yes|true|1|si|sì|attivo|acceso) echo on ;; *) echo off ;; esac)" ] || exit 1; done; for v in off no 0 false disattivato spento uit errors errori error errors-only fouten full x; do printf "ANON_STATS=%s\n" "$v" > "$T"; [ "$($OTR/save-config.sh "$T" --print | sed -n "s/^ANON_STATS=//p")" = "$(anon_level "$v")" ] || exit 1; done )'
ok "schema: without the file nothing is saved" '( mv $SCH $SCH.away; printf "TITLE=no-schema\n" > "$T"; o=$($OTR/save-config.sh "$T"); r=$?; mv $SCH.away $SCH; [ $r != 0 ] && echo "$o" | grep -q "settings.schema missing" && [ "$(cfg TITLE)" != no-schema ] )'
# docs/configuration.md: every key in a table, with the default of defaults.conf when the row is about one key
docrow(){ awk -F'|' -v k="\`$1\`" '/^\| `/ && index($2, k) { print; exit }' /src/docs/configuration.md; }
ok "docs: every key of the settings has its row in docs/configuration.md, and its default there is the one of defaults.conf" '( for k in $(awk "/^[A-Z]/{print \$1}" $SCH); do r=$(docrow $k); [ -n "$r" ] || { echo "no row: $k"; exit 1; }; c1=$(echo "$r" | cut -d"|" -f2); c2=$(echo "$r" | cut -d"|" -f3 | sed "s/^ *//; s/ *$//; s/^\`//; s/\`$//"); [ "$(echo "$c1" | grep -o "\`" | wc -l)" = 2 ] && grep -q "^$k=" $OTR_DEFAULTS || continue; d=$(sed -n "s/^$k=//p" $OTR_DEFAULTS); [ "$c2" = "$d" ] || { echo "$k: docs \"$c2\", defaults \"$d\""; exit 1; }; done )'
# --- a release is complete: the version has its dated entry in the changelog, the newest entry is never behind it, and
# the one file per language (translations/, what translators get) holds the texts of the devices as they are now
VER=$(tr -d '[:space:]' < /src/VERSION); TOPV=$(sed -n 's/^## \([0-9][0-9.]*\).*/\1/p' /src/CHANGELOG.md | head -1)
ok "release: VERSION ($VER) has its dated entry in CHANGELOG.md, and the newest entry ($TOPV) is not older" 'grep -qE "^## ${VER//./\\.} \([0-9]{4}-[0-9]{2}-[0-9]{2}\)" /src/CHANGELOG.md && [ "$(printf "%s\n%s\n" "$VER" "$TOPV" | sort -V | tail -1)" = "$TOPV" ]'
ok "release: every entry of CHANGELOG.md below the newest one is dated (a release that went out has its day)" '[ -z "$(grep "^## " /src/CHANGELOG.md | tail -n +2 | grep -vE "^## [0-9][0-9.]* \([0-9]{4}-[0-9]{2}-[0-9]{2}(, pre-release)?\)$")" ]'
# the one file of each language: every key once; a language has only keys of English; two keys never say the same
# sentence in every language (one text, said where it is needed).
trk(){ grep -oE '^[A-Za-z][A-Za-z0-9_]* =' /src/translations/$1.txt | cut -d' ' -f1; }
ok "translations: every key once in each file (small or capital letters alike: Windows reads them so), every key of a language one of English" '( for f in /src/translations/*.txt; do l=$(basename $f .txt); [ -z "$(trk $l | sort -f | uniq -di)" ] || { echo "twice in $l: $(trk $l | sort -f | uniq -di | head -3)"; exit 1; }; [ -z "$(comm -13 <(trk en | sort) <(trk $l | sort))" ] || { echo "not in English, $l: $(comm -13 <(trk en | sort) <(trk $l | sort) | head -3)"; exit 1; }; done )'
trdup(){ ( cd /src/translations && LC_ALL=C awk '
  FNR == 1 { f = FILENAME; k = "" }
  /^[A-Za-z][A-Za-z0-9_]* = / { k = $1; T[k] = T[k] "\001" f "=" substr($0, length(k) + 4); next }
  /^[ \t]*\|/ { if (k != "") T[k] = T[k] "\n" $0; next }
  { k = "" }
  END { for (k in T) { if (T[k] in S) print S[T[k]], k; S[T[k]] = k } }' en.txt de.txt es.txt fr.txt it.txt nl.txt zh.txt ); }
ok "translations: no two keys with the same sentence in every language" 'd=$(trdup); [ -z "$d" ] || { echo "$d" | head -5; false; }'
ok "release: every file of translations/ says the version it holds the texts of (the newest entry of the changelog), in its heading" '( for f in /src/translations/*.txt; do sed "/^[^#]/q" "$f" | tr "\n" " " | grep -qF "Texts of OpenThinRDP $TOPV. " || exit 1; done )'
# check-release.sh (after a release): the sha256 of a file read from the JSON of GitHub as it comes (the uploader of
# each file has fields of its own, a file may have no digest), and its ML-DSA check the one of the devices
CRS=/src/management/publish/check-release.sh
eval "$(sed -n '/^digest(){/,/f = 1 }.; }$/p' $CRS)"
printf '%s\n' '{"name": "v9", "assets": [ {"url": "u", "name": "a.tar.gz", "uploader": {"login": "x", "id": 1}, "size": 5,' \
  ' "digest": "sha256:'"$(printf 'a%.0s' $(seq 64))"'"}, {"name": "b.iso", "uploader": {"login": "x"}, "digest": null},' \
  ' {"name": "c.zip", "digest": "sha256:'"$(printf 'c%.0s' $(seq 64))"'"} ]}' > /tmp/crs.json
ok "release: check-release.sh is valid bash and reads the sha256 of each file of a release, none when GitHub gives none" \
  'bash -n $CRS && [ "$(digest /tmp/crs.json a.tar.gz)" = "$(printf "a%.0s" $(seq 64))" ] && [ -z "$(digest /tmp/crs.json b.iso)" ] && [ "$(digest /tmp/crs.json c.zip)" = "$(printf "c%.0s" $(seq 64))" ] && [ -z "$(digest /tmp/crs.json d.zip)" ]'
ok "release: check-release.sh checks ML-DSA as the devices do (OTR-MLDSA65 1, 4412 characters, 3309 bytes, the project key)" \
  'grep -q "OTR-MLDSA65 1" $CRS && grep -q "4412" $CRS && grep -q "3309" $CRS && grep -q "openthinrdp-release-mldsa.pem" $CRS && grep -q "pkeyutl -verify -pubin" $CRS'
# the old save-config.sh against the new one, when given (tests/compare-save-config.sh)
[ -z "${OTR_COMPARE_OLD:-}" ] || . /src/tests/compare-save-config.sh
echo "passed $PASS, failed $FAIL"
[ $FAIL = 0 ]
