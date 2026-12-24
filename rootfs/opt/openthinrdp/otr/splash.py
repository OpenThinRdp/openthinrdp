"""The boot splash (Plymouth): always the picture and the colours of the image, never those of the management folder.

run splash: on the theme, and in the initramfs. run splash theme: on the theme only (the build of the image)."""

import hashlib
import re
import sys
from pathlib import Path

from . import conf, device, events, files, initramfs, paths, shell
from .colours import RGB, background, is_light

THEME = Path("/usr/share/plymouth/themes/openthinrdp")
LOGO, SCRIPT = "logo.png", "openthinrdp.script"
SHOWN = paths.STATE / "branding/splash-applied"  # what the initramfs has
COLOUR = r"^Window\.SetBackground{}Color\((.*)\);"  # {}: Top or Bottom


def picture(top: RGB, bottom: RGB) -> Path:
    """The one of the image. The project's own has a glow made for dark colours: on light ones the same logo on its dark
    card. A picture of the site has no card beside it."""
    ours = paths.HOME / "branding"
    card = ours / "splash-card.png"
    return card if is_light(top, bottom) and card.is_file() else ours / "splash.png"


def _wanted() -> tuple[Path, str, str]:
    """The picture and the two colours, as Plymouth writes them: the device's own settings do not count."""
    image = conf.Layers((paths.SITE, paths.DEFAULTS))
    ends = background(image.get("BG_TOP"), image.get("BG_BOTTOM"))
    top, bottom = (", ".join(f"{part:.3f}" for part in end) for end in ends)
    return picture(*ends), top, bottom


def _mark(chosen: Path, top: str, bottom: str) -> str:
    return hashlib.sha256(chosen.read_bytes() + f"{top}|{bottom}\n".encode()).hexdigest()


def _on_theme() -> str:
    """The mark of what the theme shows now."""
    script = files.read(THEME / SCRIPT) or ""
    found = [re.search(COLOUR.format(end), script, re.MULTILINE) for end in ("Top", "Bottom")]
    top, bottom = (match[1] if match else "" for match in found)
    return _mark(THEME / LOGO, top, bottom)


def write() -> None:
    chosen, *ends = _wanted()
    script = files.read(THEME / SCRIPT) or ""
    for end, colour in zip(("Top", "Bottom"), ends):
        script = re.sub(COLOUR.format(end), f"Window.SetBackground{end}Color({colour});", script, flags=re.MULTILINE)
    (THEME / LOGO).write_bytes(chosen.read_bytes())
    files.write(THEME / SCRIPT, script)


def check() -> None:
    """At every report. In a unit of its own when it changes: the initramfs takes minutes on a slow device."""
    if not device.installed() or not (THEME / SCRIPT).is_file():
        return
    if not SHOWN.exists():  # the theme is in the initramfs of the image, or of the version before
        SHOWN.parent.mkdir(parents=True, exist_ok=True)
        files.write(SHOWN, f"{_on_theme()}\n")
    if files.value(SHOWN) != _mark(*_wanted()):
        shell.apart("openthinrdp-splash", paths.HOME / "run", "splash", options=("--nice=10",))


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["theme"]):
        print("usage: run splash [theme]", file=sys.stderr)
        return 2
    write()
    if arguments:
        return 0
    try:
        initramfs.rebuild()
    except OSError as why:
        events.event(f"boot splash: {why}, tried again at the next report")
        return 1
    files.write(SHOWN, f"{_on_theme()}\n")
    events.event("boot splash: the image's own again (shown from the next restart)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
