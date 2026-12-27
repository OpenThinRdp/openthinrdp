"""Where updates and the security notice come from: a folder, a release on a server, and the command that asks."""

import contextlib
import http.server
import io
import os
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import fakes
from otr import files, paths
from otr.updates import check, install, main, notice, source, work


class Scratch(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)


class Server(http.server.BaseHTTPRequestHandler):
    """Answers by the name asked: "there" is, "no" is not, "broken" fails, "junk" is no HTTP."""

    paths: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        Server.paths.append(self.path)
        name = self.path.rsplit("/", 1)[1]
        if name == "junk":
            self.wfile.write(b"junk\r\n\r\n")
            return
        self.send_response({"there": 200, "no": 404, "broken": 500}[name])
        self.end_headers()
        self.wfile.write(b"x" * 100_000 if name == "there" else b"")

    def log_message(self, *_: object) -> None:
        pass


class FromAServer(Scratch):
    def setUp(self) -> None:
        super().setUp()
        server = http.server.HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        fakes.patch_all(self, [(source, "SERVER", f"http://127.0.0.1:{server.server_port}")])
        self.addCleanup(Server.paths.clear)

    def test_there_or_not_there_or_no_answer(self) -> None:
        release, target = source.Release("o/r"), self.folder / "file"
        self.assertTrue(release.get("there", target))
        self.assertEqual(target.read_bytes(), b"x" * 100_000)
        self.assertFalse(release.get("no", target))
        for name in ("broken", "junk"):
            with self.subTest(name), self.assertRaises(source.Silent):
                release.get(name, target)
        with mock.patch.object(release, "url", "http://127.0.0.1:1"), self.assertRaises(source.Silent):
            release.get("there", target)
        source.Release("o/r", "v7").get("there", target)
        self.assertEqual(Server.paths[0], "/o/r/releases/latest/download/there")
        self.assertEqual(Server.paths[-1], "/o/r/releases/download/v7/there")

    def test_a_server_that_trickles_is_cut(self) -> None:
        with mock.patch.object(source, "LONGEST", -1), self.assertRaises(source.Silent):
            source.Release("o/r").get("there", self.folder / "file")


class FromAFolder(Scratch):
    def test_a_file_others_can_write_is_read_to_its_size_only(self) -> None:
        folder, target = source.Folder(self.folder), self.folder / "copy"
        (self.folder / "LATEST.txt").write_bytes(b"x" * 20)
        (self.folder / "package.tar.gz").write_bytes(b"x" * 20)
        with mock.patch.multiple(source, SMALL=10, PACKAGE=30):
            self.assertTrue(folder.get("package.tar.gz", target))
            with self.assertRaises(source.Silent):
                folder.get("LATEST.txt", target)
        self.assertFalse(folder.get("nothing", target))

    def test_the_signatures_of_before_do_not_stay_beside_a_new_file(self) -> None:
        target = self.folder / "copy"
        for suffix in (".sig", ".mldsa"):
            Path(f"{target}{suffix}").write_text("of before")
        (self.folder / "name").write_text("new")
        keys = [mock.Mock(post_quantum=False)]
        self.assertTrue(source.get_signed(source.Folder(self.folder), "name", target, keys))
        self.assertEqual(sorted(p.name for p in self.folder.glob("copy*")), ["copy"])
        (self.folder / "name.sig").write_text("one")
        (self.folder / "name.mldsa").write_text("two")
        source.get_signed(source.Folder(self.folder), "name", target, keys)
        self.assertEqual(sorted(p.name for p in self.folder.glob("copy*")), ["copy", "copy.sig"])
        source.get_signed(source.Folder(self.folder), "name", target, [mock.Mock(post_quantum=True)])
        self.assertEqual(files.read(Path(f"{target}.mldsa")), "two")
        self.assertFalse(source.get_signed(source.Folder(self.folder), "gone", target, keys))
        self.assertFalse(target.exists())


class Unpacked(Scratch):
    def setUp(self) -> None:
        super().setUp()
        with tarfile.open(self.folder / "package.tar.gz", "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("install.sh"))

    def unpack(self) -> bool:
        return source.unpack(self.folder / "package.tar.gz", self.folder / "pkg")

    def test_what_is_left_of_a_cut_try_goes(self) -> None:
        for name in ("pkg", "pkg.new", "pkg.old"):
            (self.folder / name / "left").mkdir(parents=True)
        self.assertTrue(self.unpack())
        self.assertEqual(sorted(p.name for p in self.folder.rglob("*")), ["install.sh", "package.tar.gz", "pkg"])

    def test_on_the_disk_before_it_takes_its_name(self) -> None:
        there: list[bool] = []
        with mock.patch.object(os, "sync", lambda: there.append((self.folder / "pkg").exists())):
            self.unpack()
        self.assertEqual(there, [False])

    def test_a_full_disk_is_no_package(self) -> None:
        with mock.patch.object(tarfile.TarFile, "extractall", side_effect=OSError(28, "full")):
            self.assertFalse(self.unpack())
        self.assertEqual(list(self.folder.iterdir()), [self.folder / "package.tar.gz"])


class Notice(Scratch):
    """A device of version 8; the notice speaks of a problem fixed in 9."""

    TEXT = "id=a1\nseverity=security\nfixed_in=9\ntext_en=Update\ntext_it=Aggiorna\nurl=https://example.test/a\n"

    def setUp(self) -> None:
        super().setUp()
        self.shared = self.folder / "share"
        (self.shared / "updates/notice").mkdir(parents=True)
        self.values: dict[str, str] = {"LANGUAGE": "en"}
        self.running, self.managed, self.good = "8", False, True
        real = notice.conf.Layers

        def layers() -> object:
            made = real(())
            made.layers = [self.values]
            return made

        def verify(*_: object) -> None:
            if not self.good:
                raise notice.signed.Refused("no")

        fakes.patch_all(
            self,
            (
                (paths, "EVENTS", self.folder / "events"),
                (paths, "NOTICE", self.folder / "shown"),
                (notice, "KEPT", self.folder / "kept"),
                (notice, "ASKED", self.folder / "asked"),
                (notice, "GONE", self.folder / "gone"),
                (notice, "BAD", self.folder / "bad"),
                (notice.conf, "Layers", layers),
                (notice.device, "version", lambda: self.running),
                (notice.central, "managed", lambda: self.managed),
                (notice.signed, "project", lambda: mock.Mock(post_quantum=False)),
                (notice.signed, "verify", verify),
            ),
        )

    def publish(self, text: str | None) -> None:
        """What the folder holds then; None = nothing."""
        there = self.shared / "updates/notice/NOTICE.txt"
        there.unlink(missing_ok=True)
        if text is not None:
            there.write_text(text)

    def shown(self, text: str | None = TEXT) -> str:
        self.publish(text)
        notice.check(self.shared)
        return files.read(paths.NOTICE) or ""

    def test_a_device_below_the_fix_shows_it_in_its_language(self) -> None:
        said = "id=a1\ntext=Update\nurl=https://example.test/a\nmanaged=no\nfixed_in=9\n"
        self.assertEqual(self.shown(), said)
        self.values["LANGUAGE"], self.managed = "IT", True
        self.assertIn("text=Aggiorna\n", self.shown())
        self.assertIn("managed=yes\n", self.shown())
        self.values["LANGUAGE"] = "de"
        self.assertIn("text=Update\n", self.shown())

    def test_not_from_the_fix_on_nor_without_a_version(self) -> None:
        self.shown()
        for running in ("9", "10", ""):
            with self.subTest(running):
                self.running = running
                self.assertEqual(self.shown(), "")
                self.assertFalse(paths.NOTICE.exists())

    def test_only_what_the_screen_can_show(self) -> None:
        said = self.shown(self.TEXT.replace("=Update", "=Up\x1bdate" + "x" * 500).replace("https://", "http://"))
        self.assertIn("text=Update" + "x" * 394 + "\n", said)
        self.assertIn("url=\n", said)

    def test_what_does_not_verify_leaves_the_last_good_one_and_is_an_event_once(self) -> None:
        self.shown()
        for text, good in (
            (self.TEXT.replace("=security", "=news"), True),
            (self.TEXT.replace("id=a1", "id=a 1"), True),
            (self.TEXT.replace("fixed_in=9", "fixed_in="), True),
            (self.TEXT.replace("text_en=Update", "text_en="), True),
            (self.TEXT.replace("=Update", "=Other"), False),
            ("", True),
        ):
            with self.subTest(text):
                self.good = good
                self.assertIn("text=Update\n", self.shown(text))
                self.assertEqual(self.shown(text), self.shown(text))
        events = (self.folder / "events").read_text()
        self.assertEqual(events.count("security notice ignored"), 6)

    def test_a_device_that_never_had_one_is_no_error(self) -> None:
        self.assertEqual((self.shown(None), self.shown(None), self.shown(None)), ("", "", ""))

    def test_gone_only_at_the_second_time(self) -> None:
        self.shown()
        self.assertNotEqual(self.shown(None), "")
        self.assertNotEqual(self.shown(), "")  # there again: the count starts over
        self.assertNotEqual(self.shown(None), "")
        self.assertEqual(self.shown(None), "")
        self.assertFalse(notice.KEPT.exists())
        self.assertFalse(notice.GONE.exists())

    def test_github_once_it_answered_not_for_three_hours_and_never_with_a_folder_to_ask(self) -> None:
        asked: list[tuple[str, str]] = []
        silent = [True]

        def release(repository: str, tag: str) -> source.Folder:
            asked.append((repository, tag))
            if silent[0]:
                return mock.Mock(get=mock.Mock(side_effect=source.Silent))
            return source.Folder(self.shared / "updates/notice")

        self.values["UPDATE_GITHUB"] = "o/r"
        self.publish(self.TEXT)
        with mock.patch.object(notice, "Release", release):
            notice.check()
            silent[0] = False
            notice.check()
            self.assertTrue(paths.NOTICE.is_file())
            notice.check()
            self.assertEqual(asked, [("o/r", "notice")] * 2)
            notice.ASKED.unlink()
            self.managed = True
            paths.NOTICE.unlink()
            notice.check()
            self.assertEqual(len(asked), 2)
            self.assertTrue(paths.NOTICE.is_file())  # the one kept is shown all the same

    def test_a_folder_says_nothing_of_when_github_was_asked(self) -> None:
        self.shown()
        self.assertFalse(notice.ASKED.exists())


class TheCommand(Scratch):
    def setUp(self) -> None:
        super().setUp()
        self.called: list[tuple[object, ...]] = []
        fakes.patch_all(self, [(work, "DIR", self.folder / "state/update")])
        for owner, name in ((check, "check"), (notice, "check"), (install, "install"), (install, "installed")):
            self.record(owner, name)

    def record(self, owner: object, name: str) -> None:
        def called(*args: object, **more: object) -> int:
            where = str(getattr(owner, "__name__", "")).rsplit(".", 1)[1]
            self.called.append((where, name, *args, *more.items()))
            return 7

        fakes.patch_all(self, [(owner, name, called)])

    def test_what_each_word_does(self) -> None:
        for words, code, done in (
            (["check", "/m"], 0, ("check", "check", Path("/m"))),
            (["check-github"], 0, ("check", "check")),
            (["check-notice"], 0, ("notice", "check", None)),
            (["check-notice", "/m"], 0, ("notice", "check", Path("/m"))),
            (["install", "9"], 7, ("install", "install", "9", ("back", False))),
            (["install", "9", "downgrade"], 7, ("install", "install", "9", ("back", True))),
            (["installed", "9", "/p"], 0, ("install", "installed", "9", Path("/p"))),
        ):
            with self.subTest(words):
                self.called.clear()
                self.assertEqual((main.main(words), self.called), (code, [done]))
        self.assertEqual((work.DIR.stat().st_mode & 0o777), 0o700)

    def test_anything_else_does_nothing(self) -> None:
        for words in (
            [],
            ["check-notice", "/m", "/n"],
            ["install", "9 9"],
            ["install", "9", "sideways"],
            ["installed", "a/b", "/p"],
        ):
            with self.subTest(words), contextlib.redirect_stderr(io.StringIO()) as said:
                self.assertEqual(main.main(words), 2)
                self.assertIn("usage:", said.getvalue())
        self.assertEqual(self.called, [])


if __name__ == "__main__":
    unittest.main()
