#!/bin/bash
# The browser chosen (BROWSER): installed only on the devices that choose it, from its maker's signed repository
# (Firefox ESR from Debian), kept up to date with the security updates (SECURITY_UPDATES: its repository is added to
# the origins of unattended-upgrades). Only the browser chosen is on a device: no browser is in the image,
# Chromium (the default) is installed when a page first needs it, and removed once another browser is in. Runs as
# root, in the background (browser-policy.sh starts it as a transient unit):
#   browser-install.sh          the browser of the settings installed, the one chosen before removed
#   browser-install.sh status   "<browser>: installed" / "installing" / "failed" / "not available on <architecture>",
#                               "none: ..." without a web page
. /opt/openthinrdp/lib/common.sh
. /opt/openthinrdp/lib/apt.sh
ST=$OTR_LIB/browser-state
K=/usr/share/keyrings
L=/etc/apt/sources.list.d
U=/etc/apt/apt.conf.d/53openthinrdp-browser
# package, architectures, repository and key of each browser: lib/browsers.sh (the maker's list name: theirs is not
# added twice, and their cron jobs that rewrite it are switched off below)
. /opt/openthinrdp/lib/browsers.sh
pkg() { bro "$1" pkg; }
list() { bro "$1" list; }

[ "$1" = status ] && {
  cat "$ST" 2>/dev/null || echo "none: no browser (no web page in the settings)"; exit 0
}
exec 9>/run/openthinrdp-browser.lock
flock -w "${OTR_LOCK_WAIT:-300}" 9 || {
  ev "browser: another install did not finish in time, gave up"; exit 1
}
# no web page in the settings (web button, kiosk page): no browser at all on the device
b=$(cfg BROWSER)
[ -n "$b" ] || b=chromium
web_used || b=none
purge_chromium() {
  local c
  c=$(dpkg-query -W -f='${Package} ${Status}\n' 'chromium*' 2>/dev/null | awk '/ installed$/ {print $1}')
  [ -n "$c" ] && apt_purge $c >/dev/null 2>&1 && ev "browser: Chromium removed ($1)"
}
a=$(otr_arch)
# the browsers of the makers not chosen (all of them without a web page): removed with their repository
for o in $(bro_names); do
  { [ "$o" = "$b" ] || [ "$o" = chromium ]; } && continue
  # Brave brings its key as a package of its own (brave-keyring): it goes with it
  if dpkg -s "$(pkg "$o")" >/dev/null 2>&1; then
    pk=("$(pkg "$o")")
    [ "$o" = brave ] && dpkg -s brave-keyring >/dev/null 2>&1 && pk+=(brave-keyring)
    apt_purge "${pk[@]}" >/dev/null 2>&1
    ev "browser: $o removed"
  fi
  [ -n "$(list "$o")" ] && rm -f "$L/$(list "$o").list" "$K/otr-$o".*
done
if [ "$b" = none ]; then
  rm -f "$U"
  purge_chromium "no web page in the settings"
  echo "none: no browser (no web page in the settings)" >"$ST"; exit 0
fi
if [ "$b" = chromium ]; then
  rm -f "$U"
  "$OTR/need.sh" chromium && echo "chromium: installed" >"$ST" || {
    echo "chromium: failed" >"$ST"; exit 1
  }
  exit 0
fi
[[ " $(bro "$b" arches) " == *" $a "* ]] || {
  echo "$b: not available on $a" >"$ST"
  ev "browser: $b not available on $a"; exit 1
}
dpkg -s "$(pkg "$b")" >/dev/null 2>&1 && [ -s "$ST" ] && grep -q "^$b: installed" "$ST" && exit 0
echo "$b: installing" >"$ST"
ev "browser: installing $b"
src=$(bro "$b" repo)
if [ -n "$src" ]; then
  key=$(bro "$b" key)
  ext=$(bro "$b" keyfmt)
  fetch='import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])'
  timeout 120 python3 -c "$fetch" "$key" "$K/otr-$b.$ext.new" 2>/dev/null || {
    rm -f "$K/otr-$b.$ext.new"
    echo "$b: failed" >"$ST"
    ev "browser: the key of $b could not be fetched"; exit 1
  }
  # the key only when it holds the maker's pinned main keys and nothing else (lib/browsers.sh): apt trusts every key of
  # the file
  bro_key_ok "$b" "$K/otr-$b.$ext.new" || {
    rm -f "$K/otr-$b.$ext.new"
    echo "$b: failed" >"$ST"
    ev "browser: the key of $b is not the one expected (fingerprint)"; exit 1
  }
  mv -f "$K/otr-$b.$ext.new" "$K/otr-$b.$ext" || {
    echo "$b: failed" >"$ST"
    ev "browser: the key of $b could not be put in place"; exit 1
  }
  echo "deb [arch=$a signed-by=$K/otr-$b.$ext] $src" >"$L/$(list "$b").list"
  # Chrome and Edge rewrite their list from a daily job unless told not to (the files are theirs: no other browser reads
  # them)
  if [ "$b" = chrome ] || [ "$b" = edge ]; then
    printf 'repo_add_once="false"\nrepo_reenable_on_distupgrade="false"\n' >"/etc/default/$([ "$b" = chrome ] &&
      echo google-chrome || echo microsoft-edge)"
  fi
  printf 'Unattended-Upgrade::Origins-Pattern {\n        "site=%s";\n};\n' "$(echo "$src" |
    sed -E 's#^https://([^/]+).*#\1#')" >"$U"
else rm -f "$U"; fi
# the lists fetched now when the maker's repository was just added (it has none yet), otherwise when they are old; the
# browser measured before it is installed, as every install of the device (lib/apt.sh)
if [ -n "$src" ]; then apt_update now; else apt_update; fi
why=$(apt_fits "$(pkg "$b")")
if [ -z "$why" ] && apt_install "$(pkg "$b")" >/dev/null 2>&1; then
  echo "$b: installed" >"$ST"
  ev "browser: $b installed"
  # Chromium is of no use any more: another browser is the one of this device
  purge_chromium "$b chosen"
  "$OTR/browser-policy.sh" nostart
else
  echo "$b: failed" >"$ST"
  ev "browser: installing $b failed (${why:-no Internet?}), tried again at the next start"; exit 1
fi
