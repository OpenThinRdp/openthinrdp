"""The texts of the screens in the language of the device, and what a language file from outside must be.
run texts KEY [VALUE ...]: one text on standard output, for the programs in shell."""

import re
import sys
import time
from collections.abc import Iterator
from pathlib import Path

from . import conf, files, paths

ENTRY = re.compile(r"[ \t]*([A-Za-z][A-Za-z0-9_]*)[ \t]*= ?(.*)", re.DOTALL)
CONTINUED = re.compile(r"[ \t]*\| ?(.*)", re.DOTALL)
TAG = re.compile(r"</?(?:b|small|code)>")
# a line of a language file that is no text: blank or a comment, the name of a section
BLANK = re.compile(r"[ \t]*(#.*)?|[ \t]*\[[A-Za-z]+\][ \t]*", re.DOTALL)
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LARGEST_FILE, LONGEST_LINE = 2 * 1024 * 1024, 4096


def _image(language: str) -> Path:
    """Its file in the image."""
    return paths.HOME / "lang" / f"{language}.txt"


class Unfit(Exception):
    """Why a language file is not taken."""


def _entries(text: str) -> Iterator[tuple[str, str]]:
    key, lines = "", []
    for line in text.removeprefix("\ufeff").split("\n"):
        line = line.removesuffix("\r")
        if more := CONTINUED.fullmatch(line):
            lines.append(more[1])
            continue
        if key:
            yield key, "\n".join(lines)
        entry = ENTRY.fullmatch(line)
        key, lines = (entry[1], [entry[2]]) if entry else ("", [])
    if key:
        yield key, "\n".join(lines)


def _english() -> dict[str, str]:
    return dict(_entries(files.read(_image("en")) or ""))


def _shape(text: str) -> tuple[int, int, bool]:
    """What a translation must have as English does: the places for values, the <...> that are no markup, no other %."""
    rest = text.replace("%%", "")
    bare = re.sub(r"%[sd]", "", rest)
    odd = sum(not TAG.fullmatch(tag) for tag in re.findall(r"<[^>]*>?", text))
    return len(re.findall(r"%[sd]", rest)), odd, "%" in bare


def fits(text: str, english: str) -> bool:
    places, odd, percent = _shape(text)
    e_places, e_odd, _ = _shape(english)
    return places == e_places and odd == e_odd and not (places and percent)


def _checked_text(file: Path) -> str:
    """The text of a language file, every line of it one of a language file."""
    if not file.is_file():
        raise Unfit("no such file")
    if file.stat().st_size > LARGEST_FILE:
        raise Unfit("larger than 2 MB")
    try:
        text = file.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        raise Unfit("not UTF-8 text") from e
    started = False
    for number, line in enumerate(text.removeprefix("\ufeff").split("\n"), 1):
        line = line.removesuffix("\r")
        if len(line.encode()) > LONGEST_LINE:
            raise Unfit(f"line {number} is longer than {LONGEST_LINE} bytes")
        if BLANK.fullmatch(line):
            started = False
        elif CONTROL.search(line):
            raise Unfit(f"line {number}: a control character")
        elif CONTINUED.fullmatch(line):
            if not started:
                raise Unfit(f"line {number} goes on a text (|) with no text before it")
        elif ENTRY.fullmatch(line):
            started = True
        else:
            raise Unfit(f"line {number} is not key = text")
    return text


def _list(what: str, keys: list[str]) -> list[str]:
    more = f" and {len(keys) - 10} more" if len(keys) > 10 else ""
    return [f"{what}: {' '.join(keys[:10])}{more}"] if keys else []


def check(file: Path, code: str | None) -> list[str]:
    """The notes of a file that can be taken (keys this version does not have, texts kept in English); Unfit: why it
    cannot. CODE is the name it will have. The manager checks the same before it puts a file in the folder."""
    if code is not None and (not re.fullmatch(r"[a-z]{2}", code) or code == "en"):
        raise Unfit("the name must be the two letters of the language, as pt.txt (en is the image's)")
    found = dict(_entries(_checked_text(file)))
    if not found.get("LANG_NAME"):
        raise Unfit("the line LANG_NAME = ... with the name of the language is missing")
    english = _english()
    return _list("keys this version does not have, ignored", [key for key in found if key not in english]) + _list(
        "texts kept in English (not the same %s as English, a % that is not %s, %d or %%, or a <...> "
        "English does not have)",
        [key for key, text in found.items() if key in english and text and not fits(text, english[key])],
    )


def filled(text: str, values: tuple[str, ...]) -> str:
    """Each %s of TEXT a value, in their order; one more than the values stays."""
    left = iter(values)
    return re.sub("%s", lambda place: next(left, place[0]), text)


def file_of(language: str) -> Path | None:
    """The file of a language: the management folder's (it may improve one of the image), else the image's."""
    if not re.fullmatch(r"[a-z]{2}", language):
        return None
    image, folder = _image(language), paths.STATE / "lang" / f"{language}.txt"
    return next((f for f in ([image] if language == "en" else [folder, image]) if f.is_file()), None)


def languages() -> list[str]:
    """Those with a file, of the image or of the management folder; English first."""
    found = {f.stem for folder in (paths.HOME / "lang", paths.STATE / "lang") for f in folder.glob("??.txt")}
    return ["en", *sorted(found - {"en"})]


def name_of(language: str) -> str:
    """The name a language gives itself; one whose file is not the image's says that it is not signed."""
    own = Texts(language)
    name = own.say("LANG_NAME") or language
    used, image = file_of(language), _image(language)
    if used and used != image and files.read(used) != files.read(image):
        return own.say("LANG_UNSIGNED", name)
    return name


class Texts:
    """Every text of English, translated where the language has one that keeps its shape."""

    def __init__(self, language: str) -> None:
        self.texts = _english()
        own = file_of(language) if language != "en" else None
        for key, text in _entries((files.read(own) or "") if own else ""):
            if text and key in self.texts and fits(text, self.texts[key]):
                self.texts[key] = text

    def say(self, key: str, *values: str) -> str:
        """The text, each %s in it a value (a value is never read as a format)."""
        return filled(self.texts.get(key, ""), values)

    def show(self, key: str, *values: str) -> str:
        """The text as a screen shows it, without the markup; the values stay as they are."""
        return filled(TAG.sub("", self.texts.get(key, "")).replace("\\n", "\n"), values)


def hour(settings: conf.Layers, seconds: bool = False) -> str:
    """The time of now as the settings want it: 24 hours, or 12 with AM and PM (CLOCK=12)."""
    if settings.get("CLOCK") != "12":
        return time.strftime("%H:%M:%S" if seconds else "%H:%M")
    return time.strftime("%I:%M:%S %p" if seconds else "%I:%M %p").lstrip("0")


def main(arguments: list[str]) -> int:
    if not arguments:
        print("usage: run texts KEY [VALUE ...]", file=sys.stderr)
        return 2
    key, *values = arguments
    print(Texts(conf.for_words().get("LANGUAGE")).say(key, *values))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
