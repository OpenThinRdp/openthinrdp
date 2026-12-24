"""The kiosk, what needs no screen: the monitors."""

import asyncio
import unittest
from unittest import mock

from otr.kiosk import monitors, network
from fakes import layers, patch_all

TWO = """Screen 0: minimum 320 x 200, current 3840 x 1080, maximum 16384 x 16384
DP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
\tmax bpc: 16 
\t\trange: (8, 16)
\tlink-status: Good 
   1920x1080     60.00*+  50.00  
   1280x720      60.00  
HDMI-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 527mm x 296mm
   1920x1080     60.00*+
   1280x1024     60.00  
DP-2 disconnected (normal left inverted right x axis y axis)
"""
CLONE = TWO.replace("+1920+0", "+0+0")
DARK = TWO.replace("1920x1080+1920+0 ", "").replace(
    "HDMI-1 connected (normal left inverted right x axis y axis) 527mm x 296mm\n   1920x1080     60.00*+",
    "HDMI-1 connected (normal left inverted right x axis y axis) 527mm x 296mm\n   1920x1080     60.00 +",
)
SIDE = "--output DP-1 --pos 0x0 --output HDMI-1 --right-of DP-1"
TURNED = "--output HDMI-1 --pos 0x0 --output DP-1 --right-of HDMI-1"


class Monitors(unittest.TestCase):
    def test_what_x_says(self) -> None:
        first, second = monitors.read(TWO)
        self.assertEqual(
            (first.name, first.primary, first.place, first.width, first.depth),
            ("DP-1", True, (0, 0), 1920, (16, 8, 16)),
        )
        self.assertEqual(
            (second.mode, second.preferred, second.modes), ("1920x1080", "1920x1080", ["1920x1080", "1280x1024"])
        )
        self.assertIsNone(monitors.read(DARK)[1].place)

    def test_what_is_asked_to_x(self) -> None:
        cases = (
            (TWO, {}, ""),
            (CLONE, {}, ""),  # the same picture stays so without an order
            (DARK, {}, f"--output HDMI-1 --mode 1920x1080 {SIDE}"),
            (
                TWO,
                {"DISPLAY_RESOLUTION": "1280x1024"},
                f"--output HDMI-1 --mode 1280x1024 {SIDE}",
            ),  # the other one does not have it
            (TWO, {"DISPLAY_ORDER": "2,1"}, TURNED),
            (TWO, {"DISPLAY_ORDER": "1,2", "DISPLAY_PRIMARY": "2"}, f"--output HDMI-1 --primary {SIDE}"),
            (TWO, {"DISPLAY_ORDER": "7,9;reboot", "DISPLAY_PRIMARY": "$(reboot)"}, ""),
            (CLONE, {"DISPLAY_ORDER": "2"}, TURNED),
            (TWO, {"DISPLAY_MAX_BPC": "4"}, f"--output DP-1 --set max bpc 8 {SIDE}"),
            (TWO, {"DISPLAY_MAX_BPC": "auto"}, ""),
        )
        for said, values, asked in cases:
            with self.subTest(values=values):
                self.assertEqual(" ".join(monitors.wanted(monitors.read(said), layers(**values))), asked)


class Watching(unittest.IsolatedAsyncioTestCase):
    async def test_a_monitor_still_dark_is_tried_again_without_an_event(self) -> None:
        # a monitor that wakes after X says nothing more of itself
        plugged: asyncio.Queue[None] = asyncio.Queue()
        seen = [monitors.read(said) for said in (DARK, DARK, TWO, TWO)]
        arrange = mock.AsyncMock(side_effect=seen)
        patch_all(
            self,
            (
                (monitors.uevents, "Changes", lambda _: mock.Mock(next=plugged.get)),
                (monitors, "DARK_AGAIN", 0.02),
                (monitors.Monitors, "arrange", arrange),
            ),
        )
        watching = asyncio.create_task(monitors.Monitors(layers()).watch())
        await asyncio.sleep(0.2)
        self.assertEqual(arrange.await_count, 3)  # lit: only an event brings it back
        plugged.put_nowait(None)
        await asyncio.sleep(0.05)
        self.assertEqual(arrange.await_count, 4)
        watching.cancel()


class Network(unittest.TestCase):
    def test_bars(self) -> None:
        self.assertEqual([network.bars(dbm) for dbm in (-90, -75, -65, -55, -30)], [1, 2, 3, 4, 4])


if __name__ == "__main__":
    unittest.main()
