#!/bin/bash
# OpenThinRDP tests that need no hardware: settings layers, validation, central configuration, status file.
# A check is what the program does. A file that only a part of the system not in the container reads (boot menu, units,
# workflow of GitHub, image settings) is read for its lines: the one exception, never for a program of ours.
# Runs as root inside a throw-away Debian 13 container (it installs the rootfs into /):
#   docker run --rm --cap-add NET_ADMIN --ulimit nofile=1024:524288 -v "$PWD":/src:ro debian:trixie \
#     bash /src/tests/run-tests.sh
# (NET_ADMIN: the firewall's rules are loaded into the container's own network, tests/firewall-tests.sh)
set -u
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null &&
  apt-get install -y -qq wpasupplicant iproute2 procps systemd python3 gnupg sqv openssl tzdata xauth nftables sudo \
    fdisk git >/dev/null 2>&1
# no test ever talks to GitHub or PostHog: software updates and the security notice come from local files, anonymous
# counts (the report starts stats) go to a closed local port, and the names themselves lead nowhere
echo "127.0.0.1 github.com eu.i.posthog.com openthinrdp.com" >>/etc/hosts
# (owned by root, as on a device: sudo refuses a sudoers file of another owner)
cp -a --no-preserve=ownership /src/rootfs/. /
OTR=/opt/openthinrdp
# the texts, as the image has them (image/customize.sh)
mkdir -p "$OTR/lang"
cp /src/translations/*.txt "$OTR/lang/"
chmod 755 "$OTR"/*.sh "$OTR/run"
# the installed version, as a device has it
cp /src/VERSION "$OTR/VERSION"
# the system side is not under test here: these programs become no-ops ($OTR/run.real runs them)
mv "$OTR/run" "$OTR/run.real"
printf '#!/bin/bash\n[[ $1 = apply && -e /tmp/apply-fails ]] && exit 1
[[ $1 =~ ^(apply|browser|schedule|firmware|old_kernels|broadcom\\.build)$ ]] || exec "$0.real" "$@"\n' >$OTR/run
chmod 755 "$OTR/run"
MISSING=$(mktemp) # what a test calls that is not there, seen at the end
. /src/tests/lib-const.sh
const "$OTR/otr/stats.py" URL '"http://127.0.0.1:9/count"'
OTR_PIN=/etc/openthinrdp/settings-pin
mkdir -p /etc/openthinrdp /var/lib/openthinrdp/update /var/log/openthinrdp
touch /var/log/openthinrdp/events.log /etc/openthinrdp/openthinrdp.conf /etc/openthinrdp/site.conf
. "$OTR/lib/common.sh"
OTR_CONF=$OTR_ETC/openthinrdp.conf
OTR_SITE=$OTR_ETC/site.conf
OTR_DEFAULTS=$OTR/defaults.conf
OTR_KIOSK_USER=kiosk
# cfg KEY: the value of a setting as the device reads it (otr/conf.py)
cfg() {
  python3 -I -c 'import sys
sys.path.insert(0, sys.argv[1])
from otr import conf
print(conf.Layers().get(sys.argv[2]))' "$OTR" "$1"
}
# the kiosk account and the directory of the files it writes for root (openthinrdp-session.service makes it on a device)
id kiosk >/dev/null 2>&1 || useradd -M kiosk
install -d -m 700 -o kiosk -g kiosk "$OTR_KRUN"
PASS=0
FAIL=0
# a test that calls what is not there (a function since removed) may pass without checking anything: each one is a
# failure at the end. bash calls this in a subshell, so the names go through a file
command_not_found_handle() {
  echo "$1" >>"$MISSING"
  echo "$1: command not found" >&2
  return 127
}
ok() { if eval "$2"; then PASS=$((PASS + 1)); else
  FAIL=$((FAIL + 1))
  echo "FAIL: $1"
fi; }
# xne: code cut out of a script of the system to be evaluated (eval "$(sed -n ... | xne)"): nothing cut out is an error
# said, not an empty eval that tests nothing; the code goes on unchanged
xne() {
  local t
  t=$(cat)
  [ -n "$t" ] || {
    echo "ERROR: nothing was cut out of the code under test" >&2
    echo "false"; return 0
  }
  printf "%s\n" "$t"
}
# fn FILE NAME: the text of a function of a script (in the format of shfmt), for eval; one that is not there is an error
# said
fn() { awk -v start="^$2[(][)] [{]" '$0 ~ start { on = 1; one = /[;}] }$/ } on { print; if (one || /^}/ || /; }$/) '\
'exit }' "$1" |
  xne; }
eval "$(fn /src/image/common.sh pkg_list)"
# until_true SHELL_WORDS [TIMES]: looked at until it holds, never a fixed wait; the limit (30 s) is for a broken device
until_true() {
  local i
  for ((i = 0; i < ${2:-600}; i++)); do
    eval "$1" 2>/dev/null && return 0
    sleep 0.05
  done
  return 1
}
. /src/tests/lib-absent.sh
# report.run with a new status file: the old one is removed first, so what the checks read was written by THIS run;
# REPORT_RC is its status (an error is said, and the tests that read the file then find it missing or incomplete)
reportrun() {
  rm -f /run/openthinrdp-status.txt
  "$OTR/run" report.run >/dev/null 2>&1
  REPORT_RC=$?
  [ "$REPORT_RC" = 0 ] && [ -s /run/openthinrdp-status.txt ] ||
    echo "ERROR: report.run ended with $REPORT_RC or wrote no status file" >&2
}
T=$(mktemp)
# the keys a settings file may have
cfg_keys() {
  echo HOSTNAME
  grep -oE "^[A-Z][A-Z0-9_]*=" "$OTR_DEFAULTS" | tr -d =
}
# check x "KEY=value": true when save-config.sh takes it (--print changes nothing)
check() {
  printf '%s\n' "$2" >"$T"
  "$OTR/save-config.sh" "$T" --print >/dev/null 2>&1
}
# refused x "KEY=value": save-config.sh says no to it and why
refused() {
  printf '%s\n' "$2" >"$T"
  refuses "$OTR/save-config.sh" "$T" --print
}
# shared helpers: .deb packages, the throw-away keys and releases of the updater, the post-quantum keys
. /src/tests/lib-debs.sh
. /src/tests/lib-release.sh
. /src/tests/lib-pq.sh
. /src/tests/lib-sudo.sh
. /src/tests/lib-posthog.sh
# OTR_TESTS="updates-tests.sh notice-tests.sh" (docker run -e OTR_TESTS=...) runs only those files after the common
# setup above, to iterate on a part; empty runs everything. Run the whole set before anything is committed
. /src/tests/lib-state.sh
state_save
t() { case " ${OTR_TESTS:-$1} " in *" $1 "*) run_file "$1" ;; esac; }

t settings-tests.sh
# PROXY with the apt of Debian
t proxy-tests.sh
# the Python package, function by function
t python-tests.sh
# what a check that looks for nothing is worth, and the scenarios of the release suite against a dead channel
t absent-tests.sh
t release-checks-tests.sh

t updates-tests.sh

# --- the installation from the ISO: the packages of the image, the stick of a site
t install-tests.sh
# the installer's own scripts: which disk, where the boot loader goes
# the scripts of the start of a live stick and of the first start of the Raspberry Pi image
t bootimage-tests.sh
# what guards the ISO build and the signature of a release
t build-tests.sh
t release-gate-tests.sh
# --- the firewall
t firewall-tests.sh

t publish-tests.sh
# --- updates cut off, going back, the bands, the hours, publishing
t update-cut-tests.sh

t network-tests.sh

t kiosk-tests.sh

t stats-tests.sh

t report-session-tests.sh

t settings-heal-tests.sh

t stats-events-tests.sh

t system-tests.sh

t signin-tests.sh

t notice-tests.sh

t report-tests.sh

# the apply itself (the real one, from /src) and the locks: last, it writes system files of the container
t apply-tests.sh

while read -r name; do
  FAIL=$((FAIL + 1))
  echo "FAIL: the tests call $name, which is not there"
done < <(sort -u "$MISSING")
echo "passed $PASS, failed $FAIL"
[ $FAIL = 0 ]
