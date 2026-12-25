"""The pointer of the mouse, hidden while nobody moves it: the screens are often used by touch."""

import contextlib
import subprocess
from collections.abc import Iterator

from .. import shell

HIDER = ("unclutter", "--timeout", "2", "--jitter", "3", "--start-hidden", "--hide-on-touch")


class Pointer:
    def __init__(self) -> None:
        self._hide()

    def _hide(self) -> None:
        self.hider: subprocess.Popen[bytes] | None = None
        with contextlib.suppress(OSError):
            self.hider = subprocess.Popen(HIDER, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @contextlib.contextmanager
    def shown(self) -> Iterator[None]:
        """In a session the pointer is the business of Windows."""
        if self.hider:
            self.hider.terminate()
            try:
                self.hider.wait(shell.CLOSING)
            except subprocess.TimeoutExpired:
                self.hider.kill()
                self.hider.wait(shell.CLOSING)
        try:
            yield
        finally:
            self._hide()
