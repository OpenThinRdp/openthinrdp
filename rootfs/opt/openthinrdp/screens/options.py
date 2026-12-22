# The arguments of ui.py, read the same way for every screen.
import argparse, math, sys

MODES = ('login', 'message', 'toast', 'corner', 'ask', 'form', 'pin', 'text', 'wifi', 'bt', 'screens', 'region')

# A text of the screen that the caller passes (--t-save and so on): no English fallback, a missing one is an error
# (exit 2, as every other wrong argument), so the language of the kiosk always decides what the person reads
def stdin_texts():
    """The texts of an admin page on stdin, "key<TAB>text" per line (\\n in a text is a line break)."""
    T = {}
    for line in sys.stdin.read().split('\n'):
        k, _, v = line.partition('\t')
        if k: T[k] = v.replace('\\n', '\n')
    return T

def txt(A, name):
    v = getattr(A, name)
    if not v:
        A.error('missing --' + name.replace('_', '-'))
    return v

# --timeout N seconds, decimals allowed; what is not a number (or is negative or infinite) counts as 5, in every screen
def timeout_seconds(v):
    if not v:
        return 0.0
    try:
        t = float(v)
    except ValueError:
        return 5.0
    return t if math.isfinite(t) and t >= 0 else 5.0

def parse(argv):
    """(mode, arguments). A wrong argument or an unknown mode ends the program with 2."""
    explicit = bool(argv) and not argv[0].startswith('-')      # the mode is the first argument, else it is the sign-in
    mode = argv[0] if explicit else 'login'
    ap = argparse.ArgumentParser()
    for a in ('class', 'title', 'heading', 'text', 'small', 'info', 'note', 'user', 'logo', 'splash', 'top', 'bottom',
              'web', 'icon', 'timeout', 'primary', 'default', 'lang',
              't-user', 't-password', 't-signin', 't-shutdown', 't-restart', 't-settings', 't-diag', 't-power',
              't-save', 't-close', 't-terminal', 't-net', 't-hide', 't-show', 'hosts', 'host', 'image',
              't-screens', 'screens', 't-main', 't-order', 't-auto', 'above',
              'signin', 't-badge', 't-badgepin', 'badge-file', 'badge-wait', 't-other', 't-baduser', 't-hosterror',
              'open-power', 'kbd'):     # open-power: tests only, the power menu open (for a screenshot)
        ap.add_argument('--' + a, default='')
    ap.add_argument('--button', action='append', default=[])
    ap.add_argument('--user-fixed', action='store_true')
    ap.add_argument('--progress', action='store_true')
    ap.add_argument('--update', action='store_true')
    ap.add_argument('--while-file', default='')
    A = ap.parse_args(argv[1:] if explicit else argv)
    if mode not in MODES:
        ap.error('unknown mode ' + mode)      # exit 2: an argument error, not a choice of the user
    A.error = ap.error
    A.seconds = timeout_seconds(A.timeout)      # --timeout as a number, 0 = none
    return mode, A
