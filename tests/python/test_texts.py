"""The language files: read as text, never run; English where a translation has nothing that fits."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr import paths, texts

ENGLISH = "LANG_NAME = E\nSIGNIN = Sign in\nHELP_X = c\nNEXT = Next\nHI = Hello %s\n"


class Files(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / "lang").mkdir()
        (self.home / "lang/en.txt").write_text(ENGLISH)
        for name in ("HOME", "STATE"):
            patch = mock.patch.object(paths, name, self.home / ("" if name == "HOME" else "state"))
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_translation_over_english(self) -> None:
        (self.home / "lang/xx.txt").write_bytes(
            b"\xef\xbb\xbfLANG_NAME = X\r\nSIGNIN =\r\n  HELP_X  =  a\r\n  | b\r\n|c\r\n"
            b"[devices]\r\nNOT_A_KEY = z\nHI = x %x %s\n"
        )
        said = texts.Texts("xx")
        for key, text in (
            ("LANG_NAME", "X"),
            ("SIGNIN", "Sign in"),
            ("HELP_X", " a\nb\nc"),
            ("NEXT", "Next"),
            ("HI", "Hello %s"),
            ("NOT_A_KEY", ""),
        ):
            with self.subTest(key):
                self.assertEqual(said.say(key), text)

    def test_the_values_in_their_places(self) -> None:
        for values, text in (
            (("a",), "a of %s"),
            (("a", "%s"), "a of %s"),
            (("a", "b", "c"), "a of b"),
            ((), "%s of %s"),
        ):
            with self.subTest(values):
                self.assertEqual(texts.filled("%s of %s", values), text)

    def test_code_stays_text(self) -> None:
        evil = '$(touch /tmp/otr-pwn) `id` $HOME "q"'
        (self.home / "lang/xx.txt").write_text(f"SIGNIN = {evil}\n")
        self.assertEqual(texts.Texts("xx").say("SIGNIN"), evil)


class Image(unittest.TestCase):
    """The texts some pages need are in every language of the image, not left in English."""

    def test_translated(self) -> None:
        keys = (
            "BAD_HEALED",
            "BAD_WIFIKEYLOST",
            "LIVE_UNSAVED",
            "LIVE_SAVING",
            "F_SESSIONBAR",
            "H_SESSIONBAR",
            "F_CLOSEKEY",
            "BAD_CLOSEKEY",
            "WP_ADDED",
            "WP_FORGET",
            "WP_FORGOTTEN",
            "WP_AWAY",
            "WP_KNOWN_MAIN",
            "WP_KNOWN_EXTRA",
        )
        languages = sorted((paths.HOME / "lang").glob("*.txt"))
        self.assertGreater(len(languages), 1)
        for language in languages:
            found = dict(texts._entries(language.read_text(encoding="utf-8")))
            with self.subTest(language.stem):
                self.assertEqual([key for key in keys if not found.get(key)], [])


if __name__ == "__main__":
    unittest.main()
