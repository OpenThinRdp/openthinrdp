# The checks of the labs (lab-8021x/run.sh, net-lab/inside.sh). Sourced, never run; the lab defines show, what is said
# of its state under a check that failed.
# shellcheck source=lib-absent.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib-absent.sh"
PASS=0
FAIL=0
# ok NAME SHELL_WORDS: a check, counted
ok() {
  if eval "$2"; then
    PASS=$((PASS + 1))
    echo "ok   $1"
  else
    FAIL=$((FAIL + 1))
    echo "FAIL $1"
    show
  fi
}
# upto SHELL_WORDS [SECONDS]: until they succeed; returns 1 at the limit
upto() {
  local i
  for ((i = 0; i < ${2:-20}; i++)); do
    eval "$1" && return 0
    sleep 1
  done
  return 1
}
