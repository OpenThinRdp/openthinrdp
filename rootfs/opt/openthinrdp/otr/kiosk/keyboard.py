"""The layout of the keyboard."""
from .. import paths, shell
from ..conf import Layers

OWN = {"it", "de", "fr", "es"}          # the languages whose usual keyboard has their name; the others type on an American one


def of_language(language: str) -> str:
    return language if language in OWN else "us"


def wanted(settings: Layers) -> str:
    return settings.get("KEYBOARD") or of_language(settings.get("LANGUAGE"))


async def use(layout: str) -> None:
    await shell.answer("setxkbmap", layout)
    for line in (await shell.answer("setxkbmap", "-query")).splitlines():
        if line.startswith("layout:"):
            (paths.KIOSK_RUN / "kiosk.kbd").write_text(f"{line.split()[1]}\n")      # what X really has, for the report
