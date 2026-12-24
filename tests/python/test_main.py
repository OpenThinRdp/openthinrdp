"""The whole kiosk as systemd starts it (no DISPLAY: X is its own work), on an X server without a card: up to the
sign-in screen, and replaced after an update."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from otr import paths

XORG = Path("/usr/lib/xorg/Xorg")
# Xvfb in the place of Xorg: the same descriptor says when it is ready
STAND_IN = """#!/bin/bash
while [ $# -gt 0 ]; do [ "$1" != -displayfd ] || ready=$2; [ "$1" != -auth ] || auth=$2; shift; done
exec Xvfb -screen 0 1280x800x24 -nolisten tcp -auth "$auth" -displayfd "$ready"
"""
# the title of the window the keys go to, or of the nearest one above it that has one (GTK takes them in a child)
FOCUSED = """
import ctypes as c
x = c.CDLL("libX11.so.6"); x.XOpenDisplay.restype = c.c_void_p
d = c.c_void_p(x.XOpenDisplay(None))
w, up, root = c.c_ulong(), c.c_ulong(), c.c_ulong()
back, name = c.c_int(), c.c_char_p()
x.XGetInputFocus(d, c.byref(w), c.byref(back))
while w.value > 1 and not (x.XFetchName(d, w, c.byref(name)) and name.value == b"OpenThinRDP"):
    x.XQueryTree(d, w, c.byref(root), c.byref(up), c.byref(c.c_void_p()), c.byref(c.c_uint()))
    w.value = up.value if up.value != root.value else 0
print(name.value.decode() if w.value > 1 else "")
"""


class Whole(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        was = XORG.read_bytes() if XORG.exists() else None
        XORG.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: XORG.write_bytes(was) if was else XORG.unlink())
        XORG.unlink(missing_ok=True)
        XORG.write_text(STAND_IN)
        XORG.chmod(0o755)
        paths.KIOSK_RUN.mkdir(parents=True, exist_ok=True)
        for folder in (self.home, paths.KIOSK_RUN):
            shutil.chown(folder, paths.KIOSK_USER)
        for file in (paths.NEW_KIOSK, paths.KIOSK_RUN / "kiosk.bootready"):
            file.unlink(missing_ok=True)
        paths.CONF.parent.mkdir(parents=True, exist_ok=True)
        self.settings = paths.CONF.read_bytes() if paths.CONF.exists() else b""
        self.addCleanup(lambda: paths.CONF.write_bytes(self.settings))
        paths.CONF.write_text("SETUP=domain\nBROKER=rds.example.test\nLANGUAGE=en\n")

    def said(self, text: str, seconds: float = 40) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if text in paths.EVENTS.read_text()[self.start :]:
                return True
            time.sleep(0.2)
        return False

    def test_from_x_to_the_sign_in_screen_and_replaced_after_an_update(self) -> None:
        paths.EVENTS.touch()
        shutil.chown(paths.EVENTS, paths.KIOSK_USER)
        self.start = len(paths.EVENTS.read_text())
        with (self.home / "said").open("wb") as out:
            kiosk = subprocess.Popen(
                [str(paths.HOME / "run"), "kiosk.main"],
                stdout=out,
                stderr=out,
                start_new_session=True,
                user=paths.KIOSK_USER,
                env={"PATH": os.environ["PATH"], "HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.home)},
            )
        self.addCleanup(lambda: subprocess.run(["pkill", "-s", str(kiosk.pid)], check=False))

        def wrong() -> str:
            return (self.home / "said").read_text() + paths.EVENTS.read_text()[self.start :]

        self.assertTrue(self.said("kiosk started"), wrong())
        end = time.monotonic() + 40
        while not (paths.KIOSK_RUN / "kiosk.bootready").exists() and time.monotonic() < end:
            time.sleep(0.2)
        self.assertTrue((paths.KIOSK_RUN / "kiosk.bootready").exists(), wrong())
        # the keys go to the form, although Openbox came after its window
        x = {**os.environ, "DISPLAY": ":0", "XAUTHORITY": str(self.home / "Xauthority")}

        def focused() -> str:
            return subprocess.run(["python3", "-c", FOCUSED], env=x, capture_output=True, text=True).stdout.strip()

        end = time.monotonic() + 20
        while focused() != "OpenThinRDP" and time.monotonic() < end:
            time.sleep(0.2)
        self.assertEqual(focused(), "OpenThinRDP", wrong())
        time.sleep(1)
        self.assertIsNone(kiosk.poll(), wrong())
        # no accessibility bus for anything the kiosk starts once its screens are up (Openbox here; X came before)
        started = subprocess.run(["pgrep", "-s", str(kiosk.pid)], capture_output=True, text=True).stdout.split()

        def of(pid: str, file: str) -> bytes:  # read as its account: root here may not read another's
            asked = ["cat", f"/proc/{pid}/{file}"]
            return subprocess.run(asked, user=paths.KIOSK_USER, capture_output=True, check=True).stdout

        children = (pid for pid in started if int(pid) != kiosk.pid)
        environments = {of(pid, "comm").strip(): of(pid, "environ").split(b"\0") for pid in children}
        environments.pop(b"Xvfb")
        self.assertTrue(environments, wrong())
        for name, environment in environments.items():
            self.assertIn(b"NO_AT_BRIDGE=1", environment, name)
        paths.NEW_KIOSK.touch()  # as install.sh does; nobody has typed for 10 s: it ends by itself
        self.assertEqual(kiosk.wait(40), 0, wrong())
        self.assertTrue(self.said("new kiosk loaded", 1), wrong())
        self.assertNotIn("Traceback", wrong())


if __name__ == "__main__":
    unittest.main()
