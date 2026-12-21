# The kiosk between sessions: the updates asked on the screen of a device without a management folder, the kiosk page
# (WEB_BUTTON=kiosk), power off and restart.
# Part of kiosk.sh (split by what each part does);
# sourced by kiosk.sh only, after its state (the variables at its top) and the other libraries.
# --- updates of a device without a management folder: asked on its screen ----------------------------------------
# With central settings (a management folder, the manager) the site decides and nothing is asked here. Without them
# (the live system from the USB stick, an image of its own with site.conf only) nobody else decides: auto-update.sh
# offers every new version (/run/openthinrdp-update-offer: "<new> <current> [<major>]") with its changes, and this
# asks at the sign-in screen. A normal update: Enter or 30 s without an answer installs it. A major update (a change
# to how a session connects or runs): only with a yes. Not now: until the next start. The install restarts the kiosk.
# Without the screens of ui.py nobody can answer: a normal update installs as after 30 s, a major one waits.
update_question(){
  local i="" v cur maj rc t h nf=/run/openthinrdp-update-notes
  [ -f /run/openthinrdp-update-offer ] && [ ! -f "$OTR_KRUN/openthinrdp-update-declined" ] || return 0
  read -r v cur maj < /run/openthinrdp-update-offer; [ -n "$v" ] || return 0
  { read -r i < "$OTR_KRUN/openthinrdp-update-accepted"; } 2>/dev/null; [ "$i" = "$v" ] && return 0
  # an offer older than the version running now (installed another way meanwhile: the manager, a job, by hand) is not
  # one any more: never "update to" an older version (a device updated meanwhile would be offered the older version it had found)
  i=""; { read -r i < "$OTR/VERSION"; } 2>/dev/null
  [ -n "$i" ] && [ "$(printf '%s\n%s\n' "$v" "$i" | sort -V | tail -1)" = "$i" ] && return 0
  # the notes are the input of the screen: a missing or unreadable file must not fail the redirect (its code 1 is the
  # button "Get", a yes): no notes, the same question with an empty text
  [ -r "$nf" ] || nf=/dev/null
  if [ -n "$maj" ]; then
    printf -v h "$L_UPD_MAJOR_T" "$v"; printf -v t "$L_UPD_MAJOR" "$cur" "$v"
    ui text --heading="$(plain "$h")" --text="$(plain "$t")" \
       --t-close="$L_UPD_NOTNOW" --button="$(printf "$L_UPD_GET" "$v"):1" < "$nf"
  else
    printf -v t "$L_UPD_OFFER" "$cur" "$v"
    ui text --heading="$(plain "$L_UPD_OFFER_T")" --text="$(plain "$t")" --timeout=30 \
       --t-close="$L_UPD_NOTNOW" --button="$(printf "$L_UPD_GET" "$v"):1" --primary=1 < "$nf"
  fi
  rc=$?
  # 1 = install; 70 = 30 s without an answer (a normal update only: the major question has no timeout)
  if [ $rc = "$UI_NONE" ]; then
    if [ -n "$maj" ]; then
      : > "$OTR_KRUN/openthinrdp-update-declined"; ev "software update $v (major) not installed: nobody can be asked on this screen, staying on $cur until the next start"; return 0
    fi
    ev "software update $v: nobody can be asked on this screen, installed as after 30 s without an answer"
  elif [ $rc != 1 ] && [ $rc != 70 ]; then
    : > "$OTR_KRUN/openthinrdp-update-declined"; ev "software update $v not now, on the device: staying on $cur until the next start"; return 0
  fi
  update_install "$v" "on the device$([ -n "$maj" ] && echo ' (major update)')"
}
# update_install VERSION WHY: the event starts report.sh, which installs it; the install restarts this kiosk with it.
# The wait for the install to start goes on without a screen too (its writes ignore SIGPIPE)
update_install(){
  local v=$1 i t
  echo "$v" > "$OTR_KRUN/openthinrdp-update-accepted"; ev "software update $v chosen $2"
  printf -v t "$L_UPD_GET" "$v"
  { trap '' PIPE; echo "10"; echo "# $t"
    for ((i = 0; i < 120; i++)); do updating && break; sleep 0.5; done
    echo "100"; } 2>/dev/null | ui message --progress --icon=update --heading="$(plain "$L_UPDATE_RUNNING")" --text="$(plain "$t")"
  ui message --update --icon=update --heading="$(plain "$L_UPDATE_RUNNING")" --text="$(plain "$L_UPD_INSTALL") (%p%)"
  wait_update
}
# At the start of a device without a management folder: the sign-in screen at once, never behind the update
# check (waiting for a network and for the update source would take up to a minute at every power on). The
# check runs in the background (report.sh at boot). A version offered later: the watcher closes the sign-in screen
# once nobody has typed for 10 s (not in a session), and the sign-in loop asks (update_question) before drawing it again.
start_update_check(){ local u
  cfgv u UPDATE_FROM
  if managed || [ "$u" = off ]; then return 0; fi
  update_question            # a major update already offered (the kiosk restarted): asked now
}
# The language and the keyboard first, as Windows asks them (the first start of a new device, region_open): the
# questions after it in the language chosen, and what is typed then (the network folder, the computer, a password)
# with the keyboard that is really there. A site that set its language, a management folder, a device set up: not
# asked.
region_question(){
  local l f lang="" kb=""
  [ "$GREETER" = 1 ] && region_open || return 0
  read -r lang kb < <({ for l in $(otr_langs); do
      f=$(otr_lang_file "$l") || continue
      # every language with its own texts: a subshell, the texts of the device stay as they are
      ( if [ "$l" = en ]; then otr_lang_load "$f"; else otr_lang_load "$OTR/lang/en.txt" "$f"; fi
        printf 'L\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$l" "$(otr_lang_name "$l")" "$(otr_lang_kbd "$l")" \
          "$(plain "$L_REGION_T")" "$(plain "$L_REGION")" "$L_F_LANGUAGE" "$L_F_KEYBOARD" "$L_REGION_TRY" "$L_NEXT" )
    done; otr_kbds | sed 's/^/K\t/'; } | ui region --kbd="$(otr_keyboard)")
  if otr_langs | grep -qx -- "${lang:-x}" && [[ ${kb:-} =~ ^[a-z][a-z0-9_-]{1,15}$ ]]; then
    # the keyboard stored only when it is not the usual one of the language: then it keeps following the language
    [ "$kb" = "$(otr_lang_kbd "$lang")" ] && kb=""
    if save_keys "LANGUAGE=$lang" "KEYBOARD=$kb"; then ev "language and keyboard chosen at the first start: $lang ${kb:-$(otr_lang_kbd "$lang")}"
    else ev "language and keyboard of the first start not saved ($lang ${kb:-$(otr_lang_kbd "$lang")})"; fi
    otr_lang
  fi
  # the keyboard of the settings again: the screen set the one tried last
  kbd_set
}
# The hardware test of a new device at its first start, in the background and without a screen (on every device, the
# live system as the installed one): the report goes to $OTR_LOG/selftest.md, and stats.sh sends it to the project
# with the anonymous data (otr_hardware) as soon as there is a network, now or at a later start. The event after it
# runs the report, which sends it. Diagnostics shows the test on request. It waits for an address first, up to 3
# minutes (the cable and DHCP, or the Wi-Fi page): started at once, it finds none on almost every new device and the report
# would send "IP address" and "DNS" as problems of hardware that has none.
first_hardware_test(){
  [ -s "$OTR_LOG/selftest.md" ] && return 0
  ( for _ in $(seq 180); do ip -4 -o addr show dev "$(main_nic)" 2>/dev/null | grep -q inet && break; sleep 1; done
    sudo -n "$OTR/selftest.sh" --save >/dev/null 2>&1 && ev "hardware test of the first start done" ) </dev/null >/dev/null 2>&1 &
}
# A new device gets its network before any question: without it the settings of its site (a stick written by the
# manager or the Assistant) cannot be read, and it would be asked what the site already says. Up to 10 s for a
# network that is coming up (the cable, DHCP); none: the Wi-Fi page, or, for a Wi-Fi card that no driver took, which
# card it is and to use the cable. Then, when the stick names a management folder, its settings are read at once
# (report.sh, after the event), up to 60 s: a device set up by its site starts as one, without the setup.
first_network(){
  local i b s
  cfgv b BROKER; if [ -n "$b" ] || [ "$GREETER" != 1 ] || managed; then return 0; fi
  for ((i = 0; i < 20; i++)); do net_ok && break; sleep 0.5; done
  if ! net_ok; then
    if [ -n "$(wifi_nics)" ]; then ev "first start without a network: Wi-Fi page"; wifi_page
    else
      s=$(wifi_unbound | head -1)
      if [ -n "$s" ]; then
        ev "first start without a network: Wi-Fi card without a driver ($s)"
        # Broadcom's driver refused with Secure Boot on (wifi-broadcom.sh): what to switch off instead of the cable
        [ -e /run/openthinrdp-wl-secureboot ] && s+=$'\n\n'"$(plain "$L_WP_NODRIVER_SB")"
        ui message --icon=warn --heading="$(plain "$L_WP_NODRIVER_T")" --text="$(printf "$(plain "$L_WP_NODRIVER")" "$s")" \
          --button="$L_OK:0" --primary=0 --default=0 >/dev/null
      fi
    fi
  fi
  cfgv s MGMT_SHARE; [ -n "$s" ] && net_ok || return 0
  ev "first start: reading the settings of the site"
  { trap '' PIPE; for ((i = 1; i <= 60; i++)); do managed && break; echo $((i * 100 / 60)); sleep 1; done; echo 100; } 2>/dev/null \
    | ui message --progress --icon=busy --heading="$(plain "$L_FIRST_SITE_T")" --text="$(plain "$L_FIRST_SITE")" >/dev/null
  if managed; then ev "first start: the settings of the site taken"; settings_load; otr_lang
  else ev "first start: the settings of the site not read within 60 s"; fi
}
# The first start of a device that has no remote computer yet: the settings open by themselves (they are its setup).
# A new device takes its name from the MAC address in the boot service, which runs alongside: wait for it (20 s
# at most), otherwise the dialog shows "thinclient" and saving it would undo the new name.
first_start(){
  local i k b
  cfgv b BROKER; [ -z "$b" ] || return 0
  for ((i = 0; i < 40; i++)); do
    host_read; [ "$HOSTN" != thinclient ] && break
    case "$(systemctl show -p ActiveState --value openthinrdp-boot.service 2>/dev/null)" in active|failed) break ;; esac
    sleep 0.5
  done
  settings_load
  # with a domain or without, asked once (also live from the USB stick): the settings then show only what it needs.
  # Nothing saved when the screen could not open (a screen that failed would be saved as "without a domain")
  if [ -z "$SETUP_KIND" ] && [ "$GREETER" = 1 ]; then
    ui message --icon=info --heading="$(plain "$L_SETUP_ASK_T")" --text="$(plain "$L_SETUP_ASK")" \
       --button="$L_SETUP_DOMAIN:22" --button="$L_SETUP_WORKGROUP:21" --primary=21 --default=21 >/dev/null
    case $? in 22) k=domain ;; "$UI_NONE") k="" ;; *) k=workgroup ;; esac
    [ -n "$k" ] && { save_keys "SETUP=$k" >/dev/null; ev "kind of setup chosen at the first start: $k"; }
  fi
  # the anonymous data for the project are on by default (ANON_STATS=full): not asked, said for 12 s in the corner, with
  # where to change them, when neither the device nor its site chose
  if ! anon_decided && [ "$GREETER" = 1 ]; then
    timeout 12 env OTR_UI_SCALE="${SCALE:-100}" python3 "$OTR/ui.py" corner --icon=info \
      --small="$L_ANON_NOTICE_T"$'\t'"$L_ANON_NOTICE" </dev/null >/dev/null 2>&1 &
  fi
  ev "no broker configured: settings dialog opened"; settings_dialog
}

# --- kiosk page (WEB_BUTTON=kiosk) --------------------------------------------------------------
# A page opened without a network would stay on the error: wait for the network up to 60 s. A page that closes at once
# (a browser that cannot start, a broken address) does not come back every 5 s for good: the sign-in screen waits 30 s
# without input before it, then twice as long each time, up to 10 minutes
kiosk_page(){
  local url i t
  cfgv url KIOSK_URL; [ -z "$url" ] && return 1
  for ((i = 0; i < 60; i++)); do net_ok && break; sleep 1; done
  ev "kiosk page: opening $url"; t=$EPOCHSECONDS
  "$OTR/browser.sh" kiosk "$url"
  t=$(( EPOCHSECONDS - t ))
  if [ $t -lt 10 ]; then
    KDELAY=$(( KDELAY == 0 ? 30 : (KDELAY * 2 > 600 ? 600 : KDELAY * 2) ))
    ev "kiosk page: closed after $t s, opened again after $KDELAY s without input"
  else KDELAY=0; ev "kiosk page: closed"; fi
}
# Countdown of the login form in kiosk mode: if within 5 s nobody touches the screen, moves the mouse or
# presses a key, close the form and mark "expired" (-> page). Any input stops it and the form stays.
# Without mouse and keyboard the page starts by itself. Without xprintidle: plain countdown.
kiosk_countdown(){
  local t0 el idle i
  tms t0
  for ((i = 0; i < 25; i++)); do
    nap 0.2
    if hash xprintidle 2>/dev/null; then
      idle=$(xprintidle 2>/dev/null); tms el; el=$(( el - t0 ))
      # input arrived after the form appeared (300 ms margin for the window to open): stopped, from now on
      # the 5 minutes without input rule applies
      [[ $idle =~ ^[0-9]+$ ]] && [ "$idle" -lt $(( el - 300 )) ] && [ $el -gt 600 ] && { kiosk_idle; return; }
    fi
  done
  : > "$KEXP"; pkill -u "$UID" -f -- '--class=OtrLogin' 2>/dev/null
}
# kiosk stopped by hand and then left alone: after 5 minutes (or SECONDS) without input the page comes back. Without
# xprintidle only a wait of SECONDS can bring it back.
# shellcheck disable=SC2120  # kiosk.sh passes the delay; the idle case and the restart check pass none
kiosk_idle(){
  local idle s=${1:-300}
  if hash xprintidle 2>/dev/null; then
    while nap 5; do idle=$(xprintidle 2>/dev/null); [[ $idle =~ ^[0-9]+$ ]] && [ "$idle" -gt $(( s * 1000 )) ] && break; done
  else sleep "$s"; fi
  : > "$KEXP"; pkill -u "$UID" -f -- '--class=OtrLogin' 2>/dev/null
}
# the countdown or the idle wait of the page stopped, before anything else the sign-in loop does after the form
# (a path that went on before it would leave one running, which then closes a later screen). 1 = none was running
kiosk_timer_stop(){ [ -n "$KPID" ] || return 1; kill "$KPID" 2>/dev/null; wait "$KPID" 2>/dev/null; KPID=""; return 0; }

# --- power ----------------------------------------------------------------------------------------------------------
# power_off REASON [reboot]: switch off (or restart), after a software update that is installing
power_off(){
  local act=poweroff i err; [ "${2-}" = reboot ] && act=reboot
  ev "$([ $act = reboot ] && echo restart || echo 'power off') ($1)"
  if updating; then
    ev "$act waits for the software update to finish"
    echo $act > "$OTR_KRUN/openthinrdp-poweroff-pending"   # install.sh does not restart the X session, auto-update.sh does this
    # full screen with the progress; ends when the update is over
    ui message --update --icon=update --heading="$(plain "$L_UPDATE_RUNNING")" --text="$(plain "$L_WAIT_UPDATE") (%p%)"
    wait_update
  fi
  # apply.sh writes /etc/network/interfaces and the other files of the system in the background: switching off in the
  # middle of one of them is how a device comes back with a half-written file (no Wi-Fi, settings that look lost). Wait
  # for its lock, then flush what is on the disk. 10 s at most: a power off must not hang on a stuck script
  # (the lock opened for reading: the file is root's, this runs as the kiosk user, and flock needs no more)
  if [ -r /run/openthinrdp-apply.lock ]; then
    exec 8</run/openthinrdp-apply.lock
    for ((i = 0; i < 20; i++)); do flock -n 8 && break; sleep 0.5; done
    exec 8<&-
  fi
  sync
  # the live system from a USB stick: what was set and installed goes to the stick now and while it switches off (the
  # first time the partition made at this start is filled then, persist.sh seed). Said on the screen: the stick stays in
  if live_stick; then
    ui message --icon=busy --heading="$(plain "$L_LIVE_SAVING_T")" --text="$(plain "$L_LIVE_SAVING")" --timeout=4 >/dev/null &
    sync; sleep 4
  fi
  # through sudo (sudoers: these two commands only): the image has no polkit, and without it logind refuses the kiosk
  # ("Access denied"). A refusal of any kind is said in the events, not a silent logo on the screen
  sleep 1; err=$(sudo -n /usr/bin/systemctl $act 2>&1) || err=$(systemctl $act 2>&1) || ev "$act refused: $(echo "$err" | head -1 | cut -c1-150)"; exit 0
}

# --- the signed security notice (auto-update.sh check-notice, lib/notice.sh) ------------------------------------------
# For a device below the version that fixes a security problem, a band at the top of the screen above the sign-in screen
# (ui.py ask) with the text of the notice. A device without a management folder has a button to update now (the same as
# a job of the manager: auto-update.sh asks GitHub at once); one with a folder only says that the administrator updates
# it from the manager. Closed, it stays closed until the next start (the folder of the kiosk is new at every start).
# notice_band_args: the arguments of the band in NB_ARGS, its notice in NB_ID, NB_MANAGED yes|no; 1 = nothing to show
notice_band_args(){
  local f=/run/openthinrdp-notice id="" text="" url="" managed="" k v closed=""
  [ -f "$f" ] || return 1
  while IFS='=' read -r k v; do
    case $k in id) id=$v ;; text) text=$v ;; url) url=$v ;; managed) managed=$v ;; esac
  done < "$f"
  [ -n "$id" ] && [ -n "$text" ] || return 1
  { read -r closed < "$OTR_KRUN/notice-closed"; } 2>/dev/null
  [ "$closed" = "$id" ] && return 1
  [ -n "$url" ] && text="$text\n$url"
  NB_ID=$id; NB_MANAGED=$managed
  if [ "$managed" = yes ]; then
    NB_ARGS=(--heading="$(plain "$L_NOTICE_T")" --text="$(plain "$text\n\n$L_NOTICE_MANAGED")" --button="$L_CLOSE:0" --primary=0)
  else
    NB_ARGS=(--heading="$(plain "$L_NOTICE_T")" --text="$(plain "$text")" --button="$L_NOTICE_LATER:0" --button="$L_NOTICE_UPDATE:1" --primary=1)
  fi
  return 0; }
# the band, in the background, once: the sign-in screen is drawn again many times, the band stays
notice_band(){
  local p=""
  [ "$GREETER" = 1 ] || return 0
  { read -r p < "$OTR_KRUN/notice-band.pid"; } 2>/dev/null
  [ -n "$p" ] && kill -0 "$p" 2>/dev/null && return 0
  notice_band_args || return 0
  notice_band_run & echo $! > "$OTR_KRUN/notice-band.pid"
  return 0; }
notice_band_run(){
  local rc
  ui ask "${NB_ARGS[@]}"; rc=$?
  [ $rc = 143 ] && return 0      # taken away by notice_band_stop, not closed by the person
  if [ $rc = 1 ] && [ "$NB_MANAGED" != yes ]; then
    # the event starts report.sh; auto-update.sh takes the file as "now" (no 3 hours of waiting)
    echo "$NB_ID" > "$OTR_KRUN/openthinrdp-update-now"; ev "software update: asked now on the device, from the security notice $NB_ID"
  fi
  echo "$NB_ID" > "$OTR_KRUN/notice-closed"; }
# a sign-in goes on: the band goes (it comes back with the sign-in screen after the session)
notice_band_stop(){
  local p=""
  { read -r p < "$OTR_KRUN/notice-band.pid"; } 2>/dev/null
  [ -n "$p" ] && kill -0 "$p" 2>/dev/null && { pkill -u "$UID" -P "$p" 2>/dev/null; kill "$p" 2>/dev/null; }
  rm -f "$OTR_KRUN/notice-band.pid"; return 0; }
