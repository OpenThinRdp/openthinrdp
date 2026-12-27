# The gate of the signing: make-update.sh -k with the project key signs only a package the release suite passed
# (tests/release/lib/report.py). Sourced by run-tests.sh. Throw-away keys take the place of the project's in a copy.
pq_keys
rm -rf /tmp/gt /tmp/gt-gpg
cp -a /src /tmp/gt
rm -rf /tmp/gt/out
mkdir -m 700 /tmp/gt-gpg
GNUPGHOME=/tmp/gt-gpg gpg --batch --quiet --passphrase '' --quick-gen-key g@example.invalid rsa2048 sign never \
  2>/dev/null
GNUPGHOME=/tmp/gt-gpg gpg --batch --armor --export g@example.invalid \
  >/tmp/gt/rootfs/opt/openthinrdp/keys/openthinrdp-release.asc
cp "$PQ/project.pem" /tmp/gt/rootfs/opt/openthinrdp/keys/openthinrdp-release-mldsa.pem
gtsign() { GT=$(GNUPGHOME=/tmp/gt-gpg /tmp/gt/management/publish/make-update.sh -v "$@" -k g@example.invalid -q \
  "$PQ/project.key" 2>&1);
  }
gtrefused() { exits 1 gtsign "$@" && echo "$GT" | grep -q '^NOT SIGNED: ' &&
  [ ! -e "/tmp/gt/out/update-$1/LATEST.txt.sig" ]; }
# gtreport VERSION [python to spoil it]: a green report of the package of VERSION, made without the key
gtreport() { /tmp/gt/management/publish/make-update.sh -v "$1" >/dev/null 2>&1 &&
  python3 - "$1" "${2:-pass}" <<'PY'
import json, os, re, sys
v, spoil = sys.argv[1], sys.argv[2]
sha = re.search(r'sha256=(\w+)', open('/tmp/gt/out/update-%s/LATEST.txt' % v).read()).group(1)
sys.path.insert(0, '/tmp/gt/tests/release/lib'); sys.dont_write_bytecode = True
import report
names = report.wanted('/tmp/gt/tests/release/scenarios', ['0.4.7'])
r = {'version': v, 'package_sha256': sha, 'complete': True, 'green': True, 'from_versions': ['0.4.7'],
     'scenarios': [{'name': n, 'result': 'pass'} for n in names]}
exec(spoil)
json.dump(r, open('/tmp/gt/out/report-%s.json' % v, 'w'))
PY
}
ok "release gate: no report, nothing signed" 'gtrefused 9.1.0 && echo "$GT" | grep -q "no report"'
ok "release gate: green for this very package (built again, byte for byte): signed" 'gtreport 9.1.1 && sleep 1 &&
  gtsign 9.1.1 && [ -f /tmp/gt/out/update-9.1.1/LATEST.txt.sig ]'
ok "release gate: report of another package refused" 'gtreport 9.1.2 "r[\"package_sha256\"]=\"0\"*64" &&
  gtrefused 9.1.2 && echo "$GT" | grep -q "another package"'
ok "release gate: the report of another version refused" 'gtreport 9.1.9 "r[\"version\"]=\"9.0.0\"" &&
  gtrefused 9.1.9 && echo "$GT" | grep -q "of version 9.0.0"'
ok "release gate: every scenario there and passed, but the report not green: refused" \
  'gtreport 9.1.10 "r[\"green\"]=False" && gtrefused 9.1.10 && echo "$GT" | grep -q "not green"'
ok "release gate: only a part of the suite ran: refused" 'gtreport 9.1.3 "r[\"complete\"]=False" && gtrefused 9.1.3'
ok "release gate: a scenario that did not run counts as failed" \
  'gtreport 9.1.4 "r[\"scenarios\"][0][\"result\"]=\"not run\"" && gtrefused 9.1.4'
ok "release gate: a scenario of the tree missing from the report: refused" 'gtreport 9.1.5 "del r[\"scenarios\"][0]" &&
  gtrefused 9.1.5 && echo "$GT" | grep -q "not run"'
ok "release gate: the update from an old version missing, the other update scenarios there: refused" \
  'gtreport 9.1.7 "r[\"scenarios\"]=[s for s in r[\"scenarios\"] if s[\"name\"] != \"update-0.4.7\"]" &&
  gtrefused 9.1.7 && echo "$GT" | grep -q "update-0.4.7 (not run)"'
ok "release gate: tested with changes not committed: refused" 'gtreport 9.1.8 "r[\"commit\"]=\"abc-dirty\"" &&
  gtrefused 9.1.8 && echo "$GT" | grep -q "not committed"'
ok "release gate: -F signs, and the report keeps the reason" 'gtsign 9.1.6 -F "the test machine is down" &&
  [ -f /tmp/gt/out/update-9.1.6/LATEST.txt.sig ] &&
  grep -q "the test machine is down" /tmp/gt/out/report-9.1.6.json'
rm -rf /tmp/gt /tmp/gt-gpg "${PQ:?}"
