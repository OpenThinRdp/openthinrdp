"""The settings put on the system: each step writes what changed and nothing else; the commands stood in for."""

import fcntl
import pwd
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

import places
from apply_room import HOLD
from otr import apply, events, files, paths


def _line(process: subprocess.Popen[str]) -> str:
    assert process.stdout
    return process.stdout.readline()


class Locks(unittest.TestCase):
    """What the kiosk account can do to the locks of root."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.dir.chmod(0o755)

    def kiosk(self, path: Path, kind: int = fcntl.LOCK_EX) -> subprocess.Popen[str]:
        account = pwd.getpwnam("kiosk")
        child = subprocess.Popen(
            [sys.executable, "-c", HOLD, str(path), str(kind)],
            user=account.pw_uid,
            group=account.pw_gid,
            extra_groups=[],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(child.communicate)
        return child

    def test_the_kiosk_cannot_open_a_lock_of_root_even_one_made_open_before(self) -> None:
        lock = self.dir / "settings.lock"
        lock.touch()
        lock.chmod(0o644)
        first = self.kiosk(lock, fcntl.LOCK_SH)
        self.assertEqual(_line(first), "held\n")  # open to all, it answers
        first.communicate()  # and lets go
        with files.locked(lock, 0) as mine:
            self.assertTrue(mine)
        self.assertEqual(_line(self.kiosk(lock)), "")

    def test_apply_is_seen_to_work_and_nobody_holds_it_up(self) -> None:
        seen: list[bool] = []
        with (
            mock.patch.object(apply, "STEPS", (lambda _run: seen.append(files.held(apply.device.APPLYING)),)),
            mock.patch.object(apply.device, "APPLYING", self.dir / "applying"),
            mock.patch.object(apply.device, "APPLY_LOCK", self.dir / "apply.lock"),
            mock.patch.object(apply.pin, "migrate"),
            mock.patch.object(apply, "LOCK_WAIT", 0),
        ):
            self.assertEqual(apply.main(["boot"]), 0)
            self.assertEqual(_line(self.kiosk(self.dir / "applying", fcntl.LOCK_SH)), "held\n")
            self.assertEqual(apply.main(["boot"]), 0)
        self.assertEqual(len(seen), 2)
        self.assertTrue(seen[0])

    def test_an_event_is_written_whoever_holds_the_log(self) -> None:
        log = self.dir / "events.log"
        log.touch()
        with mock.patch.object(paths, "EVENTS", log), mock.patch.object(events, "LOCK_WAIT", 0):
            with log.open("rb") as holder:
                fcntl.flock(holder, fcntl.LOCK_SH)
                writer = threading.Thread(target=events.event, args=("still said",), daemon=True)
                writer.start()
                writer.join(3)
                self.assertFalse(writer.is_alive())
            events.shorten()
        self.assertIn("still said", log.read_text())


if __name__ == "__main__":
    unittest.main()
