"""run remote_screen start | stop | status, as root over SSH (the manager; remote-screen.sh).

start prints PORT=, PASSWORD= and TOKEN= (the WebSocket needs ?token=), or ERROR= and why, with a code of its own.
REMOTE_CONSENT=ask: a question on the screen first, a minute to say yes."""

import re
import secrets
import shutil
import sys
import time
from pathlib import Path

from .. import asking, conf, events, files, paths, shell, texts
from ..refused import Refused
from . import FOLDER, LONGEST, PASSWORD, TOKEN, UNIT, VIEWER, VNC

PROCESSES = Path("/proc")
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"  # none that looks like another
YES, NO = 0, 11


def check(settings: conf.Layers) -> None:
    if settings.get("REMOTE_SCREEN") == "off":
        raise Refused(3, "the remote screen is off on this device (REMOTE_SCREEN=off)")
    if not shutil.which("x11vnc"):
        raise Refused(4, "x11vnc is not installed (the next update installs it)")
    if not asking.screen_on():
        raise Refused(5, "no screen running")


def consent(settings: conf.Layers) -> None:
    """No answer, or a question that could not be shown, is a no."""
    if settings.get("REMOTE_CONSENT") != "ask":
        return
    say = texts.Texts(settings.get("LANGUAGE"))
    buttons = (f"--button={say.show('REMOTE_ASK_NO')}:{NO}", f"--button={say.show('REMOTE_ASK_YES')}:{YES}")
    question = (f"--heading={say.show('REMOTE_ASK_T')}", f"--text={say.show('REMOTE_ASK')}")
    shown = asking.screen("ask", *question, *buttons, f"--primary={YES}", "--timeout=60")
    answer = shell.code(*shown, quiet=True)
    if answer != YES:
        why = "no answer" if answer == asking.NO_ANSWER else "refused"
        events.event(f"remote screen: not allowed by the user of the device ({why})")
        raise Refused(8, "REFUSED")
    events.event("remote screen: allowed by the user of the device")


def credentials() -> tuple[str, str]:
    """A new password and token, never on a command line, where "ps" shows them."""
    password = "".join(secrets.choice(LETTERS) for _ in range(8))  # VNC uses no more
    token = secrets.token_urlsafe(18)
    shutil.rmtree(FOLDER, ignore_errors=True)
    try:
        FOLDER.mkdir()
        FOLDER.chmod(0o755)  # whatever the umask of root: the kiosk account reads its files
        for file, secret in ((PASSWORD, password), (TOKEN, token)):
            files.write(file, f"{secret}\n", 0o600)
            shutil.chown(file, paths.KIOSK_USER)
    except OSError as e:
        raise Refused(6, "password") from e
    return password, token


def own(port: int) -> bool:
    """Something listens there, and nothing that is not of the unit: the tunnel, the password and the token must not
    reach the program of somebody else."""
    lines = [line for line in files.lines(shell.output("ss", "-ltnpH")) if line.split()[3:4] == [f"127.0.0.1:{port}"]]
    holders = re.findall(r"pid=(\d+)", " ".join(lines))
    return bool(holders) and all(
        f"/{UNIT}.service" in (files.read(PROCESSES / holder / "cgroup") or "") for holder in holders
    )


def launch() -> None:
    """In a unit, whose end systemd cleans up after, however it comes."""
    serve = f"{paths.HOME / 'run'} remote_screen.serve"
    options = (f"--property=RuntimeMaxSec={LONGEST}", f"--property=ExecStopPost={serve} over")
    shell.apart(UNIT, *serve.split(), options=options)
    for _ in range(40):
        if own(VIEWER) and own(VNC):
            break
        time.sleep(0.25)
    if not (shell.active(UNIT) and own(VIEWER) and own(VNC)):
        events.event("remote screen: did not start, or its ports are held by another program")
        stop()
        raise Refused(7, f"did not start (journalctl -u {UNIT})")


def start() -> None:
    try:
        settings = conf.Layers()
    except OSError as e:
        raise Refused(7, f"the settings of this device cannot be read ({e.strerror})") from e
    check(settings)
    consent(settings)
    if not stop():  # its ports would answer for the new one, with its old password
        raise Refused(7, "the one before could not be stopped")
    password, token = credentials()
    launch()
    print(f"PORT={VIEWER}\nPASSWORD={password}\nTOKEN={token}")


def stop() -> bool:
    """False: it still runs."""
    # 3, 4: not running, no such unit. Any other: systemd did not say, and "stopped" is not said for it
    if shell.succeeds("systemctl", "stop", UNIT) or shell.code("systemctl", "is-active", "-q", UNIT) in (3, 4):
        return True
    events.event("remote screen: could not be stopped")
    return False


def main(arguments: list[str]) -> int:
    match arguments:
        case ["start"]:
            try:
                start()
            except Refused as why:
                print(f"ERROR={why}")
                return why.code
        case ["stop"]:
            if not stop():
                print("ERROR=could not be stopped")
                return 9
            print("STOPPED")
        case ["status"]:
            # "off" only when systemd says so: somebody may be watching
            print("off" if shell.code("systemctl", "is-active", "-q", UNIT) in (3, 4) else "on")
        case _:
            print("usage: remote-screen.sh start | stop | status")
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
