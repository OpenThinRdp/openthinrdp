"""What stays of a session after it: the log at shutdown, what a FreeRDP that hangs was doing."""

import os
import shutil
import socket
import subprocess
import sys
from unittest import mock

from fakes import Device
from otr import files, paths, shell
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
