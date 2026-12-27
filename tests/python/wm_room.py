"""What the tests of test_wm*.py share."""

import json
import os
import select
import subprocess
import sys
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any, ClassVar

HERE = Path(__file__).parent


SCREEN = ":7"


class Lines:
    """The lines a program says, as they come."""

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        assert process.stdout and process.stdin
        self.process, self.rest = process, b""
        self.output, self.input = process.stdout, process.stdin
        self.said: list[str] = []

    def read(self, seconds: float) -> None:
        if select.select([self.output], [], [], seconds)[0]:
            got = os.read(self.output.fileno(), 65536)
            *lines, self.rest = (self.rest + got).split(b"\n")
            self.said += [line.decode() for line in lines]

    def wait(self, start: str, seconds: float = 10) -> str:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if found := next((line for line in self.said if line.startswith(start)), None):
                self.said.remove(found)
                return found
            self.read(0.05)
        raise AssertionError(f"never said: {start} (said: {self.said})")


def run(*command: str) -> str:
    return subprocess.run(
        command, capture_output=True, text=True, check=False, env={**os.environ, "DISPLAY": SCREEN}
    ).stdout


def program(*command: str, **options: Any) -> subprocess.Popen[bytes]:
    env = {**os.environ, "DISPLAY": SCREEN, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.Popen(command, env=env, **options)


def until(true: Callable[[], object], what: str, seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            raise AssertionError(what)
        time.sleep(0.05)


class WindowManagerRoom(unittest.TestCase):
    x: ClassVar[subprocess.Popen[bytes]]
    screen: ClassVar[subprocess.Popen[bytes]]
    to_screen: ClassVar[IO[bytes]]
    from_screen: ClassVar[IO[bytes]]
    wm: ClassVar[subprocess.Popen[bytes]]
    errors: ClassVar[Path]

    @classmethod
    def setUpClass(cls) -> None:
        cls.x = subprocess.Popen(
            ["Xvfb", SCREEN, "-screen", "0", "2560x800x24", "-nolisten", "tcp"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        until(lambda: Path("/tmp/.X11-unix/X7").exists(), "no X server")
        cls.screen = program(
            sys.executable, str(HERE / "wm_monitors.py"), stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        assert cls.screen.stdin and cls.screen.stdout
        cls.to_screen, cls.from_screen = cls.screen.stdin, cls.screen.stdout
        cls.monitors(1280, 1280)
        cls.errors = Path("/tmp/otr-test-wm.log")
        command = [sys.executable, str(HERE / "wm_host.py")]
        with cls.errors.open("w") as errors:
            cls.wm = program(*command, stdout=subprocess.PIPE, stderr=errors)
        until(lambda: "0x" in run("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"), cls.errors.read_text())

    @classmethod
    def monitors(cls, *widths: int) -> None:
        cls.to_screen.write((" ".join(map(str, widths)) + "\n").encode())
        cls.to_screen.flush()
        cls.from_screen.readline()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.wm.kill()
        cls.screen.kill()
        cls.x.kill()
        cls.screen.wait()
        cls.to_screen.close()
        cls.from_screen.close()
        cls.wm.wait()
        cls.x.wait()

    def setUp(self) -> None:
        self.client = program(sys.executable, str(HERE / "wm_client.py"), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.lines = Lines(self.client)
        self.ids: dict[str, int] = {}
        run("xdotool", "mousemove", "1270", "790")

    def tearDown(self) -> None:
        self.client.kill()
        self.client.wait()
        self.lines.input.close()
        self.lines.output.close()
        until(lambda: "0x" not in run("xprop", "-root", "_NET_CLIENT_LIST"), "windows left behind")
        self.assertIsNone(self.wm.poll(), self.errors.read_text())
        self.assertNotIn("Traceback", self.errors.read_text())

    def tell(self, *command: object) -> None:
        self.lines.input.write((json.dumps(command) + "\n").encode())
        self.lines.input.flush()

    def open(self, name: str, **options: object) -> int:
        self.tell("open", name, options)
        self.ids[name] = int(self.lines.wait(f"open {name} ").split()[2])
        if "parent" not in options and not options.get("below"):
            self.wait_keys(name)
        else:
            until(lambda: "IsViewable" in run("xwininfo", "-id", str(self.ids[name])), f"{name} not shown")
            self.done()
        return self.ids[name]

    def done(self) -> None:
        """What was asked before has been handled: a window of its own, opened after it, has come and gone."""
        self.tell("open", "marker", {"below": True, "at": [0, 0], "size": [10, 10]})
        number = int(self.lines.wait("open marker ").split()[2])
        listed: Callable[[], bool] = lambda: f"0x{number:x}" in run("xprop", "-root", "_NET_CLIENT_LIST")
        until(listed, "the marker is not in the list")
        self.tell("destroy", "marker")
        until(lambda: not listed(), "the marker is still there")

    def typed_into(self) -> str:
        """The window a real key press reaches."""
        self.lines.read(0.1)
        self.lines.said = [line for line in self.lines.said if not line.startswith("key ")]
        run("xdotool", "key", "a")
        try:
            return self.lines.wait("key ", 0.5).split()[1]
        except AssertionError:
            return ""

    def wait_keys(self, name: str) -> None:
        until(lambda: self.typed_into() == name, f"the keys do not go to {name}")

    def geometry(self, name: str) -> tuple[int, int, int, int]:
        said = run("xwininfo", "-id", str(self.ids[name]))
        value: Callable[[str], int] = lambda key: int(said.split(f"{key}:")[1].split()[0])
        x, y, width, height = map(value, ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"))
        return x, y, width, height

    def wait_geometry(self, name: str, *wanted: int) -> None:
        until(lambda: self.geometry(name) == wanted, f"{name} at {self.geometry(name)}, not {wanted}")

    def extents(self, name: str) -> list[str]:
        said = run("xprop", "-id", str(self.ids[name]), "_NET_FRAME_EXTENTS")
        return said.split("=")[-1].strip().split(", ")

    def bar(self, name: str) -> tuple[int, int, int]:
        """The middle of its title bar, the middle of the close button there, the left edge of the window."""
        x, y, width, _ = self.geometry(name)
        return y - int(self.extents(name)[2]) // 2, x + width - 10, x

    def click(self, x: int, y: int, button: int = 1) -> None:
        run("xdotool", "mousemove", str(x), str(y), "click", str(button))

    def side_by_side(self, left: str, right: str) -> None:
        self.open(left, at=[50, 100], size=[300, 200])
        self.open(right, at=[600, 100], size=[300, 200])
