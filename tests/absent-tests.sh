# What a check that looks for nothing is worth (lib-absent.sh), and no such check written the old way. Sourced by
# run-tests.sh (ok).
AB=$(mktemp -d)
echo present >$AB/file
ok "none: green with the pattern not in the file; red with it there, on a file it cannot read" \
  'none absent $AB/file && exits 1 none present $AB/file && exits 1 none absent $AB/no-such-file'
ok "lacks: green on a text without the pattern; red with it there and on no text at all" \
  'lacks text absent && exits 1 lacks text text && exits 1 lacks "" absent'
ok "silent: green on a command that ran and said nothing; red when it says, fails or is not there" \
  'silent true && exits 1 silent echo said && exits 1 silent false && exits 1 silent $AB/no-such-program 2>/dev/null'
ok "refuses: green on 1 with a reason; red on success, on 1 with nothing said, on a crash and on no program" \
  'refuses bash -c "echo no; exit 1" && exits 1 refuses echo yes && exits 1 refuses false &&
  exits 1 refuses python3 -c "raise ValueError" && exits 1 refuses $AB/no-such-program'
dead() { return 255; }
ok "absent: green when the words ran there and ended with 1; red when found, when they cannot look, on a dead channel" \
  'absent "grep -q absent $AB/file" bash -c && exits 1 absent "grep -q present $AB/file" bash -c &&
  exits 1 absent "grep -q absent $AB/no-such-file" bash -c && exits 1 absent "no-such-program" bash -c &&
  exits 1 absent false dead && exits 1 absent false true'
rm -rf "$AB"
# a negated command passes when the command could not run at all, so does a test of an empty "$(...)" ("! ls": a file
# that is not there is what ls looked for)
old_in_tests() {
  grep -nE '(^|&&|\|\||;|\(|\{|'\''|")[[:space:]]*! +[^-[]|\[ -z "\$\(' $(ls /src/tests/*.sh |
    grep -vE '/(lib-)?absent(-tests)?\.sh$') | grep -vE '^[^:]*:[0-9]+:[[:space:]]*#|! ls '
}
ok "tests: nothing is checked by negating a command or by an empty output (none, lacks, silent, exits, refuses)" \
  'old_in_tests; [ $? = 1 ]'
# the scenarios and the labs: nothing of another machine negated here, or read before the check that judges it
old_on_channels() {
  grep -rnE -e '! +(gssh|rssh|vm_ssh|docker|in_device|wifi_state|rdp_session|reached)\b' \
    -e '(eval|gssh|rssh|vm_ssh|in_device) .*(["'\'']|&& |; )! ' \
    -e '(check|need [0-9]+) .*test "\$\((gssh|rssh|docker|session_pid)' \
    /src/tests/release /src/tests/lab-8021x/run.sh /src/tests/net-lab/inside.sh
}
ok "scenarios and labs: no check negated on this side of a channel (absent)" 'old_on_channels; [ $? = 1 ]'
