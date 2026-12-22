# --- the badge on the sign-in screen (ui.py) and around it (kiosk.sh, kiosk-session.sh). Sourced by run-tests.sh.
# A badge counts only while the sign-in screen that asks for it is up.
apt-get install -y -qq --no-install-recommends xvfb xdotool procps python3-gi python3-gi-cairo gir1.2-gtk-3.0 adwaita-icon-theme fonts-dejavu-core >/dev/null 2>&1
BD=$(mktemp -d)
Xvfb :43 -screen 0 1024x768x24 -nolisten tcp >/dev/null 2>&1 & PXB=$!
for _ in $(seq 100); do [ -e /tmp/.X11-unix/X43 ] && break; sleep 0.1; done
export DISPLAY=:43
bwait(){ local _; for _ in $(seq 50); do eval "$1" && return 0; sleep 0.2; done; return 1; }
bfocus(){ bwait 'BW=$(xdotool search --onlyvisible --name . 2>/dev/null | head -1); [ -n "$BW" ]' && xdotool windowfocus --sync "$BW"; sleep 1; }
BLOGIN="--heading=Hello --t-user=User --t-password=Password --t-signin=Go --t-show=Show --t-baduser=Bad --t-hosterror=Host --t-diag=D --t-settings=S --t-power=P --t-restart=R --t-shutdown=O --t-badge=Badge --t-badgepin=Pin"
badge_ui(){ python3 $OTR/ui.py login $BLOGIN --badge-file=$BD/tap "$@" >$BD/out 2>$BD/err & BP=$!; bfocus; }
badge_end(){ alive=1; kill -0 $BP 2>/dev/null || alive=0; kill $BP 2>/dev/null; wait $BP 2>/dev/null; }

# read long before the screen: nobody is at the device now
echo ab12cd34 > $BD/tap; touch -d '1 minute ago' $BD/tap; badge_ui --signin=badge; sleep 1.5; badge_end
ok "sign-in screen: a badge read a minute ago signs nobody in, and is thrown away" '[ $alive = 1 ] && [ ! -s $BD/out ] && [ ! -e $BD/tap ] || { cat $BD/out $BD/err; false; }'
rm -f $BD/tap; badge_ui --signin=badge-pin; echo 11111111 > $BD/tap; sleep 1; echo 22222222 > $BD/tap; sleep 1
xdotool type --delay 30 9999; xdotool key Return; sleep 1; badge_end
ok "sign-in screen: badge-pin: another badge takes the place of the one waiting for its PIN" '[ "$(cat $BD/out)" = "|22222222+9999|" ] || { cat $BD/out $BD/err; false; }'
rm -f $BD/tap; badge_ui --signin=badge-pin --badge-wait=2; echo 11111111 > $BD/tap; sleep 4
xdotool type --delay 30 9999; xdotool key Return; sleep 1; badge_end
ok "sign-in screen: badge-pin: a badge whose PIN does not come is forgotten; a PIN alone sends nothing" '[ $alive = 1 ] && [ ! -s $BD/out ] || { cat $BD/out $BD/err; false; }'

# the buttons of the screens, pressed by their label, tooltip or style inside the program itself (no coordinates): a driver
# that runs ui.py and, one press a second, "row N" selects a row of the list, anything else presses that button
cat > $BD/press.py <<'PY'
import runpy, sys
otr, steps = sys.argv[1], sys.argv[2].split(',')
sys.argv = [otr + '/ui.py'] + sys.argv[3:]; sys.path.insert(0, otr)
import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk, GLib
def walk(w):
    yield w
    if isinstance(w, Gtk.Container):
        for c in w.get_children(): yield from walk(c)
def press():
    step = steps.pop(0)
    for w in (x for top in Gtk.Window.list_toplevels() for x in walk(top)):
        if step.startswith('row ') and isinstance(w, Gtk.ListBox):
            w.select_row(w.get_row_at_index(int(step[4:]))); break
        if isinstance(w, Gtk.Button) and (step in (w.get_label(), w.get_tooltip_text()) or w.get_style_context().has_class(step)):
            w.clicked(); break
    else:
        print('no button ' + step, file=sys.stderr)
    return bool(steps)
GLib.timeout_add(1000, press)
runpy.run_path(sys.argv[0], run_name='__main__')
PY
cr=; for b in D S Screens Web netpill; do
  timeout 10 python3 $BD/press.py $OTR "$b" login $BLOGIN --t-screens=Screens --web=Web --t-net='cable|cable|cable|cable' >/dev/null 2>$BD/err; cr="$cr $?"; done
ok "sign-in screen: the corner buttons end it each with its code: diagnostics 4, settings 3, screens 9, web 7, network 8" '[ "$cr" = " 4 3 9 7 8" ] || { echo "$cr"; cat $BD/err; false; }'
printf '#!/bin/bash\nshift; shift; echo "$*" >> %s/bt.calls\ncase "$1" in scan) printf "AA:BB\\tHeadset\\t1\\nCC:DD\\tMouse\\t0\\n" ;; pair) read -r p; echo "pin $p" >> %s/bt.calls ;; *) echo "not now"; exit 1 ;; esac\n' $BD $BD > $BD/sudo; chmod 755 $BD/sudo
printf 'heading\tBluetooth\npair\tPair\nremove\tRemove\nclose\tClose\npinvalue\t1234\n' > $BD/bt.txt
PATH=$BD:$PATH timeout 20 python3 $BD/press.py $OTR 'row 1,Pair,row 0,Remove,Close' bt < $BD/bt.txt >$BD/out 2>$BD/err; br=$?
ok "Bluetooth page: pair and remove reach bt.sh with the device chosen (and the PIN to pair), the list is searched again, Close ends with 11" \
  '[ $br = 11 ] && [ "$(tr "\n" ";" < $BD/bt.calls)" = "scan;pair CC:DD;pin 1234;scan;remove AA:BB;" ] || { echo $br; cat $BD/bt.calls $BD/err; false; }'
kill $PXB 2>/dev/null; wait $PXB 2>/dev/null; unset DISPLAY

# the kiosk: what it leaves in the file of the badge when it draws the sign-in screen, when the desktop comes up and
# when a session ended for a badge
(
  kload; otr_lang_load $OTR/lang/en.txt; printf 'SIGNIN=badge\n' > $OTR_CONF; cfg_load
  signin_ui(){ SIGNIN_UI=$SU; SIGNIN_FIXED=0; }; badge_watch(){ :; }; ipv4(){ :; }; conn_hosts(){ :; }; screens_offered(){ return 1; }
  ui(){ cat $BADGE_TAP > $BD/seen 2>/dev/null; return 5; }; ev(){ :; }; GREETER=1; KSTOPPED=1; AUTO=0; PWASK=0
  SU=badge
  echo 1111 > $BADGE_TAP; rm -f $BADGE_NEXT $BD/seen; sign_in_screen; cp $BD/seen $BD/k.old
  echo 1111 > $BADGE_TAP; echo 2222 > $BADGE_NEXT; rm -f $BD/seen; sign_in_screen; cp $BD/seen $BD/k.next
  # the desktop up: a badge read while connecting is gone
  pointer_show(){ :; }; usb_corner(){ :; }; remember_ok(){ :; }; t10(){ :; }; tenths(){ echo 0; }
  echo 3333 > $BADGE_TAP; SIGNIN_KIND=cert U=u B=b now=10 t0=0 t1="" t2="" mode=""; sw_window_up >/dev/null; wait
  [ -e $BADGE_TAP ] && echo there > $BD/k.up || echo gone > $BD/k.up
  # a session ended for a badge: that badge signs in next, its time counted from now
  duration(){ echo 1m; }; echo 4444 > $BADGE_NEXT; touch -d '1 minute ago' $BADGE_NEXT; echo badge > $OTR_KRUN/kiosk.signinleft
  rm -f $OTR_KRUN/kiosk.cancel $OTR_KRUN/kiosk.disconnect; d=60 ec=0 U=u; session_ended_here; echo "$? $(( $(date +%s) - $(stat -c %Y $BADGE_NEXT) < 5 ))" > $BD/k.end
  rm -f $BADGE_TAP $BADGE_NEXT $OTR_KRUN/kiosk.desktop
)
ok "kiosk: a badge read before the sign-in screen is drawn is thrown away; the one that ended the last session signs in" '[ -e $BD/k.old ] && [ ! -s $BD/k.old ] && [ "$(cat $BD/k.next)" = 2222 ]'
ok "kiosk: a badge read while connecting does not end the desktop that comes up" '[ "$(cat $BD/k.up)" = gone ]'
ok "kiosk: a session left for a badge: that badge is fresh for the next screen" '[ "$(cat $BD/k.end)" = "25 1" ]'
rm -rf $BD
