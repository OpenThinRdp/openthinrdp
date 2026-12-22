# The software update that is installing, for the screens that show its progress.
import subprocess
from .leaving import leave

PROGRESS_FILE = '/run/openthinrdp-update-progress'   # "percent version", written by auto-update.sh and install.sh

# progress of the software update: (percent, version), or None when no update is installing
def update_progress():
    try:
        with open(PROGRESS_FILE) as f:
            p = f.read().split()
        return (max(0, min(100, int(p[0]))), p[1] if len(p) > 1 else '')
    except (OSError, ValueError, IndexError):
        return None

def update_running():
    if update_progress() is not None:
        return True
    # the same test as updating in lib/common.sh: root's auto-update.sh installing (systemctl is-active on the unit, once
    # collected, made systemd log a line at every question)
    # anchored: the script itself or an interpreter running it, not any root process that only mentions it
    return subprocess.run(['pgrep', '-u', '0', '-f', '--', '^([^ ]*/(ba)?sh )?/opt/openthinrdp/auto-update.sh install'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

# one look at the software update for a screen that shows it: the bar and the text (%v the version, %p the percent) follow
# it, and the screen ends with 0 when it is over. False: it ended, the timer stops
def update_poll(bar, lab, text):
    p = update_progress()
    if p is None and not update_running():
        leave(0); return False
    if p:
        bar.set_fraction(p[0] / 100.0); lab.set_text(text.replace('%v', p[1]).replace('%p', str(p[0])))
    return True
