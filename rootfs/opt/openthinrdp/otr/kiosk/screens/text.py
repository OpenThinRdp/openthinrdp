"""To be written (branch kiosk-screens)."""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..state import Kiosk


async def diagnostics(kiosk: "Kiosk") -> None:
    raise NotImplementedError
