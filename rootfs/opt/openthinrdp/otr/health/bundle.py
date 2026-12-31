"""run health.bundle REASON: the diagnostics of this device in one file, for the administrator (and, if they choose, the
project).

    REASON: requested   from the manager
            device      the button of the diagnostics screen
            watchdog    a frozen session ended by the kiosk
            power-off   switched off in a session

Writes diag/<hostname>-<date>-<reason>.tar.gz in the state folder (the 3 newest are kept) and prints its path; the
report copies it to diag\\ of the management folder. Nothing leaves the device by itself otherwise.
Inside: the events, the log of the last session and of the frozen ones, the status, the journal of this start and of the
one before, the update logs, the network, the hardware, and the settings WITHOUT their secrets (passwords, keys, PIN
removed; the files of the secrets are never taken). User and server names stay: the administrator sees the file before
sending it anywhere.
"""

import gzip
import io
import os
import re
import socket
import sys
import tarfile
import time
import zlib
from pathlib import Path

from .. import device, events, files, hardware, net, paths, shell
from ..settings.device import started_by_kiosk

# the value of an option: in quotes (spaces too, up to the end of the line without the second one), or one word
VALUE = r"""(?:"[^"\n]*"?|'[^'\n]*'?|[^\s"']*)"""
# a setting with a secret in its name loses its value; so do the secret values of a web address (?token=, &key=, ...)
# The kiosk writes some of these logs: a pattern must not start again at every letter of a long line, that takes hours.
REDACTED = (
    (
        r"(?m)^([ \t]*(?:export[ \t]+)?(?=[A-Z0-9_]*(?:PASSWORD|PSK|PIN|SECRET|PRIVATE|TOKEN))[A-Z0-9_]+)=.*",
        r"\1=(removed)",
    ),
    (
        r"(?i)([?&;](?:token|access_token|key|apikey|sig|signature|password|passwd|pwd|pass|secret|auth)=)[^&;\"'\s]*",
        r"\1(removed)",
    ),
    # a password in the options of FreeRDP (RDP_EXTRA, a command line), or before the @ of an address
    (r"(?<![\w/:.-])(/(?:p|gp|pth|password|pin):)" + VALUE, r"\1(removed)"),
    (r"(/gateway:(?:(?!/gateway:)[^\s\"'])*?\bp:)[^,\s\"']*", r"\1(removed)"),
    (r"(://[^/\s:@\"']*:)[^/\s\"']+@", r"\1(removed)@"),
    # PROXY written without "http://"
    (r"(?m)^([ \t]*PROXY=(?:http://)?[^:/@\n]*:)[^/\n]*@", r"\1(removed)@"),
)
# an automatic one, or the button of the kiosk, not again within these minutes
AGAIN_AFTER = {"watchdog": 60, "power-off": 60}
LARGEST = 3_000_000
KEPT_MOST = 10_000_000  # bytes of one log kept, unpacked


def redact(text: str) -> str:
    for pattern, instead in REDACTED:
        text = re.sub(pattern, instead, text)
    return text


def keep_newest(folder: Path, kept: int = 3) -> None:
    for old in sorted(folder.glob("*.tar.gz"), key=lambda f: f.stat().st_mtime, reverse=True)[kept:]:
        old.unlink()


def tail(path: Path, size: int = LARGEST) -> str:
    try:
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - size))
            return f.read().decode(files.ENCODING, files.ERRORS)
    except FileNotFoundError:
        return ""
    except OSError as why:
        return f"(not read: {why.strerror})\n"


def sections(*parts: tuple[str, str]) -> str:
    return "".join(f"== {title}\n{text}" for title, text in parts)


def summary(name: str, reason: str) -> str:
    model = hardware.model()
    version = device.version()
    update = files.value(paths.STATE / "update-version") or "none"
    return "".join(
        f"{line}\n"
        for line in (
            f"OpenThinRDP diagnostics: {name}, {time.strftime(events.TIME + ' %Z')}, reason: {reason}",
            f"OpenThinRDP {version}, update installed: {update}",
            f"FreeRDP {device.freerdp()}",
            f"Computer {model.vendor} {model.product}",
            f"Kernel {os.uname().release}, {shell.output('uptime', '-p').strip()}",
            "Live system" if hardware.live() else "Installed",
        )
    )


def journal(*options: str) -> str:
    return shell.output("journalctl", "-q", "--no-pager", "-o", "short-iso", *options)


def kept_logs() -> dict[str, str]:
    """The newest logs of FreeRDP kept (RDP_LOG_ARCHIVE), unpacked, LARGEST bytes in all. Never through a link: their
    folder is the kiosk's."""
    found: dict[str, str] = {}
    left = LARGEST
    for file in sorted((paths.LOG / paths.FREERDP_LOGS).glob("*.log.gz"), reverse=True)[:20]:
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(device.kiosk_bytes(file, KEPT_MOST))) as packed:
                data = packed.read(KEPT_MOST)[-left:]
        except (OSError, EOFError, zlib.error):
            continue
        if data:
            found[f"freerdp-{file.name.removesuffix('.gz')}"] = data.decode(files.ENCODING, files.ERRORS)
        left -= len(data)
        if left <= 0:
            break
    return found


def contents(name: str, reason: str) -> dict[str, str]:
    """The files of the bundle."""
    found = {"summary.txt": summary(name, reason)}
    for source in (
        paths.EVENTS,
        paths.LOG / "session-hang.log",
        paths.LOG / "last-session.log",
        paths.STATE / "update/status",
        paths.STATUS,
    ):
        if text := tail(source):
            found[source.name] = text
    if text := device.kiosk_file(paths.SESSION_LOG, LARGEST):
        found["kiosk-session-now.log"] = text
    found |= kept_logs()
    for log in sorted(paths.LOG.glob("update-*.log"), key=lambda f: f.stat().st_mtime, reverse=True)[:2]:
        found[log.name] = tail(log, 500_000)
    found["journal-this-start.txt"] = journal("-b", "0", "-n", "5000")
    found["journal-previous-start.txt"] = journal("-b", "-1", "-n", "5000")
    found["kernel.txt"] = journal("-k", "-b", "0", "-n", "2000")
    sockets = "".join(f"{line}\n" for line in files.lines(shell.output("ss", "-tunpH"))[:50])
    found["network.txt"] = sections(
        ("addresses", shell.output("ip", "-br", "addr")),
        ("routes", shell.output("ip", "route")),
        ("DNS", f"{' '.join(net.nameservers())}\n"),
        ("networkd", files.read(net.RECORD) or "not switched\n"),
        ("sockets", sockets),
    )
    found["system.txt"] = sections(
        ("failed units", shell.output("systemctl", "--failed", "--no-legend")),
        ("memory", shell.output("free", "-m")),
        ("disks", shell.output("df", "-h")),
        ("USB", shell.output("lsusb")),
        ("PCI", shell.output("lspci", "-nn")),
    )
    settings = (paths.CONF, paths.SITE, *sorted(paths.STATE.glob("central-*.conf")))
    found["settings.txt"] = sections(*((str(f), tail(f)) for f in settings if f.exists()))
    return {file: redact(text) for file, text in found.items()}


def _just_made(folder: Path, reason: str) -> bool:
    """One of its kind made a short while ago."""
    minutes = 1 if reason == "device" and started_by_kiosk() else AGAIN_AFTER.get(reason)
    if not minutes:
        return False
    return any(files.younger(f, minutes * 60) for f in folder.glob(f"*-{reason}.tar.gz"))


def _pack(bundle: Path, texts: dict[str, str]) -> None:
    """Written whole or not at all, for root only."""
    part = Path(f"{bundle}.part")
    try:
        with tarfile.open(part, "w:gz") as tar:
            for file, text in texts.items():
                data = files.to_bytes(text)
                info = tarfile.TarInfo(file)
                info.size, info.mtime = len(data), int(time.time())
                tar.addfile(info, io.BytesIO(data))
        part.chmod(0o600)
        part.replace(bundle)
    except OSError:
        part.unlink(missing_ok=True)
        raise


def collect(reason: str) -> Path | None:
    """The bundle made; None when one of its kind was just made. OSError: it could not be written."""
    folder = paths.STATE / "diag"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    for left in folder.glob("*.part"):  # of one that a power cut ended
        if not files.younger(left, 3600):  # a younger one may be in the making
            left.unlink(missing_ok=True)
    if _just_made(folder, reason):
        return None
    name = socket.gethostname()
    bundle = folder / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}-{reason}.tar.gz"
    _pack(bundle, contents(name, reason))
    keep_newest(folder)
    events.event(f"diagnostics collected ({reason}): {bundle.name}")
    return bundle


def main(arguments: list[str]) -> int:
    reason = arguments[0] if arguments and re.fullmatch(r"[a-z-]{1,20}", arguments[0]) else "requested"
    # the kiosk account only for its two reasons
    if started_by_kiosk() and reason not in ("device", "watchdog"):
        reason = "device"
    try:
        made = collect(reason)
    except OSError:
        return 1
    if made:
        print(made)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
