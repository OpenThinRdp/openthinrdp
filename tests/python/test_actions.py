"""A small job others ask of the device: the boot picture handed over to the kiosk."""

import io
import unittest
from unittest import mock

from otr import screen_handover
from recorder import noted


class BootPicture(unittest.TestCase):
    def asked(self, word: str, *, running: bool = True) -> tuple[int, list[list[str]]]:
        ran: list[list[str]] = []
        with (
            mock.patch.object(screen_handover.shell, "succeeds", lambda *_: running),
            mock.patch.object(screen_handover.shell, "code", lambda *c: noted(ran, list(c), 0)),
        ):
            return screen_handover.main([word]), ran

    def test_one_of_two_words_and_nothing_else(self) -> None:
        plymouth = screen_handover.PLYMOUTH
        self.assertEqual(self.asked("release"), (0, [[plymouth, "deactivate"]]))
        self.assertEqual(self.asked("quit"), (0, [[plymouth, "quit", "--retain-splash"]]))
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(self.asked("show-message"), (2, []))

    def test_without_a_boot_picture_nothing_is_done(self) -> None:
        self.assertEqual(self.asked("quit", running=False), (0, []))


if __name__ == "__main__":
    unittest.main()
