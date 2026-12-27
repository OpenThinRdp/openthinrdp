"""The kiosk, what needs no screen: the monitors."""

import asyncio
import contextlib
import unittest
from typing import Any, Self
from unittest import mock

from fakes import layers, patch_all
from otr.kiosk import monitors, network
from otr.kiosk.wm import server
from recorder import noted, stand_in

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
        cases: tuple[tuple[Any, ...], ...] = (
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
        arranged: list[bool] = []

        async def arrange(kept: monitors.Monitors, _: object) -> None:
            kept.connected = seen[len(arranged)]
            arranged.append(True)

        patch_all(
            self,
            (
                (monitors.uevents, "Changes", lambda _: contextlib.nullcontext(mock.Mock(next=plugged.get))),
                (monitors, "DARK_AGAIN", 0.02),
                (monitors.Monitors, "arrange", arrange),
            ),
        )
        watching = asyncio.create_task(monitors.Monitors().watch(lambda: layers()))
        await asyncio.sleep(0.2)
        self.assertEqual(len(arranged), 3)  # lit: only an event brings it back
        plugged.put_nowait(None)
        await asyncio.sleep(0.05)
        self.assertEqual(len(arranged), 4)
        watching.cancel()


class Plugged(unittest.IsolatedAsyncioTestCase):
    async def test_a_monitor_plugged_in_is_known_and_the_socket_is_closed_at_the_end(self) -> None:
        plugged: asyncio.Queue[None] = asyncio.Queue()
        said, closed = [TWO.split("HDMI-1")[0]], []

        class Changes:
            def __init__(self, _: str) -> None:
                self.next = plugged.get

            def __enter__(self) -> Self:
                return self

            def __exit__(self, *_: object) -> None:
                closed.append(True)

        async def xrandr(*_: str) -> str:
            return said[-1]

        patch_all(
            self,
            (
                (monitors.uevents, "Changes", Changes),
                (monitors.shell, "answer", xrandr),
                (monitors, "stay_on", mock.AsyncMock()),
                (monitors.events, "event", lambda _: None),
            ),
        )
        kept = monitors.Monitors()
        watching = asyncio.create_task(kept.watch(lambda: layers()))
        await asyncio.sleep(0.05)
        self.assertEqual([m.name for m in kept.connected], ["DP-1"])
        said.append(TWO)
        plugged.put_nowait(None)
        await asyncio.sleep(0.05)
        self.assertEqual([m.name for m in kept.connected], ["DP-1", "HDMI-1"])
        watching.cancel()
        await asyncio.gather(watching, return_exceptions=True)
        self.assertEqual(closed, [True])


class Errors(unittest.TestCase):
    def test_the_errors_of_x_are_not_counted_up_for_ever(self) -> None:
        with mock.patch.object(server, "_ours", {5}), mock.patch.object(server, "_refused", type(server._refused)()):
            for _ in range(1000):
                server._error(5, 0)
            self.assertEqual(len(server._refused), 1)


class Network(unittest.TestCase):
    def test_bars(self) -> None:
        self.assertEqual([network.bars(dbm) for dbm in (-90, -75, -65, -55, -30)], [1, 2, 3, 4, 4])


class OneArrangeAtATime(unittest.IsolatedAsyncioTestCase):
    async def test_the_settings_asked_last_are_put_last(self) -> None:
        gate = asyncio.Event()
        put: list[object] = []
        looks = iter((gate.wait(), asyncio.sleep(0)))

        async def answer(*_: str) -> str:
            await next(looks)
            return TWO

        patch_all(
            self,
            ((monitors.shell, "answer", answer), (monitors, "wanted", lambda _, settings: noted(put, settings, []))),
        )
        kept = monitors.Monitors()
        first = asyncio.create_task(kept.arrange(stand_in("old")))
        second = asyncio.create_task(kept.arrange(stand_in("new")))
        for _ in range(5):
            await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(first, second)
        self.assertEqual(put, ["old", "new"])


if __name__ == "__main__":
    unittest.main()
