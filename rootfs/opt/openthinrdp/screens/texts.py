# The texts of a page, passed by kiosk.sh on stdin in the language of the device.
import sys

def stdin_texts():
    """The texts of an admin page on stdin, "key<TAB>text" per line (\\n in a text is a line break)."""
    T = {}
    for line in sys.stdin.read().split('\n'):
        k, _, v = line.partition('\t')
        if k: T[k] = v.replace('\\n', '\n')
    return T
