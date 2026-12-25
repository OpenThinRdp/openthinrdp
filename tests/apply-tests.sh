# Tests of apply (the real one: run-tests.sh replaces it with a no-op for the other tests) and of the locks with a
# time limit of the scripts that run one at a time. Sourced by run-tests.sh, last: apply writes the system files of
# the container (network, SSH, udev rules) and this file puts back what it can. The commands that act on the system are
# fakes in a directory at the front of PATH: each logs its arguments, the systemctl keeps a state (what is enabled and
# running), so a second run finds the system as the first left it.
AO=/src/rootfs/opt/openthinrdp
AS=$(mktemp -d)
AB=$AS/bin
AST=$AS/state
AL=$AS/calls
mkdir -p "$AB" "$AST"
: >"$AL"
for c in ifup ifdown dhcpcd udevadm chattr setupcon passwd update-ca-certificates; do
  printf '#!/bin/sh\necho "%s $*" >> %s\n' "$c" "$AL" >"$AB/$c"
done
# a login that is not an empty password: nothing for apply to lock
printf '#!/bin/sh\necho "passwd $*" >> %s\necho "kiosk L 2024-01-01 0 99999 7 -1"\n' "$AL" >"$AB/passwd"
printf '#!/bin/sh\necho "ssh-keygen $*" >> %s\nmkdir -p /etc/ssh; touch /etc/ssh/ssh_host_ed25519_key\n' "$AL" \
  >"$AB/ssh-keygen"
cat >"$AB/systemctl" <<EOF
#!/bin/sh
echo "systemctl \$*" >> $AL
verb=\$1; shift
for last; do :; done
case \$verb in
  is-enabled) [ -e "$AST/en.\$last" ] && echo enabled || { echo disabled; exit 1; } ;;
  is-active) [ -e "$AST/ac.\$last" ] ;;
  enable) touch "$AST/en.\$last" ;;
  disable) rm -f "$AST/en.\$last" ;;
  start) touch "$AST/ac.\$last" ;;
  stop) rm -f "$AST/ac.\$last" ;;
esac
exit \$?
EOF
printf '#!/bin/sh\necho "$*" >> %s\n' "$AS/units" >"$AB/systemd-run"
chmod +x "$AB"/*
# the background parts apply starts (vpn.sh, dot1x.sh) have to finish before the calls are counted
apply_wait() { for _ in $(seq 100); do
  pgrep -f "$OTR/(vpn|dot1x)[.]sh|$OTR/run net[.](vpn|dot1x)" >/dev/null || return 0
  sleep 0.2
done; }
apply_run() {
  PATH=$AB:$PATH "$AO/run" apply "$@" >/dev/null 2>&1
  apply_wait
}
# the calls that only ask (what is enabled, running, the state of the account)
AQ="^(systemctl (is-enabled|is-active|show|list-units) |passwd -S )"
# what apply writes, as it was
A_HAD_NET=0
[ -d /etc/network ] && A_HAD_NET=1
mkdir -p /etc/network/interfaces.d
A_HAD_SSH=0
[ -d /etc/ssh ] && A_HAD_SSH=1
mkdir -p /etc/ssh/sshd_config.d
for f in /etc/network/interfaces /etc/default/keyboard; do cp -a "$f" "$AS/keep.${f//\//_}" 2>/dev/null; done
cp -a "$OTR_CONF" "$AS/conf.keep" 2>/dev/null
cp -a "$OTR_ETC/authorized_keys" "$AS/keys.keep" 2>/dev/null
printf 'SSH=on\nREPORT_INTERVAL=5\nUSB_MODE=all\n' >"$OTR_CONF"
echo "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDummyKeyForTheTestOnlyxxxxxxxxxxxxxxxxxxxxx test" >"$OTR_ETC/authorized_keys"
: >"$AL"
apply_run boot
cp "$AL" "$AS/run1"
ok "apply boot (first run): the system follows the settings: SSH on and started, udev rules loaded, report drop-in" \
  'grep -qx "systemctl enable ssh" "$AS/run1" &&
  grep -qx "systemctl start --no-block ssh" "$AS/run1" && grep -q "^udevadm control --reload" "$AS/run1" &&
  grep -qx "OnUnitActiveSec=5min" /etc/systemd/system/openthinrdp-report.timer.d/interval.conf &&
    [ -s /etc/udev/rules.d/71-openthinrdp-usb-whole.rules ]'
ok "apply: the tunnel is set by a unit of its own (a child would end with the service that ran apply)" \
  'grep -q -- "--collect .*run net.vpn apply" "$AS/units"'
# the clock of the files stood back: what the second run writes is newer than the marker, without waiting
find /etc -xdev -type f -exec touch -d 2000-01-01 {} +
touch -d 2000-01-02 "$AS/marker"
: >"$AL"
apply_run boot
cp "$AL" "$AS/run2"
ok "apply boot (second run, same settings): no enable, disable, start, stop, restart, daemon-reload or anything" \
  '! grep -vE "$AQ" "$AS/run2" | grep -q .'
ok "apply boot (second run, same settings): not one file of /etc rewritten" \
  '[ -z "$(find /etc -xdev -type f -newer "$AS/marker" 2>/dev/null)" ]'
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\n' >"$OTR_CONF"
: >"$AL"
apply_run boot
cp "$AL" "$AS/run3"
ok "apply boot: one setting changed (REPORT_INTERVAL): exactly one daemon-reload, the new interval, nothing else" \
  '[ "$(grep -c "^systemctl daemon-reload" "$AS/run3")" = 1 ] &&
  grep -qx "OnUnitActiveSec=10min" /etc/systemd/system/openthinrdp-report.timer.d/interval.conf &&
    ! grep -vE "$AQ|^systemctl daemon-reload" "$AS/run3" | grep -q .'
# USB_REDIRECT goes into a udev rule that root runs: only vendor:product ids get in, a value with a quote or another key
# is left out
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nUSB_REDIRECT=abcd:0001 1234:00"x 5678:0002",RUN+="/tmp/x"\n' \
  >"$OTR_CONF"
: >"$OTR_EVENTS"
apply_run boot
ok "apply: only vendor:product ids of USB_REDIRECT reach the udev rule, anything else is left out and said" \
  'grep -q "idVendor}==\"abcd\", ATTRS{idProduct}==\"0001\"" /etc/udev/rules.d/71-openthinrdp-usb-whole.rules &&
  ! grep -q "RUN\|1234\|5678" /etc/udev/rules.d/71-openthinrdp-usb-whole.rules &&
    grep -q "USB: .* is not a vendor:product id" "$OTR_EVENTS"'
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\n' >"$OTR_CONF"
apply_run boot
# the anonymous data switched off: the stable id is deleted by apply at once; on (or errors only, or a beta feature
# keeping them on) it stays
AID=11111111-2222-4333-8444-555555555555
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nANON_STATS=errors\n' >"$OTR_CONF"
echo $AID >$OTR_LIB/anon-id
apply_run boot
[ "$(cat $OTR_LIB/anon-id 2>/dev/null)" = $AID ]
an_kept=$?
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nANON_STATS=off\nSIGNIN=pin\n' >"$OTR_CONF"
apply_run boot
[ "$(cat $OTR_LIB/anon-id 2>/dev/null)" = $AID ]
an_beta=$?
printf 'SSH=on\nREPORT_INTERVAL=10\nUSB_MODE=all\nANON_STATS=off\n' >"$OTR_CONF"
mkdir -p /run/openthinrdp/stats
echo $AID >/run/openthinrdp/stats/anon-id
apply_run boot
[ ! -e $OTR_LIB/anon-id ] && [ ! -e /run/openthinrdp/stats/anon-id ]
an_gone=$?
ok "apply: the anonymous id goes the moment the data are switched off, and stays while they are on" '[ $an_kept = 0 ] &&
  [ $an_beta = 0 ] && [ $an_gone = 0 ]'
# the settings back to the ones before, the files of the system as they were
rm -rf /etc/systemd/system/openthinrdp-report.timer.d /etc/udev/rules.d/71-openthinrdp-usb-whole.rules \
  /etc/systemd/timesyncd.conf.d/openthinrdp.conf /etc/ssh/sshd_config.d/openthinrdp.conf /etc/ssh/ssh_host_ed25519_key
for f in /etc/network/interfaces /etc/default/keyboard; do
  rm -f "$f"
  [ ! -f "$AS/keep.${f//\//_}" ] || cp -a "$AS/keep.${f//\//_}" "$f"
done
[ $A_HAD_NET = 1 ] || rm -rf /etc/network
[ $A_HAD_SSH = 1 ] || rm -rf /etc/ssh
if [ -f "$AS/conf.keep" ]; then cp -a "$AS/conf.keep" "$OTR_CONF"; else : >"$OTR_CONF"; fi
if [ -f "$AS/keys.keep" ]; then cp -a "$AS/keys.keep" "$OTR_ETC/authorized_keys"; else rm -f "$OTR_ETC/authorized_keys";
  fi

# --- the locks have a time limit: a run that cannot get its lock in time says so in the events and ends, it does not
# wait for ever behind one that is stuck. The limit is LOCK_WAIT of each program: 1 s here.
mkdir -p /run/openthinrdp/vpn
lock_gives_up() { # LOCKFILE FD COMMAND...: the lock held by another process; the command has to end by itself, failed
  local lf=$1 fd=$2 t0 rc; shift 2
  (
    eval "exec $fd>\"\$lf\""
    flock "$fd"
    : >"$AS/held"
    exec sleep 60
  ) &
  local hp=$!
  until_true '[ -e "$AS/held" ]'
  : >"$OTR_EVENTS"
  t0=$SECONDS
  PATH=$AB:$PATH "$@" >/dev/null 2>&1
  rc=$?
  kill "$hp" 2>/dev/null
  wait "$hp" 2>/dev/null
  rm -f "$AS/held"
  [ $rc != 0 ] && [ $((SECONDS - t0)) -lt 30 ]
}
const $OTR/otr/apply.py LOCK_WAIT 1
const $OTR/otr/net/tunnel.py LOCK_WAIT 1
ok "apply: a lock held by another run is waited for within the limit, then it gives up and says so" \
  'lock_gives_up /run/openthinrdp-apply.lock 7 "$OTR/run.real" apply boot && grep -q "apply: .*gave up" $OTR_EVENTS'
ok "vpn.sh apply: the lock of the tunnel held, it gives up and says so" \
  'lock_gives_up /run/openthinrdp/vpn/lock 7 sh $OTR/vpn.sh apply && grep -q "VPN: .*gave up" $OTR_EVENTS'
ok "vpn.sh apply: a lock nobody holds is taken at once, the run goes on" \
  '( PATH=$AB:$PATH sh $OTR/vpn.sh apply; [ $? = 0 ] ) >/dev/null 2>&1'
const_back $OTR/otr/apply.py $OTR/otr/net/tunnel.py
: >"$OTR_EVENTS"
rm -rf "$AS"
