"""The layout of the keyboard."""

from .. import files, paths, shell
from ..conf import Layers

# the layouts offered, by the name they have in their own language
NAMES = {
    "us": "English (US)",
    "gb": "English (UK)",
    "it": "Italiano",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "pt": "Português",
    "br": "Português (Brasil)",
    "ch": "Schweiz / Suisse",
    "be": "Belgique / België",
    "nl": "Nederlands",
    "dk": "Dansk",
    "se": "Svenska",
    "no": "Norsk",
    "fi": "Suomi",
    "pl": "Polski",
    "cz": "Čeština",
    "hu": "Magyar",
    "tr": "Türkçe",
    "latam": "Español (Latinoamérica)",
}
OWN = {"it", "de", "fr", "es"}  # the languages whose usual keyboard has their name; the others type on an American one


def of_language(language: str) -> str:
    return language if language in OWN else "us"


def wanted(settings: Layers) -> str:
    return settings.get("KEYBOARD") or of_language(settings.get("LANGUAGE"))


async def use(layout: str) -> bool:
    """False: X did not say what it has, to be asked again."""
    await shell.answer("setxkbmap", layout)
    for line in files.lines(await shell.answer("setxkbmap", "-query")):
        if line.startswith("layout:"):
            (paths.KIOSK_RUN / paths.KEYBOARD).write_text(f"{line.split()[1]}\n")  # what X really has, for the report
            return True
    return False
