# PROXY on a device, with the apt of Debian: through a proxy that asks for a password (NTLM, signed in by the relay),
# the exceptions straight, the password nowhere it is read by others. Sourced by run-tests.sh (ok, $OTR).
PX=$(mktemp -d)
chmod 755 "$PX" # apt runs what fetches as its own user
cp "$OTR_CONF" /tmp/proxy.conf.keep
# a repository with nothing in it, known by a name that only the proxy leads to
PXA=$(dpkg --print-architecture)
mkdir -p "$PX/www/debian/dists/t/main/binary-$PXA"
: >"$PX/www/debian/dists/t/main/binary-$PXA/Packages"
(cd "$PX/www/debian/dists/t" && {
  printf 'Suite: t\nCodename: t\nComponents: main\nArchitectures: %s\nSHA256:\n' "$PXA"
  printf ' %s 0 main/binary-%s/Packages\n' "$(sha256sum "main/binary-$PXA/Packages" | cut -c1-64)" "$PXA"
} >Release)
python3 -m http.server 18341 --bind 127.0.0.1 --directory "$PX/www" >/dev/null 2>&1 &
PXW=$!
PYTHONPATH=$OTR PROXY_SCHEME=NTLM PROXY_LOGIN='TEST\otr:p@ss/w' python3 /src/tests/python/proxy_room.py 18342 "$PX/proxy.log" apt.example.test=18341 &
PXP=$!
until_true '(exec 3<>/dev/tcp/127.0.0.1/18341) 2>/dev/null && (exec 3<>/dev/tcp/127.0.0.1/18342) 2>/dev/null'
echo "deb [trusted=yes] http://apt.example.test/debian t main" >"$PX/sources.list"
chmod 644 "$PX/sources.list"
px_apt() {
  : >"$PX/proxy.log"
  apt-get -o "Dir::Etc::sourcelist=$PX/sources.list" -o Dir::Etc::sourceparts=- -o "Dir::State::lists=$PX/lists" \
    -o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache= -o APT::Sandbox::User=_apt \
    -o APT::Update::Error-Mode=any update >"$PX/apt.log" 2>&1
}
mkdir -p "$PX/lists/partial"
px_apply() {
  PYTHONPATH=$OTR python3 -c 'from otr import apply, conf; apply.proxy_of_the_site(apply.Run(conf.Layers(), False))'
}
px_save() {
  printf '%s\n' "$@" >"$PX/given"
  "$OTR/save-config.sh" "$PX/given" >"$PX/saved" 2>&1
}
ok "proxy: without PROXY apt is as it was, and writes no file of its own" \
  'px_apply && [ ! -e /etc/apt/apt.conf.d/55openthinrdp-proxy ] && exits 100 px_apt && none . "$PX/proxy.log"'
ok "proxy: a PROXY that is none is refused, the settings stay" \
  'exits 1 px_save PROXY=https://127.0.0.1:18342 && exits 1 px_save PROXY=127.0.0.1 &&
    exits 1 px_save "PROXY=a b:1" && exits 1 px_save "PROXY_EXCEPT=x\$(id)" && none "^PROXY=." "$OTR_CONF"'
ok "proxy: a password written in PROXY is refused" 'exits 1 px_save "PROXY=otr:p%40ss@127.0.0.1:18342"'
ok "proxy: PROXY and its password saved, the password in a file of root alone" \
  'px_save "PROXY=TEST\otr@127.0.0.1:18342" "PROXY_PASSWORD=p@ss/w" && [ "$(cfg PROXY)" = "TEST\otr@127.0.0.1:18342" ] &&
    [ "$(cat /etc/openthinrdp/proxy-password)" = "p@ss/w" ] &&
    [ "$(stat -c %a /etc/openthinrdp/proxy-password)" = 600 ] && none "p@ss" "$OTR_CONF"'
"$OTR/run" proxy_relay >"$PX/relay.log" 2>&1 &
PXR=$!
until_true '(exec 3<>/dev/tcp/127.0.0.1/18128) 2>/dev/null'
px_apply >/dev/null 2>&1
ok "proxy: apt of Debian goes through it, signed in by the relay" \
  'px_apt && grep -q "^GET apt.example.test/debian/dists/t/Release" "$PX/proxy.log"'
ok "proxy: the file apt reads holds no password" 'none "p@ss" /etc/apt/apt.conf.d/55openthinrdp-proxy'
px_save "PROXY_EXCEPT=example.test" >/dev/null
ok "proxy: what PROXY_EXCEPT names goes straight" 'exits 100 px_apt && none . "$PX/proxy.log"'
px_save PROXY_EXCEPT= PROXY_PASSWORD=s3cr3t-word >/dev/null
ok "proxy: a wrong password is refused by it" 'exits 100 px_apt && grep -q ^407 "$PX/proxy.log"'
reportrun
ok "proxy: the status says the proxy without its password, and whether the Internet answers" \
  'grep -qF "CFG_PROXY=TEST\otr@127.0.0.1:18342" /run/openthinrdp-status.txt &&
    grep -q "^INTERNET=proxy-auth$" /run/openthinrdp-status.txt && none s3cr3t-word /run/openthinrdp-status.txt'
ok "proxy: the diagnostics file holds no password" \
  '[ "$(printf "PROXY=otr:s3cr3t-word@h:1\nPROXY_PASSWORD=s3cr3t-word\n" | PYTHONPATH=$OTR python3 -c "import sys
from otr.health import bundle; print(bundle.redact(sys.stdin.read()), end=\"\")" | tr "\n" " ")" \
    = "PROXY=otr:(removed)@h:1 PROXY_PASSWORD=(removed) " ]'
ok "proxy: the events say what the proxy does, once, and no password" \
  'grep -q "proxy 127.0.0.1:18342 asks for a user name" $OTR_EVENTS && none "s3cr3t-word" $OTR_EVENTS'
px_save PROXY= >/dev/null
px_apply >/dev/null 2>&1
ok "proxy: taken away, apt has no file of it any more, and the password is forgotten" \
  '[ ! -e /etc/apt/apt.conf.d/55openthinrdp-proxy ] && [ ! -e /etc/openthinrdp/proxy-password ]'
kill "$PXW" "$PXP" "$PXR"
wait "$PXW" "$PXP" "$PXR" 2>/dev/null
cp /tmp/proxy.conf.keep "$OTR_CONF"
rm -rf "$PX" /var/lib/openthinrdp/internet /var/lib/openthinrdp/proxy-said /etc/systemd/system/tailscaled.service.d
