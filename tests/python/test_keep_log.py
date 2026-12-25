"""What stays of a session after it: the log at shutdown, what a FreeRDP that hangs was doing."""

import fcntl
import os
import shutil
import socket
import subprocess
import sys
import threading
from unittest import mock

from fakes import Device
from otr import events, files, paths, shell
from otr.session import hang, keep_log


class KeepLog(Device):
    def setUp(self) -> None:
        super().setUp()
        self.patch(paths, "KIOSK_RUN", self.folder / "run")
        self.patch(keep_log, "LAST", self.folder / "last-session.log")
        self.bundles: list[str] = []
        self.patch(keep_log.bundle, "collect", self.bundles.append)
        self.running = ""
        self.output = shell.output
        self.patch(shell, "output", lambda *c, **o: self.running if c[0] == "pgrep" else self.output(*c, **o))

    def test_the_last_session(self) -> None:
        (self.run_folder / f"{paths.SESSION_LOG}.prev").write_text("first attempt\n")
        (self.run_folder / paths.SESSION_LOG).write_text("second attempt\n")
        keep_log.main()
        kept = keep_log.LAST.read_text()
        self.assertRegex(
            kept, "=== the attempt before\nfirst attempt\n=== the last session, until .*\nsecond attempt\n"
        )
        self.assertEqual((self.events(), self.bundles), ("", []))

    def test_no_session_since_the_start_keeps_the_one_before(self) -> None:
        keep_log.LAST.write_text("of yesterday\n")
        keep_log.main()
        self.assertEqual(keep_log.LAST.read_text(), "of yesterday\n")

    def test_switched_off_in_a_session(self) -> None:
        self.running = f"{os.getpid()}\n"
        (self.run_folder / paths.SESSION_LOG).write_text("the log\n")
        with mock.patch.object(files, "write", side_effect=OSError("disk full")):
            keep_log.main()
        self.assertIn(f"power off with a session still open (FreeRDP {os.getpid()})", self.events())
        self.assertIn("last session log: could not be written: disk full", self.events())
        self.assertEqual(self.bundles, ["power-off"])
        self.assertIn(f" FreeRDP {os.getpid()} ", hang.REPORT.read_text())

    def test_a_frozen_session_that_cannot_be_written_down_keeps_the_rest(self) -> None:
        self.running = f"{os.getpid()}\n"
        (self.run_folder / paths.SESSION_LOG).write_text("the log\n")
        self.patch(hang, "REPORT", self.folder / "no/such/file")
        keep_log.main()
        self.assertIn("the log\n", keep_log.LAST.read_text())
        self.assertEqual(self.bundles, ["power-off"])


class Events(Device):
    def test_a_lock_held_by_another_stops_nobody(self) -> None:
        """The kiosk account writes the events too: whatever it does, root goes on."""
        with paths.EVENTS.open("ab") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            writer = threading.Thread(target=events.event, args=("said all the same",), daemon=True)
            writer.start()
            writer.join(10)
            stuck = writer.is_alive()
        writer.join(10)
        self.assertFalse(stuck)
        self.assertIn("said all the same", self.events())

    def test_once_on_a_full_disk_still_says_it(self) -> None:
        with mock.patch.object(files, "write", side_effect=OSError(28, "No space left on device")):
            events.once(self.folder / "mark", "refused")
        self.assertIn("refused", self.events())

    def test_a_log_of_few_huge_lines_is_cut_too(self) -> None:
        paths.EVENTS.write_text("".join(f"{n} {'x' * 1_000_000}\n" for n in range(10)))
        events.shorten()
        kept = paths.EVENTS.read_text().splitlines()
        self.assertLessEqual(paths.EVENTS.stat().st_size, events.LARGEST)
        self.assertEqual([line.split()[0] for line in kept], ["7", "8", "9"])


class Hang(Device):
    def test_a_socket_nobody_reads(self) -> None:
        if not shutil.which("ss"):
            self.skipTest("no ss here")
        with socket.create_server(("127.0.0.1", 0)) as server:
            connect = f"import socket, time; s = socket.create_connection({server.getsockname()}); time.sleep(60)"
            deaf = subprocess.Popen([sys.executable, "-c", connect])
            self.addCleanup(deaf.wait)
            self.addCleanup(deaf.kill)
            ours, _ = server.accept()
            with ours:
                ours.sendall(b"x" * 60_000)
                hang.report(deaf.pid)
        said = hang.REPORT.read_text()
        self.assertRegex(said, r"tcp ESTAB unread [1-9]\d* unsent 0")
        self.assertRegex(said, r"python\S* +\w wchan=\S* syscall=")

    def test_the_file_does_not_grow_for_ever(self) -> None:
        hang.REPORT.write_text("old line\n" * 120_000)
        hang.report(os.getpid())
        said = hang.REPORT.read_text()
        self.assertLess(len(said), hang.KEPT + 1)
        self.assertTrue(said.startswith("old line\n") and "--- end of the FreeRDP log\n" in said[-3000:])
