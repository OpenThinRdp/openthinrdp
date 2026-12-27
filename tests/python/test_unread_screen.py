"""A file or a program that did not answer is not "empty" nor "all right": nothing is written over, deleted or said
done."""

import asyncio
import unittest
from unittest import mock

import fakes
from otr.kiosk import monitors
from otr.remote_screen import __main__ as remote


class Screen(unittest.TestCase):
    def test_x_not_answering_keeps_the_monitors(self) -> None:
        async def silent(*_: object) -> str:
            return ""

        fakes.patch_all(self, [(monitors.shell, "answer", silent)])
        kept = monitors.Monitors()
        kept.connected = [monitors.Monitor("A")]
        asyncio.run(kept.arrange(fakes.layers()))
        self.assertEqual([m.name for m in kept.connected], ["A"])

    def test_systemd_not_answering_is_not_stopped(self) -> None:
        fakes.patch_all(self, [(remote.shell, "succeeds", lambda *_, **__: False)])
        fakes.patch_all(
            self, [(remote.shell, "code", mock.Mock(return_value=1)), (remote.shell, "active", lambda _: False)]
        )
        fakes.patch_all(self, [(remote.events, "event", lambda _: None)])
        self.assertFalse(remote.stop())


if __name__ == "__main__":
    unittest.main()
