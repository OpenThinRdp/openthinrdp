#!/usr/bin/python3
# OpenThinRDP screens for the user, all on the background of the site (gradient BG_TOP/BG_BOTTOM, the background
# picture above a white card). Started by kiosk.sh (and schedule.sh, browser.sh), which handle what follows.
#
#   ui.py login ...      sign-in screen: card with user, password, Sign in; clock and date top left, information and
#                        settings top right (with the network, --t-net), power (restart, shut down) bottom right, web
#                        button and device bottom left.
#                        Exit: 10 = sign in ("user|password|" on stdout), 3 = settings, 4 = diagnostics, 8 = the network
#                        (Wi-Fi page), 9 = the screens page (--t-screens), 5 = shut down, 6 = restart, 7 = web button,
#                        11 = the other way of signing in (--t-other). "--class=OtrLogin" stays on the
#                        command line: kiosk.sh
#                        closes it with pkill -f -- '--class=OtrLogin'.
#   ui.py message ...    a message: icon, heading, text, buttons (--button LABEL:CODE, in this order; --primary CODE
#                        is drawn as the main one, --default CODE has the focus, so Enter presses it).
#                        --image PATH: a picture beside the text (the QR code of the help to connect), --note its
#                        caption; the text is then a list of steps, left aligned.
#                        --timeout N: closes after N seconds with code 70 (a bar shows the time left).
#                        --progress: reads the yad progress protocol on stdin (a number = percent, "# text" = text)
#                        and ends with code 0 at the end of the input.
#                        --update: progress of the software update that is installing; ends when it is over.
#   ui.py toast ...      small notice in the top right corner with the progress of the software update; ends with it.
#                        --while-file PATH: a plain notice (no bar, warning icon) that stays while PATH exists
#                        (remote-screen.sh: "Remote assistance active"), with a blue frame around every screen that
#                        stays as long; --t-hide LABEL: a button that hides the notice, the frame stays.
#   ui.py ask ...        a question in a small window at the top, above whatever is on the screen (the remote desktop
#                        too): --heading, --text, --button LABEL:CODE, --primary CODE, --timeout N (70 when it runs out).
#                        With the mouse or the touch screen only: the session keeps the keyboard.
#   ui.py form ...       the settings of the device: sections on the left, every field with its hint (spec on stdin,
#                        see screens/form.py). Exit: 0 = save (KEY=value lines on stdout), 11 = close, 12 = terminal.
#   ui.py pin ...        the settings PIN: 0 = OK (the PIN on stdout), 11 = cancel.
#   ui.py text ...       a text read from stdin as it arrives (diagnostics, the changes of an update), with Close (--t-close,
#                        code 0), more buttons (--button LABEL:CODE, --primary CODE has the focus) and --timeout N (70).
#   ui.py wifi ...       the Wi-Fi: networks around, one chosen, its password, connect and the result here (wifi.sh).
#                        Texts on stdin ("key<TAB>text"). Exit: 0 = a network joined, 11 = closed.
#   ui.py corner ...     the corner of the USB devices above the session (kiosk-usb.sh): --small notices for a few
#                        seconds, --text a tab that opens on "eject". Exit: 0 = pressed, 1 = the notice closed by itself.
#   ui.py screens ...    the main screen and the order of the screens (--screens, --primary, --default). Exit: 0 =
#                        saved ("main|order" on stdout), 11 = cancel.
#   ui.py bt ...         the Bluetooth page: devices around, pair, remove (bt.sh). Texts on stdin. Exit: 11 = closed.
#   ui.py region ...     the language and the keyboard at the first start: two lists and a field to try the keyboard.
#                        The languages and keyboards on stdin (see there), --lang and --kbd the ones to begin with.
#                        Exit: 0 = Next ("language keyboard" on stdout).
#   Any other mode, or a text argument that a screen needs and is missing: exit 2 (an argument error). An error of the
#   program before its screen runs: 125. --timeout N (decimals allowed) is read the same way in every screen.
#
# Here: the arguments and the choice of the screen. Each screen is a module of screens/ (screens/<mode>.py; the mode
# "screens" is screens/monitors.py), only the one asked is imported; the other modules there are what they share.
import importlib, locale, os, sys
# An error of this program before its screen runs ends it with 125: kiosk.sh tells a screen that failed from a
# choice by that code (1, the code of an uncaught error, is also the code of many buttons). An error in a callback of a
# screen already running is printed and the screen goes on.
def failed(t, v, tb):
    sys.__excepthook__(t, v, tb)
    g = sys.modules.get('gi.repository.Gtk')
    try:
        if g is not None and g.main_level() > 0:
            return
    except Exception:
        pass
    sys.stderr.flush(); os._exit(125)
sys.excepthook = failed
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk      # started here, before the arguments are read: a failure of GTK is a 125

sys.dont_write_bytecode = True      # root owns these files: no __pycache__ beside them, whoever runs this
from screens import options

mode, A = options.parse(sys.argv[1:])
try:
    locale.setlocale(locale.LC_ALL, "")      # for GTK; the day and month names do not use it (screens/clock.py)
except locale.Error:
    pass
from screens import theme
theme.apply(A)
importlib.import_module('screens.' + {'screens': 'monitors'}.get(mode, mode)).run(A)
