"""The look of the screens: colours and pictures of the organization, the scale of the monitor."""
import re
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Gdk, GdkPixbuf, Gtk

from ... import files, paths
from ...conf import Layers

RGB = tuple[float, float, float]
WHITE: RGB = (1, 1, 1)
DARK: RGB = (0.06, 0.09, 0.16)
ACCENT: RGB = (0.15, 0.39, 0.92)
COLOURS: dict[str, RGB] = {"ok": (0.09, 0.64, 0.29), "warn": (0.85, 0.47, 0.02), "error": (0.86, 0.15, 0.15)}     # the others: ACCENT
SCALES = {"100", "125", "150", "175", "200"}
SENT, OWN = paths.STATE / "branding", paths.HOME / "branding"
WIDE = 3200                         # pixels: from here on a monitor is read from too far for 100%

_scale = 1.0


def dp(size: float) -> int:
    """A size written for 100%, in pixels of the monitor. GTK scales by whole numbers only."""
    return round(size * _scale)


def rgb(colour: str, default: str) -> RGB:
    found = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", colour) or re.fullmatch(r"#(..)(..)(..)", default)
    assert found
    red, green, blue = (int(part, 16) / 255 for part in found.groups())
    return red, green, blue


def is_light(*colours: RGB) -> bool:
    """The brightness an eye perceives, on average over half."""
    return sum(0.299 * red + 0.587 * green + 0.114 * blue for red, green, blue in colours) > len(colours) / 2


@dataclass(frozen=True)
class Look:
    top: RGB
    bottom: RGB
    splash: Path
    logo: Path
    scale: float
    changed: tuple[int, ...] = ()           # when the pictures were written: the same name can hold a new picture

    @classmethod
    def of(cls, settings: Layers, widest: int) -> "Look":
        """The pictures sent by the manager win over those of the image. The project's own boot picture has a glow made
        for dark colours: on light ones the same logo on its dark card."""
        top, bottom = rgb(settings.get("BG_TOP"), "#1b2733"), rgb(settings.get("BG_BOTTOM"), "#000000")
        splash, logo = SENT / "splash.png", SENT / "logo.png"
        if not splash.is_file():
            splash = OWN / ("splash-card.png" if is_light(top, bottom) else "splash.png")
        if not logo.is_file():
            logo = Path(settings.get("LOGO"))
        chosen = settings.get("DISPLAY_SCALE")
        scale = int(chosen) if chosen in SCALES else 200 if widest >= WIDE else 100
        return cls(top, bottom, splash, logo, scale / 100, tuple(p.stat().st_mtime_ns for p in (splash, logo) if p.is_file()))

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
    except Exception:                       # GLib.Error, for a file missing, cut or of another kind
        return None
    ratio = min(_scale, width * _scale / picture.get_width(), height * _scale / picture.get_height())
    size = [max(1, round(side * ratio)) for side in (picture.get_width(), picture.get_height())]
    return picture.scale_simple(*size, GdkPixbuf.InterpType.BILINEAR if ratio < 1 else GdkPixbuf.InterpType.HYPER)
