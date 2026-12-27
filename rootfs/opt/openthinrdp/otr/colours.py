"""The colours of the settings: "#rrggbb"."""

import re

RGB = tuple[float, float, float]  # 0 to 1


def rgb(colour: str, default: str) -> RGB:
    """DEFAULT when COLOUR is not one."""
    found = re.fullmatch("#[0-9a-fA-F]{6}", colour)
    red, green, blue = bytes.fromhex((colour if found else default)[1:])
    return red / 255, green / 255, blue / 255


def is_light(*colours: RGB) -> bool:
    """The brightness an eye perceives, on average over half."""
    return sum(0.299 * red + 0.587 * green + 0.114 * blue for red, green, blue in colours) > len(colours) / 2


def background(top: str, bottom: str) -> tuple[RGB, RGB]:
    """BG_TOP and BG_BOTTOM."""
    return rgb(top, "#1b2733"), rgb(bottom, "#000000")
