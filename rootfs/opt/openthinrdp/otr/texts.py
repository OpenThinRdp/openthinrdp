"""The texts of the screens in the language of the device (the rules: lib/lang.sh, which the shell programs still use)."""
import re
import time
from collections.abc import Iterator
from pathlib import Path

from . import conf, files, paths

ENTRY = re.compile(r"[ \t]*([A-Za-z][A-Za-z0-9_]*)[ \t]*= ?(.*)", re.DOTALL)
CONTINUED = re.compile(r"[ \t]*\| ?(.*)", re.DOTALL)
TAG = re.compile(r"</?(?:b|small|code)>")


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


def filled(text: str, values: tuple[str, ...]) -> str:
    parts = text.split("%s")
    return "".join(part + value for part, value in zip(parts[:-1], values)) + "%s".join(parts[min(len(values), len(parts) - 1):])


def file_of(language: str) -> Path | None:
    """The file of a language: the management folder's (it may improve one of the image), else the image's."""
    if not re.fullmatch(r"[a-z]{2}", language):
        return None
    image = paths.HOME / "lang" / f"{language}.txt"
    folder = paths.STATE / "lang" / f"{language}.txt"
    return next((f for f in ([image] if language == "en" else [folder, image]) if f.is_file()), None)


def languages() -> list[str]:
    """Those with a file, of the image or of the management folder; English first."""
    found = {f.stem for folder in (paths.HOME / "lang", paths.STATE / "lang") for f in folder.glob("??.txt")}
    return ["en", *sorted(found - {"en"})]


def name_of(language: str) -> str:
    """The name a language gives itself; one whose file is not the image's says that it is not signed."""
    name = Texts(language).say("LANG_NAME") or language
    used, image = file_of(language), paths.HOME / "lang" / f"{language}.txt"
    if used and used != image and files.read(used) != files.read(image):
        return Texts(language).say("LANG_UNSIGNED", name)
    return name


class Texts:
    """Every text of English, translated where the language has one that keeps its shape."""

    def __init__(self, language: str) -> None:
        self.texts = dict(_entries(files.read(paths.HOME / "lang" / "en.txt") or ""))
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
