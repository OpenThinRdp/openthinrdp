# The checks of the scenarios of the release suite (tests/release, which only a machine with KVM runs): each scenario run
# whole against fakes. Sourced by run-tests.sh (ok).
WORLD=/src/tests/fixtures/release-world.sh
for f in /src/tests/release/scenarios/*.sh; do
  n=$(basename "$f")
  ok "release scenario $n: passes on the right answers, no check of it is green on a dead channel" 'bash $WORLD $n'
  ok "release scenario $n: with every channel dead it does not pass" 'DEAD=1 bash $WORLD $n >/dev/null; [ $? != 0 ]'
done
# the virtual machines of the suite never reach the real project (on a test machine they have the Internet)
quiet_vms() (
  S=$(mktemp -d) KEY=$S/key VM_PID="" GITHUB_PORT=""
  echo key >"$KEY.pub"
  . /src/tests/release/lib/common.sh
  . /src/tests/release/lib/vm.sh
  sudo() { shift; "$@"; }
  disk_mount() { mkdir -p "$S/mnt/etc/openthinrdp"; }
  disk_umount() { :; }
  vm_launch() { echo "${a[*]}"; }
  disk_access disk BROKER=10.0.2.2
  grep -qx 'ANON_STATS=off' "$S/mnt/etc/openthinrdp/site.conf" &&
    grep -qx '127.0.0.1 eu.i.posthog.com' "$S/mnt/etc/hosts" &&
    vm_start --stick x | grep -q 'id=n0,restrict=on,' && vm_start --live-stick x | grep -q 'id=n0,restrict=on,' &&
    vm_start --cdrom x | grep -q 'id=n0,restrict=on,' && vm_start --disk x | grep -q 'id=n0,hostfwd'
  r=$?
  rm -rf "$S"
  exit "$r"
)
ok "release suite: no virtual machine of it can send anonymous data to the real project" quiet_vms
