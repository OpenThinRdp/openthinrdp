#!/bin/bash
# One scenario, run by run.sh: scenario.sh <file of scenarios/> [argument]. Its folder is $S. Exit 0 = passed,
# 3 = not run, anything else = failed; the reason is in $S/reason.
set -uo pipefail
: "${S:?run.sh starts this}"
LIB=$(dirname "$(readlink -f "$0")")
REL=$(dirname "$LIB")
ROOT=$(cd "$REL/../.." && pwd)
. "$LIB/common.sh"
. "$LIB/vm.sh"
. "$LIB/install.sh"
. "$LIB/checks.sh"
. "$LIB/server.sh"
. "$LIB/disks.sh"
. "$LIB/update.sh"
. "$LIB/licence.sh"
VM_EXTRA=()
BG=() # processes of the scenario besides the VM (servers it started): stopped at the end
CT=() # containers it started
# what a failed scenario leaves to look at: the last screen and the end of the journal
diag() {
  vm_running || return 0
  vm_shot last && {
    say "last screen: $S/last.png, it says:"
    vm_text | grep . | tail -25
  }
  [ -n "$SSH_PORT" ] &&
    vm_ssh 'sudo -n journalctl -b --no-pager | tail -60; sudo -n tail -15 /var/log/openthinrdp/events.log' 2>&1
}
cleanup() {
  local rc=$? p
  trap - EXIT TERM INT
  [ $rc = 0 ] || diag
  [ -z "$VM_PID" ] || { vm_running && kill -9 "$VM_PID"; }
  [ ! -f "$S/rpi/qemu.pid" ] || "$ROOT/tests/rpi-qemu.sh" stop "$S/rpi" >/dev/null
  ssh_drop
  disk_umount
  leftovers "$S"
  for p in "${BG[@]}"; do kill "$p" 2>/dev/null; done
  for p in "${CT[@]}"; do docker rm -f "$p" >/dev/null 2>&1; done
  # the disks of the scenario and the pictures of the waits; logs, screens and journal stay
  find "${S:?}" -maxdepth 1 -type f \
    \( -name '*.qcow2' -o -name '*.img' -o -name 'ocr*.png' \) -delete
  rm -f "${QSOCK:?}"
  exit "$rc"
}
trap cleanup EXIT
trap 'echo "time limit of the scenario" > "$S/reason"; exit 1' TERM INT
. "$REL/scenarios/$1"
scenario "${2:-}"
