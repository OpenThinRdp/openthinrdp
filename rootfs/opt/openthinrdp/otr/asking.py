"""The question of the schedule on the screen, and the switch off that follows it."""

import sys
import time
from typing import NoReturn

from . import device, paths, shell, texts

# exits of kiosk.screens.ask: the button of the question, nobody. Not 1: a window that crashed ends with it
CANCELLED, NO_ANSWER = 3, 70
AS_KIOSK = ("runuser", "-u", paths.KIOSK_USER, "--", "env", f"DISPLAY={paths.DISPLAY}")  # on its screen, for root


def screen(*arguments: str) -> list[str]:
    """A window over whatever is on the screen, the session too (kiosk/screens/ask.py)."""
    return [*AS_KIOSK, str(paths.HOME / "run"), "kiosk.screens.ask", *arguments]


def window(heading: str, text: str, button: str, seconds: int) -> list[str]:
    """A question with one button."""
    return screen("ask", f"--heading={heading}", f"--text={text}", f"--button={button}", f"--timeout={seconds}")


def screen_on() -> bool:
    return shell.succeeds("pgrep", "-x", "Xorg")


def cancelled(say: texts.Texts, heading: str, text: str) -> bool:
    """Whoever is at the device has 60 seconds to say no; nobody there, or no screen: not cancelled."""
    if not screen_on():
        return False
    return shell.code(*window(heading, text, f"{say.show('CANCEL')}:{CANCELLED}", 60), quiet=True) == CANCELLED


def switch_off(verb: str = "poweroff") -> NoReturn:
    """Never in the middle of a software update: it is waited for."""
    since = time.monotonic()
    while device.still_updating(since) is not None:
        time.sleep(5)
    time.sleep(2)
    sys.exit(0 if shell.done("systemctl", verb) else 1)
