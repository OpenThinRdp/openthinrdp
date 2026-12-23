# The settings checked from settings.schema as save-config.sh checked them by hand before: the same values
# give the same result (the values as stored, or the same messages, exit code included). Sourced by run-tests.sh when
# OTR_COMPARE_OLD names the save-config.sh of before; not part of the usual run (it needs that file).
#   docker run --rm -e OTR_COMPARE_OLD=/src/old/save-config.sh -v "$PWD":/src:ro debian:trixie bash /src/tests/run-tests.sh
OLD=$OTR_COMPARE_OLD
[ -f "$OLD" ] || {
  echo "FAIL: compare: $OLD missing"
  FAIL=$((FAIL + 1)); return 0
}
CMPD=$(mktemp -d)
cp "$OLD" "$CMPD/old.sh"
chmod +x "$CMPD/old.sh"
: >$OTR_CONF
: >$OTR_SITE
# the keys of the schema the device checks by itself (choice, onoff, int, text, a pattern with its message)
GK=$(awk '/^[A-Z]/ { if ($2 ~ /^(choice|onoff|int|text)$/ || ($3 ~ /^V_/)) print $1 }' $OTR/settings.schema)
VALS=('' x X on ON yes sì si Off off 0 1 -1 9 09 10 4 5 120 121 600 601 3600 3601 1440 1441 999999 auto UDP tcp dischi
  elenco list wg ovpn ts portale chrome chromium firefox-esr google-chrome microsoft-edge brave edge eap-tls peap tls folder
  cartella nessuno sito site richiesta required chiedi vraag ask errori fouten spento errors full uit nodomain gruppo dominio
  rileva detect '#1b2733' '#12345' 'http://a.b/x' 'https://intranet.example.test:8443/p?q=1' 'https://x y' 'a<b' 'a"b' "it's"
  'tsv://MS Terminal Services Plugin.1.X' 'progressive,AVC420:off' '0x00000409' '0x0409' '/opt/x.png' '/x.jpg' us it Us de-ch
  'EXAMPLE\user' 'u@example.test' 'bad user' '//srv/share' '\\srv\share$' 'srv' 'grp-1' 'g/1' '12:30' '24:00' '7:00'
  'a.b.c' 'a-' '-a' 'a.' 'a..b' '*' '$(id)' 'OpenThinRdp/openthinrdp' 'a/b/c' 'host/pc1.example.test' 'PC1$' '/fs:/tmp'
  "$(printf 'x%.0s' $(seq 1 201))" "$(printf 'x%.0s' $(seq 1 200))")
cmp1() {
  local o n
  o=$(
    "$CMPD/old.sh" "$1" --print 2>&1
    echo "exit $?"
  )
  n=$(
    $OTR/save-config.sh "$1" --print 2>&1
    echo "exit $?"
  )
  [ "$(sort <<<"$o")" = "$(sort <<<"$n")" ] && return 0
  echo "  differs for: $(tr '\n' ' ' <"$1" | cut -c1-200)"
  diff <(sort <<<"$o") <(sort <<<"$n") | head -6; return 1
}
# every value for all the keys at once, then each key alone with each value
D=0
N=0
for v in "${VALS[@]}"; do
  f=$CMPD/in
  : >$f
  for k in $GK; do printf '%s=%s\n' "$k" "$v" >>$f; done
  N=$((N + 1))
  cmp1 $f || D=$((D + 1))
done
for k in $GK; do for v in "${VALS[@]}"; do
  printf '%s=%s\n' "$k" "$v" >$CMPD/in1
  N=$((N + 1))
  cmp1 $CMPD/in1 || D=$((D + 1))
done; done
ok "settings.schema: the old save-config.sh and the new give the same result for $N inputs" '[ $D = 0 ]'
rm -rf "$CMPD"
: >$OTR_CONF
: >$OTR_SITE
