"""run screen_handover release | quit: the screen handed over from the boot picture to the kiosk, run by otrd for the
kiosk with one of two fixed words (plymouth itself is never allowed to the kiosk account: with other arguments it runs
commands as root).
    release   right before the kiosk starts X: plymouth lets go of the screen, its picture still on it
    quit      as soon as X takes connections: plymouth ends, its picture kept under X until the kiosk draws
Earlier than those moments the screen would go back to the black text console for about two seconds. Without plymouth
running (a kiosk started again, a system without a boot picture) it does nothing."""

import subprocess
import sys

from . import shell

PLYMOUTH = "/usr/bin/plymouth"
WORDS = {"release": ("deactivate",), "quit": ("quit", "--retain-splash")}


def main(arguments: list[str]) -> int:
    match arguments:
        case [word] if word in WORDS:
            if not shell.succeeds("pidof", "plymouthd"):
                return 0
            return subprocess.run([PLYMOUTH, *WORDS[word]], check=False).returncode
    print("usage: screen_handover release | quit", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
