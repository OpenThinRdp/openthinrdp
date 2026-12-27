"""run bluetooth scan | pair MAC | remove MAC: headsets, keyboards, mice, as root, for the settings screen.

scan prints what is around after 8 s, one a line: MAC, name, 1 when paired. pair: paired, trusted (it comes back by
itself at every start) and connected. A device that wants a code typed on it cannot be paired from here: no agent shows
it. Pairing is "just works", nothing shown on either side, so the page says it is not verified. A failure prints one
line in the language of the device. Exit: 0 done, 1 failed, 2 bad use or address, 3 no adapter, 4 not installed, 5 wrong
PIN, 6 busy, 7 service not started."""

import pwd
import re
import shutil
import sys
import time
from pathlib import Path

from . import conf, events, files, need, paths, shell, texts
from .settings import pin, values
from .settings.device import started_by_kiosk

ADAPTERS = Path("/sys/class/bluetooth")
LOCK = paths.RUN / "openthinrdp-bt.lock"  # one run at a time: two bluetoothctl sessions collide
LOCK_WAIT = 60
CTL_MOST = 40  # seconds for one bluetoothctl: with a mute bluetoothd it never ends; its own --timeout is shorter
MAC = re.compile(values.MAC)


class Ends(Exception):
    """The run stops with this exit code, and this text on the screen."""

    def __init__(self, code: int, text: str = "") -> None:
        super().__init__(code, text)
        self.code, self.text = code, text


def bluetoothctl(*arguments: str) -> tuple[int, str]:
    """Its exit code and all it says."""
    done = shell.run("bluetoothctl", *arguments, timeout=CTL_MOST, merged=True)
    if done.returncode == shell.TOO_LONG:
        events.event(f"Bluetooth: bluetoothctl {' '.join(arguments)} did not answer")
        raise Ends(1)
    return done.returncode, done.stdout


def printable(text: str) -> str:
    """A name from the air, 60 characters at most: it cannot add a column, fake the paired flag or turn a line round."""
    return files.printable(text)[:60]


def devices(*which: str) -> list[tuple[str, str]] | None:
    """(address, name) of each; None: bluetoothctl did not say, which is not "none"."""
    code, said = bluetoothctl("devices", *which)
    if code:
        events.event(f"Bluetooth: the devices could not be listed (bluetoothctl {code})")
        return None
    found = (line.split(maxsplit=2) for line in files.lines(said))
    return [(words[1], words[2]) for words in found if len(words) == 3 and words[0] == "Device"]


def install() -> None:
    """Not in the image; the audio of the session is started again, so that it sees the Bluetooth part of PipeWire."""
    if not need.install("bluetooth"):
        events.event("Bluetooth: the package could not be installed")
        raise Ends(4, "BT_NOINSTALL")
    user = pwd.getpwnam(paths.KIOSK_USER).pw_uid
    shell.done(
        "runuser",
        "-u",
        paths.KIOSK_USER,
        "--",
        "env",
        f"XDG_RUNTIME_DIR=/run/user/{user}",
        "systemctl",
        "--user",
        "restart",
        "wireplumber",
    )


def start_service() -> None:
    """The image keeps it off: started when the page is used, enabled once a device is paired."""
    if shell.active("bluetooth"):
        return
    shell.succeeds("systemctl", "start", "bluetooth")
    time.sleep(1)
    if not shell.active("bluetooth"):
        events.event("Bluetooth: the service did not start")
        raise Ends(7, "BT_NOSTART")


def pin_gate() -> None:
    """Pairing and removing are behind the PIN of the settings: the kiosk account types it, on standard input."""
    if not started_by_kiosk():
        return
    if why := pin.check(pin.from_input(), "bt.sh").value:
        raise Ends(5, why)


def address(given: str) -> str:
    mac = given.upper()
    if not MAC.fullmatch(mac):
        raise Ends(2)
    return mac


def scan() -> None:
    shell.succeeds("rfkill", "unblock", "bluetooth")
    if bluetoothctl("power", "on")[0]:
        events.event("Bluetooth: the adapter could not be switched on")
        raise Ends(1)
    bluetoothctl("--timeout", "8", "scan", "on")
    paired, found = devices("Paired"), devices()
    if paired is None or found is None:
        raise Ends(1)
    for mac, name in found:
        # a device without a name shows its address with dashes: nothing anybody recognises
        if MAC.fullmatch(mac) and name != mac.replace(":", "-") and printable(name).strip():
            print(mac, printable(name), int(mac in dict(paired)), sep="\t")


def pair(mac: str) -> None:
    named = re.search(r"^\s*Name: (.*)$", bluetoothctl("info", mac)[1], re.MULTILINE)
    name = printable(named[1]) if named else ""
    said = bluetoothctl("--agent", "NoInputNoOutput", "--timeout", "25", "pair", mac)[1]
    if not re.search("Pairing successful|AlreadyExists", said, re.IGNORECASE):
        events.event(f"Bluetooth: pairing {name} ({mac}) failed")
        raise Ends(1)
    # paired all the same: what did not follow is said, the device may not come back by itself
    for step in (("trust", mac), ("--timeout", "10", "connect", mac)):
        if bluetoothctl(*step)[0]:
            events.event(f"Bluetooth: {name} ({mac}): {step[-2]} failed")
    shell.done("systemctl", "enable", "bluetooth")
    events.event(f"Bluetooth: {name} ({mac}) paired")


def remove(mac: str) -> None:
    code, said = bluetoothctl("remove", mac)
    # an older bluetoothctl exits 0 even when the device was not removed: its words count too
    if code or re.search("fail|not available", said, re.IGNORECASE):
        last = printable((files.lines(said) or [""])[-1])
        events.event(f"Bluetooth: removing {mac} failed: {last}")
        raise Ends(1, "BT_REMOVE_FAIL")
    events.event(f"Bluetooth: {mac} removed")
    if devices("Paired") == []:  # the last one gone: the service off again at the next starts
        shell.done("systemctl", "disable", "bluetooth")


def run(arguments: list[str]) -> None:
    if shutil.which("bluetoothctl") is None:
        install()
    start_service()
    match arguments:
        case ["scan"]:
            scan()
        case ["pair", given]:
            pin_gate()
            pair(address(given))
        case ["remove", given]:
            pin_gate()
            remove(address(given))
        case _:
            print("usage: bt.sh scan | pair MAC | remove MAC", file=sys.stderr)
            raise Ends(2)


def main(arguments: list[str]) -> int:
    try:
        if not any(ADAPTERS.glob("hci*")):
            raise Ends(3, "BT_NOADAPTER")
        with files.locked(LOCK, LOCK_WAIT) as mine:
            if not mine:
                raise Ends(6, "BT_BUSY")
            run(arguments)
    except Ends as end:
        if end.text:
            print(texts.Texts(conf.for_words().get("LANGUAGE")).say(end.text))
        return end.code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
