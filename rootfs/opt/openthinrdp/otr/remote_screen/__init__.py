"""The screen of the device in the browser of an administrator, through the SSH tunnel of the manager: nothing listens
on the network. x11vnc shows the X display, the bridge serves the viewer (noVNC) and carries its WebSocket to x11vnc,
both on 127.0.0.1 and as the kiosk account."""

from .. import paths

UNIT = "otr-remote-screen"
LONGEST = 2 * 3600  # seconds, then it stops by itself
VIEWER, VNC = 6080, 5900  # ports
ON = paths.RUN / "openthinrdp-remote-screen"  # there while it is on, and so the notice on the screen
# The folder is of root, so that the kiosk account plants no link in it; the two files are of that account
FOLDER = paths.RUN / "openthinrdp-rs"
PASSWORD, TOKEN = FOLDER / "vnc.pass", FOLDER / "token"
