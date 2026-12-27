"""The screen of the device for the administrator: who may open it, spoken to as a browser does, and how it starts and
ends."""

import contextlib
import io
import os
import stat
import struct
import unittest
from pathlib import Path
from unittest import mock

from otr import remote_screen
from otr.remote_screen import __main__ as command
from otr.remote_screen import bridge, serve
from remote_screen_room import MASK, RUNUSER, TOKEN, Bridged, Room, frame, received


class Carried(Bridged):
    def test_the_handshake_of_the_standard_and_the_banner_of_x11vnc(self) -> None:
        status, headers, answer = self.websocket(Sec_WebSocket_Protocol="binary")
        self.assertEqual(status, "101")
        self.assertEqual(headers["Sec-WebSocket-Accept"], "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")  # the example of RFC 6455
        self.assertEqual(headers["Sec-WebSocket-Protocol"], "binary")
        self.vnc.viewer()
        self.assertEqual(received(answer), (bridge.BINARY, b"RFB 003.008\n"))

    def test_both_ways_in_the_three_lengths(self) -> None:
        *_, answer = self.websocket()
        screen = self.vnc.viewer()
        received(answer)
        for size in (5, 300, 70000):
            data = (bytes(range(256)) * 274)[:size]
            self.browser.sendall(frame(bridge.BINARY, data))
            with self.subTest(size=size):
                self.assertEqual(screen.makefile("rb").read(size), data)
        screen.sendall(b"X" * 200)
        self.assertEqual(received(answer), (bridge.BINARY, b"X" * 200))
        self.browser.sendall(frame(bridge.PING, b"there?"))
        self.assertEqual(received(answer), (bridge.PONG, b"there?"))

    def test_what_no_viewer_sends_ends_it(self) -> None:
        huge = struct.pack(">BBQ", 0x82, 0x80 | 127, 2 << 20) + MASK
        for what, data in (("huge", huge), ("reserved", frame(2, b"x", 0xC0)), ("fragment", frame(2, b"x", 0))):
            with self.subTest(what):
                *_, answer = self.websocket()
                screen = self.vnc.viewer()
                received(answer)
                self.browser.sendall(data)
                self.assertEqual((answer.read(), screen.recv(100)), (b"", b""))
        self.assertEqual(
            self.said, ["refused a frame of 2097152 bytes", *["refused a frame with reserved bits or fragmented"] * 2]
        )

    def test_x11vnc_is_left_when_the_browser_leaves(self) -> None:
        self.websocket()
        screen = self.vnc.viewer()
        self.browser.sendall(frame(bridge.CLOSE, b""))
        self.assertEqual(screen.recv(100), b"")

    def test_x11vnc_not_there_is_said(self) -> None:
        self.vnc.listening.close()
        *_, answer = self.websocket()
        self.assertEqual(answer.read(), b"")
        self.assertIn("cannot reach x11vnc", self.said[0])


class Allowed(Bridged):
    def test_the_page_and_no_list_of_a_folder(self) -> None:
        status, _, answer = self.ask("/", Connection="close")
        self.assertEqual((status, answer.read()), ("200", b"<html>viewer</html>"))
        self.assertEqual(self.ask("/empty/")[0], "404")
        self.assertEqual(self.ask("/", "HEAD")[0], "200")

    def test_only_this_machine_and_its_own_page(self) -> None:
        """The port is the one of the tunnel, whatever it is; a name of somebody else led here, or another page of the
        same computer, is refused."""
        tunnel, other = f"localhost:{self.port + 1}", f"http://127.0.0.1:{self.port + 1}"
        path = f"/websockify?token={TOKEN}"
        self.assertEqual(self.status(path, Host=tunnel, Origin=f"http://{tunnel}"), "101")
        for headers in ({"Host": "evil.example"}, {"Origin": "http://evil.example"}, {"Origin": other}):
            with self.subTest(headers):
                self.assertEqual(self.status(path, **headers), "403")
        self.assertEqual(self.ask("/", "HEAD", Host="evil.example")[0], "403")
        self.assertIn("refused a request (host or origin)", self.said[0])

    def test_a_token_wrong_five_times_ends_it_a_foreign_page_never_does(self) -> None:
        for _ in range(8):
            self.assertEqual(self.status("/websockify", Origin="http://evil.example"), "403")
        self.assertEqual(self.status(f"/websockify?token={TOKEN}"), "101")
        for wrong in (f"?token={TOKEN[:-1]}C", "", "?token=x", "?token="):
            with self.subTest(wrong):
                self.assertEqual(self.status(f"/websockify{wrong}"), "403")
        self.assertTrue(self.serving.is_alive())
        self.status("/websockify?token=y")
        self.serving.join(3)
        self.assertFalse(self.serving.is_alive())

    def test_a_manager_that_sends_no_token_passes_with_the_page_served_here(self) -> None:
        self.assertEqual(self.status("/websockify", Origin=f"http://127.0.0.1:{self.port}"), "101")

    def test_no_more_than_four_viewers(self) -> None:
        for _ in range(4):
            self.assertEqual(self.websocket()[0], "101")
        self.assertEqual(self.websocket()[0], "503")


class Started(Room):
    def test_what_the_manager_is_told_is_what_the_files_hold(self) -> None:
        code, said = self.start()
        self.assertEqual((code, said["PORT"]), (0, "6080"))
        self.assertRegex(said["TOKEN"], r"\A[A-Za-z0-9_-]{24}\Z")
        self.assertRegex(said["PASSWORD"], r"\A[A-HJ-NP-Za-km-z2-9]{8}\Z")
        for file, secret in (("vnc.pass", said["PASSWORD"]), ("token", said["TOKEN"])):
            self.assertEqual((self.secret / file).read_text(), f"{secret}\n")

    def test_the_folder_is_of_root_the_files_only_for_the_kiosk(self) -> None:
        """What a program of the kiosk account left there is gone, not followed."""
        elsewhere = self.folder / "elsewhere"
        elsewhere.write_text("mine")
        self.secret.mkdir()
        (self.secret / "token").symlink_to(elsewhere)
        self.start()
        self.assertEqual(elsewhere.read_text(), "mine")
        folder = self.secret.stat()
        self.assertEqual((folder.st_uid, stat.S_IMODE(folder.st_mode)), (0, 0o755))
        for name in ("vnc.pass", "token"):
            file = (self.secret / name).lstat()
            self.assertEqual((file.st_mode, Path(self.secret / name).owner()), (stat.S_IFREG | 0o600, "kiosk"))

    def test_the_kiosk_reads_the_folder_whatever_the_umask_of_root(self) -> None:
        before = os.umask(0o077)
        try:
            self.start()
        finally:
            os.umask(before)
        self.assertEqual(stat.S_IMODE(self.secret.stat().st_mode), 0o755)

    def test_a_unit_that_ends_by_itself_and_is_cleaned_up_after(self) -> None:
        _, said = self.start()
        stopped, started = self.ran
        self.assertEqual(stopped, ("systemctl", "stop", "otr-remote-screen"))
        self.assertIn("--property=RuntimeMaxSec=7200", started)
        self.assertIn("--property=ExecStopPost=/opt/openthinrdp/run remote_screen.serve over", started)
        self.assertEqual(started[-2:], ("/opt/openthinrdp/run", "remote_screen.serve"))
        self.assertFalse([word for word in started if said["PASSWORD"] in word or said["TOKEN"] in word])

    def test_the_person_at_the_device_is_asked(self) -> None:
        code, said = self.start(REMOTE_CONSENT="ask")
        self.assertEqual((code, "TOKEN" in said), (0, True))
        self.assertIn("--timeout=60", self.shown)
        for answer, why in ((11, "refused"), (70, "no answer"), (1, "refused"), (125, "refused")):
            with self.subTest(answer=answer):
                command.shutil.rmtree(self.secret, ignore_errors=True)
                self.answer = answer
                self.assertEqual(self.start(REMOTE_CONSENT="ask"), (8, {"ERROR": "REFUSED"}))
                self.assertEqual((self.ran, self.secret.exists()), ([], False))
                self.assertIn(f"not allowed by the user of the device ({why})", self.said[-1])

    def test_why_it_cannot_start(self) -> None:
        self.assertEqual(self.start(REMOTE_SCREEN="off")[0], 3)
        self.running = False
        self.assertEqual(self.start()[0], 5)
        self.patch(command.shutil, "which", lambda _: None)
        self.assertEqual(self.start()[0], 4)
        self.assertEqual(self.ran, [])

    def test_nothing_is_given_when_a_port_is_of_somebody_else(self) -> None:
        for port in (remote_screen.VIEWER, remote_screen.VNC):
            with self.subTest(port=port), mock.patch.dict(self.holders, {port: 666}):
                code, said = self.start()
                self.assertEqual((code, list(said)), (7, ["ERROR"]))
                self.assertEqual(self.ran[-1], ("systemctl", "stop", "otr-remote-screen"))
        self.active = False
        self.assertEqual(self.start()[0], 7)

    def test_on_off_and_what_is_not_a_request(self) -> None:
        for words, code, said in ((["status"], 0, "on\n"), (["stop"], 0, "STOPPED\n")):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual((command.main(words), out.getvalue()), (code, said))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(command.main([]), 2)


class Served(Room):
    def test_it_ends_with_the_first_of_the_two_and_the_notice_does_not_end_it(self) -> None:
        runuser = self.folder / "bin/runuser"
        runuser.write_text(RUNUSER)
        runuser.chmod(0o755)
        serve.asyncio.run(serve.serve())
        ran = (self.folder / "ran").read_text()
        self.assertIn(f"-localhost -rfbport 5900 -passwdfile {self.secret}/vnc.pass", ran)
        self.assertIn("remote_screen.bridge", ran)
        self.assertIn(f"--while-file={self.folder}/on", ran)
        self.assertTrue((self.folder / "on").exists())

    def test_nothing_is_left_when_it_is_over(self) -> None:
        self.start()
        (self.folder / "on").touch()
        serve.over()
        self.assertFalse((self.folder / "on").exists() or self.secret.exists())
        self.assertEqual(self.said[-1], "remote screen: stopped")

    def test_without_a_token_nothing_is_served(self) -> None:
        """An empty file is no token: an empty one sent must not match it."""
        self.patch(bridge, "log", self.said.append)
        self.secret.mkdir()
        for content in (None, "", "\n"):
            if content is not None:
                (self.secret / "token").write_text(content)
            with self.subTest(content), mock.patch.object(bridge, "Bridge") as made:
                self.assertEqual((bridge.main(), made.called), (2, False))


if __name__ == "__main__":
    unittest.main()
