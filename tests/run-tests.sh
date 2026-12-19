#!/bin/bash
# OpenThinRDP tests that need no hardware: settings layers, validation, central configuration, status file.
# Runs as root inside a throw-away Debian 13 container (it installs the rootfs into /):
#   docker run --rm --cap-add NET_ADMIN --ulimit nofile=1024:524288 -v "$PWD":/src:ro debian:trixie bash /src/tests/run-tests.sh
# (NET_ADMIN: the firewall's rules are loaded into the container's own network, tests/firewall-tests.sh)
set -u
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null && apt-get install -y -qq wpasupplicant iproute2 procps systemd python3 gnupg sqv openssl tzdata xauth nftables >/dev/null 2>&1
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
ok "kiosk.sh loads its eight parts, which nothing else loads; they hold functions only" '[ "$(grep -cE "^\. /opt/openthinrdp/lib/kiosk-(x|rdp|connect|session|usb|settings|update|signin)\.sh$" $OTR/kiosk.sh)" = 8 ] && [ "$(ls $OTR/lib/kiosk-*.sh | wc -l)" = 8 ] && ! grep -rlE "lib/kiosk-[a-z]+\.sh" $OTR --include=*.sh --include=*.py | grep -vx "$OTR/kiosk.sh" | grep -q . && ( for f in $OTR/lib/kiosk-*.sh; do bash -c "before=\$(compgen -v); . \"\$1\"; [ \"\$(compgen -v | grep -vxE \"before|PIPESTATUS\")\" = \"\$(printf \"%s\n\" \"\$before\" | grep -vxE \"before|PIPESTATUS\")\" ]" _ "$f" || exit 1; done )'

. /src/tests/settings-tests.sh

. /src/tests/updates-tests.sh

# --- the firmware of the device's own hardware and the room on the disk (0.4.3, #271): firmware.sh, lib/apt.sh.
# It replaces block 2a of install.sh, the repair of #266, which put back every firmware of the image
. /src/tests/firmware-tests.sh
# --- the installation from the ISO (0.4.3): partitions, install-finish.sh, the settings of the live stick
. /src/tests/install-tests.sh
# --- the firewall (0.4.5)
. /src/tests/firewall-tests.sh
# --- the background of X (0.4.5)
. /src/tests/background-tests.sh

. /src/tests/usb-stick-tests.sh
. /src/tests/publish-tests.sh

. /src/tests/network-tests.sh

. /src/tests/kiosk-tests.sh

. /src/tests/stats-tests.sh

. /src/tests/versions-tests.sh

. /src/tests/system-tests.sh

. /src/tests/signin-tests.sh

. /src/tests/report-tests.sh

# apply.sh itself (the real one, from /src) and the locks: last, it writes system files of the container
. /src/tests/apply-tests.sh

echo "passed $PASS, failed $FAIL"
[ $FAIL = 0 ]
