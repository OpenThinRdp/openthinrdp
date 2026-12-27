# Each test file runs in a subshell of the common setup (no function, variable, export or cfg_load of one reaches the
# next) and the files it writes are put back after it: a file passes alone and in the whole set for the same reasons.
STATE=/var/tmp/otr-state
STATE_DIRS=(/etc /opt /usr/local /var/lib/openthinrdp /var/log/openthinrdp /boot /home /tmp /run /usr/share/plymouth)
state_save() {
  rm -rf "$STATE"
  mkdir -p "$STATE/root"
  local d
  for d in "${STATE_DIRS[@]}"; do
    [ -e $d ] || continue
    mkdir -p "$STATE/root${d%/*}"
    cp -a "$d" "$STATE/root${d%/*}/"
  done 2>/dev/null
  find "${STATE_DIRS[@]}" 2>/dev/null | sort >$STATE/list
}
# what was not there goes (the deepest first), what was there is as before
state_restore() {
  local d
  find "${STATE_DIRS[@]}" 2>/dev/null | sort | comm -13 "$STATE/list" - | sort -r |
    while IFS= read -r d; do rm -rf -- "$d" 2>/dev/null; done
  for d in "${STATE_DIRS[@]}"; do
    [ -e $STATE/root$d ] && cp -a --remove-destination "$STATE/root$d/." "$d/" 2>/dev/null
  done
  # files the container mounts cannot be replaced: their content
  for d in /etc/hosts /etc/hostname /etc/resolv.conf; do cat "$STATE/root$d" >$d 2>/dev/null; done
}
# t FILE: the file in its own subshell, its counts added; a subshell that ends before them (exit, unbound variable) is a
# failure
run_file() {
  (
    . "/src/tests/$1"
    echo "$PASS $FAIL" >$STATE/counts
  )
  if [ -s $STATE/counts ]; then
    read -r PASS FAIL <$STATE/counts
    rm -f "$STATE/counts"
  else
    FAIL=$((FAIL + 1))
    echo "FAIL: $1 ended before its end"
  fi
  state_restore
}
# x_pkgs PKG...: packages a file installs before it touches anything stay for the files after it, their files in /etc
# too (putting the files back would take those away while dpkg still counts them installed): the state is taken again.
x_pkgs() {
  apt-get install -y -qq --no-install-recommends "$@" >/dev/null 2>&1
  state_save
}
