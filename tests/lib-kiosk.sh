# The kiosk with stand-ins, for the tests of more than one file (kiosk-tests.sh, versions-tests.sh).
# session() as the kiosk runs it, with stand-ins for what it calls: connect leaves the flag the case names (the way
# the watchers of the session do) and ends with the exit code of the case, once per attempt (counted in a file).
# sess_case FLAGS EC [PREFLAGS]: prints "<return of session> <attempts>"
sess_case(){ ( cf=$1 ce=$2; kload; rm -f $OTR_KRUN/kiosk.* /tmp/sess.n; : > $OTR_EVENTS; HASUDP=0
    net_ok(){ :; }; wake_pc(){ :; }; pick_broker(){ echo b.example.test; }; frdp_caps(){ :; }; settings_load(){ :; }
    session_watch(){ :; }; session_screen(){ cat > /dev/null; }; pointer_idle_hide(){ :; }; quality_event(){ :; }; shell_learn(){ :; }
    sleep(){ :; }; sudo(){ :; }
    connect(){ echo x >> /tmp/sess.n; for f in $cf; do : > $OTR_KRUN/kiosk.$f; done; return $ce; }
    for f in $3; do : > $OTR_KRUN/kiosk.$f; done
    session u p > /dev/null 2>&1; echo "$? $(wc -l < /tmp/sess.n)" ); }
# FreeRDP as connect starts it: on its command line only /args-from:fd:3, its arguments in that pipe one per line
# up to an empty one (client/common/cmdline.c, args_from_fp). The stand-in keeps the two apart: frdp.argv, frdp.args
frdp(){
  xfreerdp3(){ local l me; printf '%s\n' "$@" > /tmp/frdp.argv; : > /tmp/frdp.args
    # where its input and its output go (no console to ask on, the log of the session)
    me=$BASHPID; l=$(readlink /proc/$me/fd/0); echo "$l" > /tmp/frdp.stdin; l=$(readlink /proc/$me/fd/1); echo "$l" > /tmp/frdp.stdout; cp $OTR_KRUN/kiosk.user /tmp/frdp.user 2>/dev/null || rm -f /tmp/frdp.user
    [ "$*" = /args-from:fd:3 ] && while IFS= read -r l <&3 && [ -n "$l" ]; do printf '%s\n' "$l" >> /tmp/frdp.args; done
    echo "${WLOG_FILTER:-}" > /tmp/frdp.wlog; return 0; }
  # FreeRDP starts through setsid (no console) and stdbuf (its log line by line): here they run the stand-in
  setsid(){ echo "$*" > /tmp/frdp.setsid; [ "$1" = -w ] && shift; "$@"; }
  stdbuf(){ echo "$*" > /tmp/frdp.stdbuf; [ "$1" = -oL ] && shift; "$@"; }; }
# two brokers behind the alias rdbroker.example.test, in /etc/hosts (run-tests.sh puts it back after the file)
broker_hosts(){ printf '%s\n' '10.9.9.1 broker1.example.test broker1' '10.9.9.2 broker2.example.test broker2' \
  '10.9.9.1 rdbroker.example.test' '10.9.9.2 rdbroker.example.test' >> /etc/hosts; }
# ip with a default route ($RT) and addresses ($AD) of the test
nf(){ ip(){ case "$*" in "-4 route show default") [ -z "$RT" ] || echo "$RT" ;; "-4 -o addr show scope global"|"-4 -o addr show dev eth0") [ -z "$AD" ] || echo "$AD" ;; esac; }; }
