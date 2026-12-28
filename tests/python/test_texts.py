"""The language files: read as text, never run; English where a translation has nothing that fits."""

import ast
import re
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import fakes
import places
from otr import device, paths, texts
from otr.settings import schema

ENGLISH = "LANG_NAME = E\nSIGNIN = Sign in\nHELP_X = c\nNEXT = Next\nHI = Hello %s\n"


def _nameless(item: str, found: dict[str, str]) -> bool:
    key, _, text = item.partition("@")[0].partition("=")
    name = text or key
    return key != "SHARE_TEST" and not any(map(found.get, (f"F_{name}", f"SEC_{name}", f"Label_{key}")))


class Files(unittest.TestCase):
    def setUp(self) -> None:
        self.home = places.folder_of(self)
        (self.home / "lang").mkdir()
        (self.home / "lang/en.txt").write_text(ENGLISH)
        fakes.patch_all(self, ((paths, "HOME", self.home), (paths, "STATE", self.home / "state")))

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


ROOT = Path(__file__).resolve().parents[2]
# a constant of the program that is a text: what is handed to say, show, ask or choose, and every word of these families
# (a refusal is often carried as a word to where it is said)
SAYING = ("say", "show", "ask", "choose")
KEY = re.compile(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)*")
FAMILY = re.compile(r"(BAD|BT|E|F|H|HX|INST|K|P|T|WP)_[A-Z0-9_]*[A-Z0-9]")


class WhatTheThinClientSays(unittest.TestCase):
    """The texts of every language, against what the program does."""

    def test_no_doubled_backslash_and_the_wait_of_a_switch_off(self) -> None:
        for file in sorted((ROOT / "translations").glob("*.txt")):
            said = dict(texts._entries(file.read_text(encoding="utf-8")))
            with self.subTest(file.name):
                for key in ("BAD_EAP_IDENTITY", "BAD_MGMT_USER"):
                    self.assertNotIn("\\\\", said[key])  # a screen shows the text as it is written
                self.assertIn(str(device.UPDATE_MOST // 60), said["WAIT_UPDATE"])


def constants(node: ast.AST) -> Iterator[str]:
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str) and KEY.fullmatch(child.value):
            yield child.value


def of_the_code() -> set[str]:
    """The keys of the texts the program names."""
    found: set[str] = set()
    for file in (ROOT / "rootfs/opt/openthinrdp/otr").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and node.args and getattr(node.func, "attr", "") in SAYING:
                found.update(constants(node.args[0]))
            elif isinstance(node, ast.Constant):
                found.update(key for key in constants(node) if FAMILY.fullmatch(key))
    return found


class Command(unittest.TestCase):
    def test_without_a_key_the_usage(self) -> None:
        with mock.patch("sys.stderr"):
            self.assertEqual(texts.main([]), 2)


class Image(unittest.TestCase):
    """Every text the program names is in every language of the image, not left in English or nowhere."""

    def setUp(self) -> None:
        files = sorted((ROOT / "translations").glob("*.txt"))
        self.languages = {file.stem: dict(texts._entries(file.read_text(encoding="utf-8"))) for file in files}
        self.assertGreater(len(self.languages), 1)

    def test_the_keys_of_the_code(self) -> None:
        keys = of_the_code()
        self.assertLessEqual({"BAD_HEALED", "BAD_CLOSEKEY", "LIVE_UNSAVED", "E_NOUSER"}, keys)
        for code, found in self.languages.items():
            with self.subTest(code):
                self.assertEqual(sorted(key for key in keys if not found.get(key)), [])

    def test_every_section_and_field_of_the_settings_page_has_a_name(self) -> None:
        nameless = []
        for section, items in schema.load().pages.items():
            for code, found in self.languages.items():
                if section != "-" and not found.get(section):
                    nameless.append(f"{code}: {section}")
                nameless += [f"{code}: {item}" for item in items if _nameless(item, found)]
        self.assertEqual(nameless, [])

    def test_every_value_of_every_choice_has_a_name(self) -> None:
        nameless = []
        for setting in schema.load().settings.values():
            values = set(setting.words().values()) - {""} if setting.kind.startswith("choice") else set()
            # a number can stay as it is written; a name of a value that is gone is one too many
            nameless += [f"{setting.key}={v}" for v in values - set(setting.names) if not v[0].isdigit()]
            nameless += [f"{setting.key}={v}: gone" for v in set(setting.names) - values]
            for code, found in self.languages.items():
                nameless += [f"{code}: {key}" for key in setting.names.values() if not found.get(key)]
        self.assertEqual(nameless, [])


if __name__ == "__main__":
    unittest.main()
