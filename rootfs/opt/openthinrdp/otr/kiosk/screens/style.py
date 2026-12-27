"""The look of the screens: colours and pictures of the organization, the scale of the monitor."""

import re
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Gdk, GdkPixbuf, Gtk

from ... import files, paths, splash
from ...colours import RGB, background, is_light
from ...conf import Layers

WHITE: RGB = (1, 1, 1)
DARK: RGB = (0.06, 0.09, 0.16)
ACCENT: RGB = (0.15, 0.39, 0.92)
COLOURS: dict[str, RGB] = {
    "ok": (0.09, 0.64, 0.29),
    "warn": (0.85, 0.47, 0.02),
    "error": (0.86, 0.15, 0.15),
}  # the others: ACCENT
SCALES = ("100", "125", "150", "175", "200")
SENT, OWN = paths.STATE / "branding", paths.HOME / "branding"
WIDE = 3200  # pixels: from here on a monitor is read from too far for 100%

# the one state shared here, on purpose: there is one screen and one scale, set by use() with the style, and dp() sizes
# every widget of every page; handed around it would be a parameter of all of them
_scale = 1.0


def dp(size: float) -> int:
    """A size written for 100%, in pixels of the monitor. GTK scales by whole numbers only."""
    return round(size * _scale)


@dataclass(frozen=True)
class Look:
    top: RGB
    bottom: RGB
    splash: Path
    logo: Path
    scale: float
    changed: tuple[int, ...] = ()  # when the pictures were written: the same name can hold a new picture

    @classmethod
    def of(cls, settings: Layers, widest: int) -> "Look":
        """The pictures sent by the manager win over those of the image."""
        top, bottom = background(settings.get("BG_TOP"), settings.get("BG_BOTTOM"))
        boot, logo = SENT / "splash.png", SENT / "logo.png"
        if not boot.is_file():
            boot = splash.picture(top, bottom)
        if not logo.is_file():
            logo = Path(settings.get("LOGO"))
        chosen = settings.get("DISPLAY_SCALE")
        scale = int(chosen) if chosen in SCALES else 200 if widest >= WIDE else 100
        return cls(
            top, bottom, boot, logo, scale / 100, tuple(p.stat().st_mtime_ns for p in (boot, logo) if p.is_file())
        )

    @property
    def light(self) -> bool:
        return is_light(self.top, self.bottom)

    @property
    def ink(self) -> RGB:
        """Text and icons drawn straight on the background."""
        return DARK if self.light else WHITE


def css(scale: float) -> bytes:
    text = files.read(Path(__file__).with_name("style.css")) or ""
    if scale != 1:
        text = re.sub(r"(\d+(?:\.\d+)?)px", lambda size: f"{max(1, round(float(size[1]) * scale))}px", text)
        # the arrows and the items of the lists come from the theme of GTK, at its own size
        text += f"combobox arrow, menuitem arrow {{ -gtk-icon-transform: scale({scale:.2f}); }}"
        text += f"menu menuitem {{ font-size: {round(15 * scale)}px; min-height: {round(30 * scale)}px; }}"
    return text.encode()


def use(look: Look, before: Gtk.CssProvider | None) -> Gtk.CssProvider:
    """The style of every screen from now on, in place of the one BEFORE."""
    global _scale
    _scale = look.scale
    screen, style = Gdk.Screen.get_default(), Gtk.CssProvider()
    style.load_from_data(css(look.scale))
    if before:
        Gtk.StyleContext.remove_provider_for_screen(screen, before)
    Gtk.StyleContext.add_provider_for_screen(screen, style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    return style


def pixels(file: Path, width: float, height: float) -> GdkPixbuf.Pixbuf | None:
    """The picture within WIDTH x HEIGHT (at 100%), never larger than it is at 100%; None = not a picture."""
    try:
        picture = GdkPixbuf.Pixbuf.new_from_file(str(file))
    except Exception:  # noqa: BLE001 - GLib.Error, for a file missing, cut or of another kind
        return None
    ratio = min(_scale, width * _scale / picture.get_width(), height * _scale / picture.get_height())
    size = [max(1, round(side * ratio)) for side in (picture.get_width(), picture.get_height())]
    return picture.scale_simple(*size, GdkPixbuf.InterpType.BILINEAR if ratio < 1 else GdkPixbuf.InterpType.HYPER)
