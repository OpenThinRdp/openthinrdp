"""What is typed or looked up is never translated: the names of settings, their values, paths, file names and
addresses of the English text are the same in every language. The screen names a text quotes, and the steps of its
menu paths, are the ones that language shows."""

import re
import unittest
from pathlib import Path

import fakes  # noqa: F401  (the path of the program)
from otr import texts

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "rootfs/opt/openthinrdp/settings.schema"
# a key and why its English literal may be worded in the translation
EXCEPTIONS = {
    "HcSetCriticalHint": "off is the state of a virtual machine there, not a value to type",
}
# the screen names a help text goes through, where the English one has no quotes around them
CITED = {
    "H_WEB": ("WEB_NONE", "WEB_APP", "F_BROWSER", "KIOSK"),
    "H_NETWORK": ("STATIC",),
    "H_SESSIONBAR": ("OFF",),
    "H_WIFI": ("ON",),
}
# a quoted word or menu step that is not a name of ours on screen
NOT_OURS = {
    "ErrRemoteNoSshExe": "the names are Windows'",
    "TestBadToken": "the names are GitHub's",
    "NoticeHelp_gotify": "the names are Gotify's",
    "NoticeHelp_eventlog": "the name of an event source, the same in every language",
    "H_USBLOCAL": "all is the value of USB_MODE",
    "AndErrKeepalive": "off is a value to type",
}
QUOTED = re.compile(r'"([^"\n]{2,45})"|“([^”\n]{2,45})”|«\s*([^»\n]{2,45}?)\s*»')
STEPS = re.compile(r"[A-Z][\w-]*(?: [\w'-]+){0,4}(?: > [A-Z][\w-]*(?: [\w'-]+){0,4})+")


def language(path: Path) -> dict[str, str]:
    return dict(texts._entries(path.read_text(encoding="utf-8")))


def patterns() -> list[re.Pattern[str]]:
    schema = SCHEMA.read_text(encoding="utf-8")
    settings = re.findall(r"^([A-Z][A-Z0-9_]+) ", schema, re.MULTILINE)
    values = {"system", "latest"}
    for choices in re.findall(r"^(?:%\w+|[A-Z][A-Z0-9_]+) +choice!? +(.+)$", schema, re.MULTILINE):
        values.update(word.split("=")[0] for word in choices.split() if word != "-")
    names = "|".join([r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", *(key for key in settings if "_" not in key)])
    words = "|".join(sorted(map(re.escape, values), key=len, reverse=True))
    endings = "txt|crt|cer|conf|zip|exe|msi|ps1|psm1|json|csv|log|sh|png|pfx|key|vhdx|iso|img|rdp|xml|cmd|deb|ovpn|pem"
    return [
        re.compile(pattern)
        for pattern in (
            rf"(?<!DOMAIN\\)\b(?!DOMAIN\\)(?:{names})\b",  # DOMAIN\user is a placeholder
            rf"(?<![\w.-])(?:{words})(?= = )",  # a value and what it means
            r"\b(?:system|latest)(?=, or (?:a|the name)\b| for the group)|(?<=with )system\b",
            r"(?<![\w<.])/(?:etc|var|opt|usr|run|dev|home|tmp|boot|media|mnt|sys|proc)\b(?:[\w./-]*[\w/])?",
            rf"[\w-]*\.(?:{endings})\b",
            r"https?://[\w.-]*\w",
        )
    ]


def label(text: str) -> str:
    """A name as another text writes it: without the dots, the colon or the unit of its field."""
    return re.sub(r"\s*[(（].*[)）]$", "", text).rstrip(".:…：。 ")


def quoted(text: str, names: dict[str, list[str]]) -> set[str]:
    """The screen names of the English text: what it quotes and the steps of its menu paths."""
    found = {next(filter(None, groups)) for groups in QUOTED.findall(text)}
    for path in STEPS.findall(text):
        for at, step in enumerate(path.split(" > ")):
            words = step.split(" ")
            # the first step ends a sentence, the others start one
            parts = (words[i:] if at == 0 else words[: len(words) - i] for i in range(len(words)))
            found.add(next((name for name in map(" ".join, parts) if name in names), ""))
    return found & set(names)


def _wanted(english: dict[str, str]) -> dict[str, list[list[str]]]:
    """For each text, the names it cites: each name as the keys that can say it."""
    names: dict[str, list[str]] = {}
    for key, text in english.items():
        if len(text) <= 45 and not set("{%") & set(text):
            names.setdefault(label(text), []).append(key)
    wanted = {key: [names[label(english[used])] for used in labels] for key, labels in CITED.items()}
    for key, text in english.items():
        if key not in NOT_OURS:
            said = [names[name] for name in quoted(text, names) if key not in names[name]]
            wanted.setdefault(key, []).extend(said)
    return wanted


def _not_said(said: dict[str, str], wanted: dict[str, list[list[str]]]) -> dict[str, list[str]]:
    return {
        key: sorted({label(said[k]) for k in keys})
        for key, lists in wanted.items()
        for keys in lists
        if not any(label(said[k]).lower() in said[key].lower() for k in keys)
    }


def _lost(said: dict[str, str], literals: dict[str, set[str]]) -> dict[str, list[str]]:
    return {
        key: sorted(found for found in wanted if found not in said[key])
        for key, wanted in literals.items()
        if key in said and any(found not in said[key] for found in wanted)
    }


class Names(unittest.TestCase):
    def test_a_text_names_what_the_screen_shows(self) -> None:
        english = language(ROOT / "translations/en.txt")
        wanted = _wanted(english)
        for path in sorted((ROOT / "translations").glob("*.txt")):
            said = language(path)
            other = _not_said(said, wanted)
            with self.subTest(path.stem):
                self.assertEqual(other, {})


class Literals(unittest.TestCase):
    def test_the_same_in_every_language(self) -> None:
        english = language(ROOT / "translations/en.txt")
        finds = patterns()
        literals = {
            key: {found for find in finds for found in find.findall(text)}
            for key, text in english.items()
            if key not in EXCEPTIONS
        }
        for path in sorted((ROOT / "translations").glob("*.txt")):
            said = language(path)
            lost = _lost(said, literals)
            with self.subTest(path.stem):
                self.assertEqual(lost, {})


if __name__ == "__main__":
    unittest.main()
