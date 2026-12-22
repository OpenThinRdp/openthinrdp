"""To be written (branch kiosk-screens)."""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..state import Kiosk


async def choose(kiosk: "Kiosk") -> tuple[str, str]:
    raise NotImplementedError
