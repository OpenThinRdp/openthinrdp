#!/bin/bash
# OpenThinRDP tests that need no hardware: settings layers, validation, central configuration, status file.
# Runs as root inside a throw-away Debian 13 container (it installs the rootfs into /):
#   docker run --rm --cap-add NET_ADMIN --ulimit nofile=1024:524288 -v "$PWD":/src:ro debian:trixie bash /src/tests/run-tests.sh
# (NET_ADMIN: the firewall's rules are loaded into the container's own network, tests/firewall-tests.sh)
set -u
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null && apt-get install -y -qq wpasupplicant iproute2 procps systemd python3 gnupg sqv openssl tzdata xauth nftables sudo >/dev/null 2>&1
# software updates are fetched from local files: no test ever talks to GitHub
export OTR_UPDATE_BASE_URL=file:///tmp/otr-release
# nor does the check of the security notice: nothing there either
export OTR_UPDATE_NOTICE_URL=file:///tmp/otr-notice-none
# and no test sends anonymous counts (report.sh starts stats.sh): to a closed local port
export OTR_STATS_URL=http://127.0.0.1:9/count
# (owned by root, as on a device: sudo refuses a sudoers file of another owner)
cp -a --no-preserve=ownership /src/rootfs/. /
OTR=/opt/openthinrdp
# the texts, as the image has them (image/lb/inside.sh)
mkdir -p $OTR/lang; cp /src/translations/*.txt $OTR/lang/
chmod 755 $OTR/*.sh
# the installed version, as a device has it
cp /src/VERSION $OTR/VERSION
# the system side is not under test here: apply, browser policy and schedule become no-ops
for s in apply.sh browser-policy.sh schedule.sh; do printf '#!/bin/bash\nexit 0\n' > $OTR/$s; done
mkdir -p /etc/openthinrdp /var/lib/openthinrdp/update /var/log/openthinrdp; touch /var/log/openthinrdp/events.log /etc/openthinrdp/openthinrdp.conf /etc/openthinrdp/site.conf
. $OTR/lib/common.sh
# the kiosk account and the directory of the files it writes for root (boot.sh makes it on a device)
id kiosk >/dev/null 2>&1 || useradd -M kiosk; otr_krun
PASS=0; FAIL=0
ok(){ if eval "$2"; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); echo "FAIL: $1"; fi; }
# report.sh with a new status file: the old one is removed first, so what the checks read was written by THIS run; REPORT_RC is
# the status of report.sh (an error is said, and the tests that read the file then find it missing or incomplete)
# xne: code cut out of a script of the system to be evaluated (eval "$(sed -n ... | xne)"): nothing cut out is an error said, not an
# empty eval that tests nothing; the code goes on unchanged
xne(){ local t; t=$(cat); [ -n "$t" ] || { echo "ERROR: nothing was cut out of the code under test" >&2; echo "false"; return 0; }; printf "%s\n" "$t"; }
# xsed: sed that cuts code out of a script, nothing cut out is an error said (see xne)
xsed(){ sed "$@" | xne; }
# none PATTERN... FILE: the patterns are not in the file; a file that is not there (or a bad pattern) is an error, not a pass,
# which "! grep" would call a pass
none(){ grep -q "$@" 2>/dev/null; [ $? = 1 ]; }
reportrun(){ rm -f /run/openthinrdp-status.txt; $OTR/report.sh >/dev/null 2>&1; REPORT_RC=$?; [ "$REPORT_RC" = 0 ] && [ -s /run/openthinrdp-status.txt ] || echo "ERROR: report.sh ended with $REPORT_RC or wrote no status file" >&2; }
T=$(mktemp)
# kiosk.sh sourced in a subshell: its functions and its state as the kiosk has them, nothing run (main runs only when
# the file itself is run), without set -u as the kiosk runs. The functions a test replaces are defined after it
# shellcheck source=/dev/null   # the kiosk script is the one under test, found by $OTR
kload(){ set +u; . $OTR/kiosk.sh; }
# kiosk.sh and its parts (lib/kiosk-*.sh, the code split by what it does) as one text, for the tests that read
# the code: a line looked for is found in whichever part it went to, and counts and ranges stay as in one file
KSH=/tmp/kiosk-all.sh; cat $OTR/kiosk.sh $OTR/lib/kiosk-*.sh > $KSH
# the text of a function of the kiosk, and of the steps that sign_in_loop and session are made of
# line of lib/report-status.sh, for the tests that run a piece of the status by itself
eval "$(grep '^line(){' $OTR/lib/report-status.sh | xne)"
fnx(){ sed -n "/^$1(){/,/^}/p" $KSH; }
signtxt(){ local f; for f in sign_in_screen sign_in_action sign_in_who sign_in_elsewhere sign_in_run sign_in_loop; do fnx $f; done; }
sesstxt(){ local f; for f in session_wait_network session_attempt session_ended_here session_credentials session_exit_class session_failed session; do fnx $f; done; }
ok "kiosk.sh loads its eight parts, which nothing else loads; they hold functions only" '[ "$(grep -cE "^\. /opt/openthinrdp/lib/kiosk-(x|rdp|connect|session|usb|settings|update|signin)\.sh$" $OTR/kiosk.sh)" = 8 ] &&
  [ "$(ls $OTR/lib/kiosk-*.sh | wc -l)" = 8 ] && ! grep -rlE "lib/kiosk-[a-z]+\.sh" $OTR --include=*.sh --include=*.py | grep -vx "$OTR/kiosk.sh" | grep -q . &&
  ( for f in $OTR/lib/kiosk-*.sh; do bash -c "before=\$(compgen -v); . \"\$1\"; [ \"\$(compgen -v | grep -vxE \"before|PIPESTATUS\")\" = \"\$(printf \"%s\n\" \"\$before\" | grep -vxE \"before|PIPESTATUS\")\" ]" _ "$f" ||
  exit 1; done )'

# check x "KEY=value": true when save-config.sh takes it (--print changes nothing)
check(){ printf '%s\n' "$2" > "$T"; $OTR/save-config.sh "$T" --print >/dev/null 2>&1; }
# shared helpers: .deb packages, the throw-away keys and releases of the updater, the post-quantum keys
. /src/tests/lib-debs.sh; . /src/tests/lib-release.sh; . /src/tests/lib-pq.sh; . /src/tests/lib-kiosk.sh; . /src/tests/lib-sudo.sh
# OTR_TESTS="updates-tests.sh notice-tests.sh" (docker run -e OTR_TESTS=...) runs only those files after the common
# setup above, to iterate on a part; empty runs everything. Run the whole set before anything is committed
. /src/tests/lib-state.sh; state_save
t(){ case " ${OTR_TESTS:-$1} " in *" $1 "*) run_file $1;; esac; }

t settings-tests.sh
# the Python package, function by function
t python-tests.sh

t updates-tests.sh

# --- the firmware of the device's own hardware and the room on the disk: firmware.sh, lib/apt.sh.
# Only the firmware the hardware needs is installed, not every firmware of the image
t firmware-tests.sh
# --- the installation from the ISO: partitions, install-finish.sh, the settings of the live stick
t install-tests.sh
# the installer's own scripts: which disk, where the boot loader goes
t installer-tests.sh
# the scripts of the start of a live stick and of the first start of the Raspberry Pi image
t bootimage-tests.sh
# what guards the ISO build and the signature of a release
t build-tests.sh
# --- the firewall
t firewall-tests.sh
# --- the background of X
t background-tests.sh
# --- the Wi-Fi page, used with clicks and keys
t wifi-page-tests.sh
# the Bluetooth page: bt.sh with a bluetoothctl stand-in
t bt-tests.sh
# --- the Python programs of the thin client: the VNC bridge, the badge reader, the TPM key, the background, ui.py
t pyprograms-tests.sh
# --- the badge on the sign-in screen and around it
t screens-tests.sh

t usb-stick-tests.sh
t publish-tests.sh
# --- updates cut off, going back, the bands, the hours, publishing
t update-cut-tests.sh

t network-tests.sh

t kiosk-tests.sh

t stats-tests.sh

t versions-tests.sh

t system-tests.sh

t signin-tests.sh

t notice-tests.sh

t report-tests.sh

# apply.sh itself (the real one, from /src) and the locks: last, it writes system files of the container
t apply-tests.sh

echo "passed $PASS, failed $FAIL"
[ $FAIL = 0 ]
