"""The two small jobs others ask of the device: FreeRDP's key that closes a session, and the boot picture handed over
to the kiosk."""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import fakes
from otr import rdp_action, screen_handover


class CloseKey(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mark = Path(folder.name, "kiosk.userclose")
        self.killed: list[list[str]] = []
        for target, name, value in (
            (rdp_action.paths, "KIOSK_RUN", Path(folder.name)),
            (rdp_action.subprocess, "Popen", lambda command, **_: self.killed.append(command)),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def said(self, key: str, *arguments: str) -> str:
        settings = fakes.layers(SESSION_CLOSE_KEY=key)
        with mock.patch.object(rdp_action.conf, "Layers", lambda: settings), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(rdp_action.main(list(arguments)), 0)
        return out.getvalue().strip()

    def test_freerdp_watches_the_key_of_the_site(self) -> None:
        self.assertEqual(self.said("ctrl+alt+q", "key"), "ctrl+alt+q")
        self.assertEqual(self.said("", "key"), "")
        self.assertEqual(self.said("ctrl+alt+q", "xevent"), "")

    def test_its_press_closes_the_session_and_stays_here(self) -> None:
        self.assertEqual(self.said("ctrl+alt+q", "key", "ctrl+alt+x"), "")
        self.assertEqual((self.mark.exists(), self.killed), (False, []))
        self.assertEqual(self.said("ctrl+alt+q", "key", "ctrl+alt+q"), "key-local")
        self.assertTrue(self.mark.exists())
        self.assertIn("-x xfreerdp3", self.killed[0][2])


class BootPicture(unittest.TestCase):
    def asked(self, word: str, *, running: bool = True) -> tuple[int, list[list[str]]]:
        ran: list[list[str]] = []
        done = mock.Mock(returncode=0)
        with (
            mock.patch.object(screen_handover.shell, "succeeds", lambda *_: running),
            mock.patch.object(screen_handover.subprocess, "run", lambda c, **_: ran.append(c) or done),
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
