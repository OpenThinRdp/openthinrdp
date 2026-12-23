# The browsers a device can have (BROWSER): one table for the installer (browser-install.sh), the start of a page
# and the settings page of the kiosk (otr/kiosk); settings.schema takes the same names (the tests check it). Sourced; no
# other library needed. name|label|package (its command too)|architectures|maker's repository (none: Debian)|its key|key
# format|the name the maker's own package gives its list (ours is not added twice)|the fingerprints of the main keys the
# key file may hold (nothing else may be in it)
OTR_BROWSERS='chromium|Chromium|chromium|amd64 arm64|||||
firefox|Firefox ESR|firefox-esr|amd64 arm64|||||
brave|Brave|brave-browser|amd64 arm64|https://brave-browser-apt-release.s3.brave.com/ stable main|https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg|gpg|brave-browser-release|DBF1A116C220B8C7164F98230686B78420038257 47D32A74E9A9E013A4B4926C68D513D36A73CD96 B2A3DCA350E67256740DF904DE4EC67BE4B0DCA0
chrome|Google Chrome|google-chrome-stable|amd64|https://dl.google.com/linux/chrome/deb/ stable main|https://dl.google.com/linux/linux_signing_key.pub|asc|google-chrome|EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796
edge|Microsoft Edge|microsoft-edge-stable|amd64|https://packages.microsoft.com/repos/edge stable main|https://packages.microsoft.com/keys/microsoft.asc|asc|microsoft-edge|BC528686B50D79E339D3721CEB3E94ADBE1229CF'
# bro NAME FIELD: one field of a browser (label, pkg, arches, repo, key, keyfmt, list); nothing for a name not in the
# table
bro() {
  local n l p a r k f s x
  while IFS='|' read -r n l p a r k f s x; do
    [ "$n" = "$1" ] || continue
    case "$2" in
      label) echo "$l" ;;
      pkg) echo "$p" ;;
      arches) echo "$a" ;;
      repo) echo "$r" ;;
      key) echo "$k" ;;
      keyfmt) echo "$f" ;;
      list) echo "$s" ;;
      pins) echo "$x" ;;
    esac
    return 0
  done <<<"$OTR_BROWSERS"; return 1
}
# bro_names [ARCH]: the names, in the order of the settings page; with ARCH only the ones its makers build for it
bro_names() {
  local n l p a r
  while IFS='|' read -r n l p a r; do [ -z "${1:-}" ] || [[ " $a " == *" $1 "* ]] && echo "$n"; done <<<"$OTR_BROWSERS"
}
# bro_key_ok NAME FILE: the key file FILE (as downloaded) holds main keys of the maker's pinned fingerprints (bro NAME
# pins) and no other: apt trusts every key of the file, so one extra key would let another repository sign the browser.
# The fingerprints are read by lib/pgp-fpr.py (the device has no gpg). A maker that rotates its key makes every install
# fail with "not the one expected" until the new fingerprint is added to the pins of that browser here
bro_key_ok() {
  local pins f n=0 bad=0
  pins=" $(bro "$1" pins) "
  [ "$pins" != "  " ] || return 1
  while read -r f; do
    n=$((n + 1))
    [[ $pins == *" $f "* ]] || bad=1
  done < <(python3 "${OTR:-/opt/openthinrdp}/lib/pgp-fpr.py" "$2" 2>/dev/null)
  [ $n -gt 0 ] && [ $bad = 0 ]
}
