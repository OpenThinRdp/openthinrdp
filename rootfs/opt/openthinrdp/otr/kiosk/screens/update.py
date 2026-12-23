"""The notice in the corner while a software update installs itself (the page before a power off is power.py's)."""

import asyncio
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import device
from .icons import icon
from .message import popup
from .style import dp
from .widgets import column, label, row

if TYPE_CHECKING:
    from ..state import Kiosk

EVERY = 0.7  # seconds


async def watch(kiosk: "Kiosk") -> None:
    """For as long as the kiosk runs: there while an update installs and nothing else is on the screen."""
    window = None
    try:
        while True:
            kiosk.update_due.clear()
            done = None if kiosk.busy else device.updating()
            if done is None and window:
                window.destroy()
                window = None
            elif done is not None and not window:
                bar, text = Gtk.ProgressBar(), label(kiosk.say.show("UPDATE_RUNNING"), "text", chars=34, left=True)
                bar.set_size_request(dp(260), -1)
                window = popup(row(icon("update", size=28), column(text, bar, gap=6), gap=14))
            if done is not None:
                bar.set_fraction(done / 100)
            if window:  # its progress, and an updater that ends without a word
                await asyncio.sleep(EVERY)
            else:
                await kiosk.update_due.wait()
    finally:
        if window:
            window.destroy()
