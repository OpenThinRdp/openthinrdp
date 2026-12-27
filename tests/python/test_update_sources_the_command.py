"""Where updates and the security notice come from: a folder, a release on a server, and the command that asks."""

import contextlib
import io
import unittest
from pathlib import Path

import fakes
from otr.updates import check, install, main, notice, work
from update_sources_room import Scratch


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
