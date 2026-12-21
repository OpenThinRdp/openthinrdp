# The Wi-Fi page of the kiosk (ui.py wifi), used as a person uses it: on a real X server (Xvfb, of this container
# only), with clicks and keys, and a wifi.sh stand-in that says what the page asked of it. Sourced by run-tests.sh
# (ok, $OTR). The positions are those of the page on a 1024x768 screen.
apt-get install -y -qq --no-install-recommends xvfb xdotool python3-gi python3-gi-cairo gir1.2-gtk-3.0 adwaita-icon-theme fonts-dejavu-core >/dev/null 2>&1
WPD=$(mktemp -d); mkdir $WPD/bin
# sudo -n /opt/openthinrdp/wifi.sh ... reaches the stand-in: three networks around, two saved (one of the settings,
# one added here and not around); Ufficio is no longer around once $WPD/gone exists
cat > $WPD/bin/sudo <<EOF
#!/bin/bash
[ "\$1" = -n ] && shift; [ "\$1" = $OTR/wifi.sh ] && { shift; exec $WPD/wifi.sh "\$@"; }; exec "\$@"
EOF
cat > $WPD/wifi.sh <<EOF
#!/bin/bash
case \$1 in
scan) echo scan >> $WPD/scans; [ -f $WPD/gone ] || printf -- '-45\tpsk\tUfficio\n'; printf -- '-70\topen\tOspiti\n-80\teap\tAzienda\n';;
known) [ -f $WPD/added ] && printf 'personal\tUfficio\n'; printf 'main\tAzienda\npersonal\tVecchia\n';;
connect) read -r s; read -r p; read -r pin; echo "\$s|\$p|\$pin" > $WPD/conn; echo "step stop"; echo "step dhcp"; touch $WPD/added; echo "result added 192.168.1.50";;
forget) read -r s; read -r pin; echo "\$s|\$pin" > $WPD/forgot; rm -f $WPD/added; echo "result forgotten";;
esac
EOF
chmod +x $WPD/bin/sudo $WPD/wifi.sh
# the texts as kiosk-settings.sh passes them, in English
wptx(){ local t; t=$(sed -n "s/^$2 = //p" $OTR/lang/en.txt | head -1); [ -n "$t" ] || echo "ERROR: the text $2 is not in the English texts" >&2; printf "%s\t%s\n" "$1" "$t"; }
{ wptx heading F_WIFI; wptx status_wifi WP_ST_WIFI; wptx status_wired WP_ST_WIRED; wptx status_none WP_ST_NONE; wptx list WP_LIST
  wptx refresh WP_REFRESH; wptx scanning WP_SCANNING; wptx nonefound WP_NONEFOUND; wptx choose WP_CHOOSE; wptx chosen WP_CHOSEN
  wptx password PASSWORD; wptx show WP_SHOW; wptx connect CONNECT; wptx close CLOSE; wptx current WP_CURRENT; wptx sec_psk WP_SEC_PSK
  wptx sec_eap WP_SEC_EAP; wptx sec_open WP_SEC_OPEN; wptx step_stop WP_STEP_STOP; wptx step_dhcp WP_STEP_DHCP; wptx ok WP_OK
  wptx added WP_ADDED; wptx forget WP_FORGET; wptx forgotten WP_FORGOTTEN; wptx away WP_AWAY; wptx known_main WP_KNOWN_MAIN
  wptx known_personal WP_KNOWN_PERSONAL; wptx pin PIN_WRONG; printf 'pinvalue\t1234\n'; } > $WPD/texts
Xvfb :38 -screen 0 1024x768x24 -nolisten tcp >/dev/null 2>&1 & WPX=$!
for _ in $(seq 100); do [ -e /tmp/.X11-unix/X38 ] && break; sleep 0.1; done
export DISPLAY=:38
# wpwait CONDITION: up to 10 s for it
wpwait(){ local _; for _ in $(seq 50); do eval "$1" && return 0; sleep 0.2; done; return 1; }
wpclick(){ xdotool mousemove "$1" "$2" click 1; sleep 0.5; }
PATH=$WPD/bin:$PATH python3 $OTR/ui.py wifi --heading=Wi-Fi < $WPD/texts > $WPD/out 2> $WPD/err & WPP=$!
# the window, given the keyboard (there is no window manager to do it), and the first search done
wpwait 'WPW=$(xdotool search --onlyvisible --name . 2>/dev/null | head -1); [ -n "$WPW" ]' && xdotool windowfocus --sync "$WPW"; sleep 2
# Ufficio chosen with a password, then gone at the next search: chosen no more, so Connect joins nothing
wpclick 236 230; wpclick 470 584; xdotool type --delay 20 altra-password
touch $WPD/gone; wpclick 811 170; sleep 2; wpclick 805 667; sleep 1
ok "Wi-Fi page: a network chosen that a new search no longer finds is chosen no more, so Connect does not join it (the page ran: its window, two searches)" 'command -v xdotool >/dev/null && [ -e /tmp/.X11-unix/X38 ] && [ -n "$WPW" ] && kill -0 $WPP && [ "$(wc -l < $WPD/scans)" -ge 2 ] && [ ! -e $WPD/conn ]'
# back again: Ufficio chosen, its password typed, Connect
rm -f $WPD/gone; wpclick 811 170; sleep 2
wpclick 236 230; wpclick 470 584; xdotool type --delay 20 parola-segreta; wpclick 805 667
wpwait '[ -s $WPD/conn ]'; sleep 1
ok "Wi-Fi page: the network chosen, its password and the PIN of the settings reach wifi.sh connect" '[ "$(cat $WPD/conn 2>/dev/null)" = "Ufficio|parola-segreta|1234" ]'
# Forget, right after the network was added (it stays marked after the list is drawn again)
wpclick 205 667; wpwait '[ -s $WPD/forgot ]'; sleep 1
ok "Wi-Fi page: a network just added stays marked, and Forget for it is there at once" '[ "$(cat $WPD/forgot 2>/dev/null)" = "Ufficio|1234" ]'
xdotool key Escape; wpwait '! kill -0 $WPP 2>/dev/null' || kill $WPP; wait $WPP; r=$?
ok "Wi-Fi page: Escape closes it with 0 (a network was added here) and nothing went wrong on the way" '[ $r = 0 ] && [ ! -s $WPD/err ] || { cat $WPD/err; false; }'
kill $WPX 2>/dev/null; wait $WPX 2>/dev/null; unset DISPLAY
rm -rf $WPD
