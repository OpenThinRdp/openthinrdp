# limit=3600
# The 802.1X lab (tests/lab-8021x), wired and Wi-Fi.
scenario() {
  local lab=$ROOT/tests/lab-8021x
  [ -z "$(docker ps -aq -f name='^d1x-')" ] ||
    notrun "the lab's containers (d1x-*) exist already: another run of the lab on this machine"
  sudo -n modprobe -n mac80211_hwsim 2>/dev/null || notrun "no mac80211_hwsim module: the Wi-Fi part cannot run"
  sudo -n "$lab/lab.sh" image || notrun "the lab image could not be built"
  sudo -n "$lab/run.sh" >"$S/lab.log" 2>&1 || {
    grep -E '^FAIL|^lab:' "$S/lab.log"
    fail "802.1X lab: $(tail -1 "$S/lab.log")"
  }
  tail -1 "$S/lab.log"
}
