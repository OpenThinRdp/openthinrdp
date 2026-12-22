# The badge on the sign-in screen (the number lib/badge.py writes into --badge-file).
import os, re, time
from gi.repository import GLib
from .options import txt

BADGE_FRESH = 10     # a badge read more than these seconds ago is nobody at the screen: thrown away

def badge_take(path):
    """The number of a badge shown now (lib/badge.py writes the file), taken once; '' when there is none."""
    try:
        with open(path) as f:
            age = time.time() - os.fstat(f.fileno()).st_mtime
            c = f.read().strip()
        os.unlink(path)
    except OSError:
        return ''
    # what lib/badge.py writes (the rule of the secret, signin-key.sh)
    return c if -BADGE_FRESH < age < BADGE_FRESH and re.fullmatch(r'[0-9a-z]{4,64}', c) else ''

def badge_watch(A, send, note, entry, button):
    """badge: the badge signs in. badge-pin: the badge asks the PIN next; another badge takes its place, and without
    Enter within --badge-wait seconds (30) it is forgotten. Returns the number waiting for its PIN ('' = none)."""
    state = {'code': '', 'timer': 0}
    wait = int(A.badge_wait) if A.badge_wait.isdigit() else 30
    asked = note.get_text()
    def forget():
        state['code'], state['timer'] = '', 0
        entry.set_text(''); entry.hide(); button.hide(); note.set_text(asked)
        return False
    def poll():
        c = badge_take(A.badge_file)
        if not c:
            return True
        if A.signin == 'badge':
            send(c); return True      # still here: the sign-in was refused on the screen (send)
        if state['timer']:
            GLib.source_remove(state['timer'])
        state['code'] = c
        state['timer'] = GLib.timeout_add_seconds(wait, forget)
        entry.set_text(''); note.set_text(txt(A, 't_badgepin')); entry.show(); button.show(); entry.grab_focus()
        return True
    if A.badge_file:
        GLib.timeout_add(250, poll)
    return lambda: state['code']
