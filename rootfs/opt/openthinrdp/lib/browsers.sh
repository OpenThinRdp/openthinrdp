# The browsers a device can have (BROWSER): one table for the installer (browser-install.sh), the start of a page
# (browser.sh) and the settings page of the kiosk (kiosk-settings.sh); settings.schema takes the same names (the tests
# check it). Sourced; no other library needed.
# name|label|package (its command too)|architectures|maker's repository (none: Debian)|its key|key format|the name the
# maker's own package gives its list (ours is not added twice)
OTR_BROWSERS='chromium|Chromium|chromium|amd64 arm64||||
firefox|Firefox ESR|firefox-esr|amd64 arm64||||
brave|Brave|brave-browser|amd64 arm64|https://brave-browser-apt-release.s3.brave.com/ stable main|https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg|gpg|brave-browser-release
chrome|Google Chrome|google-chrome-stable|amd64|https://dl.google.com/linux/chrome/deb/ stable main|https://dl.google.com/linux/linux_signing_key.pub|asc|google-chrome
edge|Microsoft Edge|microsoft-edge-stable|amd64|https://packages.microsoft.com/repos/edge stable main|https://packages.microsoft.com/keys/microsoft.asc|asc|microsoft-edge'
# bro NAME FIELD: one field of a browser (label, pkg, arches, repo, key, keyfmt, list); nothing for a name not in the table
bro(){ local n l p a r k f s
  while IFS='|' read -r n l p a r k f s; do
    [ "$n" = "$1" ] || continue
    case "$2" in label) echo "$l" ;; pkg) echo "$p" ;; arches) echo "$a" ;; repo) echo "$r" ;; key) echo "$k" ;; keyfmt) echo "$f" ;; list) echo "$s" ;; esac
    return 0
  done <<< "$OTR_BROWSERS"; return 1; }
# bro_names [ARCH]: the names, in the order of the settings page; with ARCH only the ones its makers build for it
bro_names(){ local n l p a r
  while IFS='|' read -r n l p a r; do [ -z "${1:-}" ] || [[ " $a " == *" $1 "* ]] && echo "$n"; done <<< "$OTR_BROWSERS"; }
