# The checks of the scenarios of the release suite (tests/release, which only a machine with KVM runs): each scenario run
# whole against fakes. Sourced by run-tests.sh (ok).
WORLD=/src/tests/fixtures/release-world.sh
for f in /src/tests/release/scenarios/*.sh; do
  n=$(basename $f)
  ok "release scenario $n: passes on the right answers, no check of it is green on a dead channel" 'bash $WORLD $n'
  ok "release scenario $n: with every channel dead it does not pass" 'DEAD=1 bash $WORLD $n >/dev/null; [ $? != 0 ]'
done
