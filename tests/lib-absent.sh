# That something is NOT there, is not said or is refused passes only once it could be looked at: a program that died, a
# file that cannot be read or a channel that does not answer are failures, never "nothing found". Sourced by
# run-tests.sh, lib-checks.sh (the labs) and release/lib/common.sh (the scenarios).
# none GREP_ARGS...: grep looked and found nothing (1; 2 is a file it cannot read)
none() {
  grep -q "$@" 2>/dev/null
  [ $? = 1 ]
}
# lacks TEXT GREP_ARGS...: there is a text, and the pattern is not in it
lacks() {
  local text=$1; shift
  [ -n "$text" ] && none "$@" <<<"$text"
}
# silent COMMAND...: it ran to its end and said nothing
silent() {
  local said
  said=$("$@") || return 1
  [ -z "$said" ]
}
# exits CODE COMMAND...: it ended with exactly CODE (127 is a program that is not there)
exits() {
  local want=$1; shift
  "$@"
  [ $? = "$want" ]
}
# refuses COMMAND...: it answered no: it ended with 1 and said why (a crash of Python ends with 1 too: its trace)
refuses() {
  local said
  said=$("$@" 2>&1)
  [ $? = 1 ] && [ -n "$said" ] && [[ $said != *Traceback* ]]
}
# absent WORDS CHANNEL...: the shell WORDS ran on the other side of CHANNEL, which takes them as its last word (gssh,
# docker exec NAME sh -c, bash -c), and ended there with 1: the answer comes from there, so a dead channel is no answer
absent() {
  local words=$1; shift
  [ "$("$@" "{ $words; } >/dev/null 2>&1; echo \$?" 2>/dev/null)" = 1 ]
}
