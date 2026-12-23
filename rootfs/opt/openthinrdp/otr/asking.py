"""The question of the schedule on the screen, and the switch off that follows it."""

import subprocess
import sys
import time
from typing import NoReturn

from . import device, paths, shell, texts

CANCELLED = 1  # the exit of kiosk.screens.ask for the button


def window(heading: str, text: str, button: str, seconds: int) -> list[str]:
    """The question over whatever is on the screen, the session too (kiosk/screens/ask.py)."""
    as_kiosk = ["runuser", "-u", paths.KIOSK_USER, "--", "env", "DISPLAY=:0"]
    return [
        *as_kiosk,
        str(paths.HOME / "run"),
        "kiosk.screens.ask",
        "ask",
        f"--heading={heading}",
        f"--text={text}",
        f"--button={button}",
        f"--timeout={seconds}",
    ]


def screen_on() -> bool:
    return shell.succeeds("pgrep", "-x", "Xorg")


def cancelled(say: texts.Texts, heading: str, text: str) -> bool:
    """Whoever is at the device has 60 seconds to say no; nobody there, or no screen: not cancelled."""
    if not screen_on():
        return False
    asked = subprocess.run(
        window(heading, text, f"{say.show('CANCEL')}:{CANCELLED}", 60),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return asked.returncode == CANCELLED


def switch_off(verb: str = "poweroff") -> NoReturn:
    """Never in the middle of a software update: it is waited for, 15 minutes at most."""
    for _ in range(180):
        if device.updating() is None:
            break
        time.sleep(5)
    time.sleep(2)
    shell.succeeds("systemctl", verb)
    sys.exit(0)
