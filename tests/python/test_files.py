"""Files of others and files of ours: never hung on, never cut in two, never readable or lockable by who must not.
And what arrives from outside as text: the manager's input, the SSH keys somebody wrote."""

import errno
import io
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from otr import files, sent, ssh_keys


class Room(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.addCleanup(os.umask, os.umask(0o022))

    @staticmethod
    def mode(path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)


class OfOthers(Room):
    def test_a_pipe_or_a_file_too_large_is_not_read(self) -> None:
        pipe, big = self.dir / "pipe", self.dir / "big"
        os.mkfifo(pipe)
        big.write_bytes(b"x" * 11)
        self.assertEqual((files.read(pipe, 10), files.read(big, 10), files.read(big, 11)), (None, None, "x" * 11))
        for source in (pipe, big):
            with self.assertRaises(OSError):
                files.copy(source, self.dir / "out", 10)
            self.assertFalse((self.dir / "out").exists(), source)
        files.copy(big, self.dir / "out", 11)
        self.assertEqual((self.dir / "out").read_bytes(), b"x" * 11)

    def test_text_from_outside_stays_on_one_line(self) -> None:
        self.assertEqual(files.printable("a\nb\tc\x1b[\u202ed\u2028e\u2029f é"), "abc[def é")
        self.assertEqual(files.lines("a\r\nb\u2028c\x0cd\ne"), ["a", "b\u2028c\x0cd", "e"])
        self.assertEqual((files.lines("a\n\n"), files.lines(""), files.lines(None)), (["a", ""], [], []))

    def test_a_number_of_ours(self) -> None:
        self.assertEqual(
            [files.digits(t) for t in ("0", "9" * 18, "9" * 19, "²", "١", "-1", "", "1 ")],
            [True, True, False, False, False, False, False, False],
        )

    def test_a_value_of_a_file(self) -> None:
        (self.dir / "v").write_text(" x y \r\n")
        self.assertEqual((files.value(self.dir / "v"), files.value(self.dir / "none")), ("x y", ""))

    def test_what_cannot_be_read_now_is_not_taken_for_nothing(self) -> None:
        self.assertEqual(files.old(self.dir / "none"), "")
        with self.assertRaises(OSError):
            files.old(self.dir)

    def test_bytes_that_are_no_text_come_back_as_they_were(self) -> None:
        files.write(self.dir / "f", b"\xff\xfe a")
        files.write(self.dir / "g", files.read(self.dir / "f") or "")
        self.assertEqual((self.dir / "g").read_bytes(), b"\xff\xfe a")

    def test_a_time_of_the_future_is_not_young(self) -> None:
        file = self.dir / "f"
        file.touch()
        for moved, young in ((0, True), (-30, True), (-90, False), (90, False)):
            os.utime(file, (time.time() + moved,) * 2)
            self.assertEqual(files.younger(file, 60), young, moved)
        self.assertFalse(files.younger(self.dir / "none", 60))


class Written(Room):
    def test_whole_or_not_at_all_and_with_its_mode(self) -> None:
        file = self.dir / "f"
        files.write(file, "old", 0o600)
        self.assertEqual(self.mode(file), 0o600)
        files.write(file, "new")
        self.assertEqual((file.read_text(), self.mode(file)), ("new", 0o644))
        with mock.patch.object(os, "replace", side_effect=OSError(28, "full")), self.assertRaises(OSError):
            files.write(file, "half")
        self.assertEqual((file.read_text(), list(self.dir.iterdir())), ("new", [file]))

    def test_on_the_disk_before_the_old_goes_and_its_name_after(self) -> None:
        done: list[str] = []
        real = os.replace

        def moved(a: object, b: object) -> None:
            done.append("moved")
            real(a, b)

        file = self.dir / "f"
        with (
            mock.patch.object(os, "fsync", lambda fd: done.append(os.readlink(f"/proc/self/fd/{fd}"))),
            mock.patch.object(os, "replace", moved),
        ):
            files.write(file, "x")
        self.assertEqual((len(done), done[1], done[2]), (3, "moved", str(self.dir)))
        self.assertNotEqual(done[0], str(self.dir))

    def test_a_folder_that_cannot_be_synced_stops_nothing(self) -> None:
        real = files.sync

        def sync(*paths: Path) -> None:
            if paths[0].is_dir():
                raise OSError(errno.EINVAL, "a share")
            real(*paths)

        with mock.patch.object(files, "sync", sync):
            files.write(self.dir / "f", "x")
        self.assertEqual((self.dir / "f").read_text(), "x")

    def test_a_file_with_something_mounted_on_it_is_written_in_place(self) -> None:
        file = self.dir / "hosts"
        file.write_text("old")
        for code in (errno.EBUSY, errno.EXDEV):
            with mock.patch.object(os, "replace", side_effect=OSError(code, "mounted")):
                files.write_mountable(file, f"new {code}")
            self.assertEqual(file.read_text(), f"new {code}")
        with mock.patch.object(os, "replace", side_effect=OSError(28, "full")), self.assertRaises(OSError):
            files.write_mountable(file, "half")
        self.assertEqual(file.read_text(), f"new {errno.EXDEV}")

    def test_written_only_when_it_changes(self) -> None:
        file = self.dir / "a/b/f"
        twice = files.update(file, "x", 0o600), files.update(file, "x")
        self.assertEqual((*twice, self.mode(file)), (True, False, 0o600))
        self.assertTrue(files.update(file.with_name("g"), "y"))
        self.assertEqual(self.mode(file.with_name("g")), 0o644)

    def test_a_program_that_runs_for_long_keeps_no_file_open(self) -> None:
        before = len(os.listdir("/proc/self/fd"))
        for n in range(5):
            files.write(self.dir / "f", str(n))
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)


class Locks(Room):
    def test_one_at_a_time_and_only_its_owner_can_hold_it(self) -> None:
        file = self.dir / "lock"
        file.write_text("kept")
        file.chmod(0o644)  # as an older version made it
        self.assertFalse(files.held(file))
        with files.locked(file, 0) as mine:
            self.assertEqual((mine, files.held(file), self.mode(file), file.read_text()), (True, True, 0o600, "kept"))
            start, spent = time.monotonic(), time.process_time()
            with files.locked(file, 0.5) as second:
                self.assertFalse(second)
            self.assertGreaterEqual(time.monotonic() - start, 0.5)
            self.assertLess(time.process_time() - spent, 0.3)  # waited for, not spun on
        self.assertFalse(files.held(file))
        with files.locked(self.dir / "new", 0):
            self.assertEqual(self.mode(self.dir / "new"), 0o600)
        self.assertFalse(files.held(self.dir / "none"))

    def test_shown_to_everybody_and_keeps_none_of_us_apart(self) -> None:
        file = self.dir / "busy"
        os.umask(0o077)  # as the program that shows it may have
        with files.shown(file):
            self.assertEqual((files.held(file), self.mode(file)), (True, 0o644))
            with files.shown(file):
                pass
        self.assertFalse(files.held(file))


class Sent(unittest.TestCase):
    def receive(self, data: bytes, limit: int = 100, take: object = None) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(sent.sys, "stdin", mock.Mock(buffer=io.BytesIO(data))),
            mock.patch.object(sent.sys, "stdout", out),
        ):
            code = sent.receive(take or (lambda text: repr(text)), limit, "-X")
        return code, out.getvalue()

    def test_the_mark_and_the_line_ends_of_windows_go(self) -> None:
        self.assertEqual(self.receive("\ufeffa\r\nb".encode()), (0, "OK-X='a\\nb'\n"))

    def test_more_than_the_limit_is_refused_never_cut(self) -> None:
        self.assertEqual(self.receive(b"12345", 5), (0, "OK-X='12345'\n"))
        self.assertEqual(self.receive(b"123456", 5), (1, "ERROR-X=more than 5 bytes\n"))

    def test_what_fails_is_said(self) -> None:
        def take(_: str) -> str:
            raise OSError("read-only")

        self.assertEqual(self.receive(b"x", take=take), (1, "ERROR-X=read-only\n"))

    def test_a_form_of_the_kiosk_too_long_gives_nothing(self) -> None:
        for data, got in ((b"p" * sent.TYPED, "p" * sent.TYPED), (b"p" * (sent.TYPED + 1), "")):
            with mock.patch.object(sent.sys, "stdin", mock.Mock(buffer=io.BytesIO(data))):
                self.assertEqual(sent.typed(), got)


class SshKeys(unittest.TestCase):
    def test_only_the_lines_that_are_a_key(self) -> None:
        keys = [
            "ssh-ed25519 AAAA+/= me@pc with spaces",
            "ssh-rsa AAAA",
            "ecdsa-sha2-nistp256 AAAA",
            "ecdsa-sha2-nistp384 AAAA",
            "ecdsa-sha2-nistp521 AAAA",
            "sk-ssh-ed25519@openssh.com AAAA",
            "sk-ecdsa-sha2-nistp256@openssh.com AAAA",
        ]
        bad = [
            'command="sh" ssh-ed25519 AAAA',
            "ssh-dss AAAA",
            "ssh-ed25519",
            "ssh-ed25519 AA;A",
            "# ssh-ed25519 AAAA",
            "-----BEGIN OPENSSH PRIVATE KEY-----",
        ]
        text = "\r\n".join(keys + bad) + "\r\n"
        big_endian = b"\xfe\xff" + text.encode("utf-16-be")
        for data in (text.encode(), text.encode("utf-8-sig"), text.encode("utf-16"), big_endian):
            self.assertEqual(ssh_keys.well_formed(data), keys, data[:4])
        self.assertEqual(ssh_keys.well_formed(b"\xff\xfe\x00\xd8"), [])


if __name__ == "__main__":
    unittest.main()
