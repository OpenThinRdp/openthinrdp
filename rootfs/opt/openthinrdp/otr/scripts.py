"""The scripts of the site: the copies the report took from config\\scripts of the management folder, else root's own in
/etc/openthinrdp/scripts. Each runs in a unit of its own, as the kiosk account unless its head asks for root.

run scripts session USER COMPUTER | end CODE     otrd: the kiosk says the event, the name is read here, from the
                                                 settings
run scripts run EVENT NAME USER COMPUTER CODE    the unit of one script"""

import os
import pwd
import re
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from . import conf, events, files, paths, shell
from .daemon import script
from .settings import central

NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")
LARGEST = 64 * 1024
USUAL, LONGEST = 60, 900  # seconds a script may run
LOCK_WAIT = 30  # seconds for the result of another script
MARGIN = 30  # seconds beyond its time before systemd ends the unit: the script is stopped from inside first
LIMITS = ("MemoryMax=256M", "TasksMax=64", "OOMPolicy=continue")
LINES, OUTPUT = 20, 2048  # the end of what a script writes that goes to the events, in lines and bytes
STARTED = "openthinrdp-script-start"  # in /run: the script of the start has had its turn
# what the kiosk says of a session, in these forms alone: no word starts with "-" or means something to a shell
USER = re.compile(r"(?!-)[\w .@\\'-]{1,104}")
COMPUTER = re.compile(r"(?!-)[A-Za-z0-9.:\[\]_-]{1,253}")
CODE = re.compile(r"[0-9]{1,3}")


class Refused(Exception):
    """Why a script is not run."""


@dataclass(frozen=True)
class Asked:
    """One run of a script: at which event, which one, and what is known of the session."""

    event: str
    name: str
    user: str
    computer: str
    code: str

    @property
    def said(self) -> str:
        return f"script {self.name} ({self.event})"


def kept() -> Path:
    """The copies of the scripts of the management folder."""
    return paths.STATE / "scripts"


def _unfit(path: Path) -> str:
    """Why a file of the device is not run: only what root alone can change."""
    for what in (path.parent, path):
        facts = what.lstat()
        if stat.S_ISLNK(facts.st_mode):
            return f"{what} is a symbolic link"
        if facts.st_uid:
            return f"{what} is not of root"
        if facts.st_mode & 0o022:
            return f"others can write {what}"
    if not stat.S_ISREG(facts.st_mode):
        return f"{path} is not a file"
    return "it is larger than 64 KB" if facts.st_size > LARGEST else ""


def find(name: str) -> Path:
    if not NAME.fullmatch(name):
        raise Refused("its name is not 1 to 40 letters, digits, - or _")
    for folder in (kept(), paths.ETC / "scripts"):
        path = folder / f"{name}.sh"
        if os.path.lexists(path):
            if why := _unfit(path):
                raise Refused(why)
            return path
    raise Refused("it is not on this device")


def head(text: str) -> tuple[bool, int]:
    """What the head of a script asks: (to run as root, the seconds it may take). The head is the lines at the start
    that have "#" in their first column; the first without, an empty one too, ends it. The manager reads it by the same
    rule (tests/fixtures/script-heads.json)."""
    as_root, seconds = False, USUAL
    for line in (line.removesuffix("\r") for line in text.split("\n")):
        if not line.startswith("#"):
            break
        if re.fullmatch(r"#[ \t]*run-as:[ \t]*root[ \t]*", line):
            as_root = True
        elif asked := re.fullmatch(r"#[ \t]*timeout:[ \t]*([0-9]{1,9})[ \t]*", line):
            seconds = min(max(int(asked[1]), 1), LONGEST)
    return as_root, seconds


def _located(event: str, name: str) -> Path | None:
    """find(), a refusal said once until something else happens at this event."""
    mark = paths.STATE / f"script-refused-{event}"
    try:
        path = find(name)
    except (Refused, OSError) as why:
        events.once(mark, f"script {name} ({event}): REFUSED, {why}")
        return None
    events.once(mark, "")
    return path


def launch(event: str, name: str, user: str = "", computer: str = "", code: str = "") -> bool:
    """The script started in a unit of its own, not waited for. One at a time for an event; a job, for its script."""
    if (path := _located(event, name)) is None:
        return False
    _, seconds = head(files.read(path) or "")
    unit = f"openthinrdp-script-{event}" + (f"-{name}" if event == "job" else "")
    limits = (f"RuntimeMaxSec={seconds + MARGIN}", *LIMITS)
    options = ["--expand-environment=no", *(f"--property={limit}" for limit in limits)]
    command = (paths.HOME / "run", "scripts", "run", event, name, user, computer, code)
    if shell.apart(unit, *command, options=options):
        return True
    events.event(f"script {name} ({event}): not started, the one before is still running or systemd refused it")
    return False


def _said(pattern: re.Pattern[str], value: str) -> str:
    return value if pattern.fullmatch(value) else ""


def session_opened(user: str, computer: str) -> None:
    """Once for a session: while its mark is there, a reconnection says nothing new."""
    if paths.SCRIPT_SESSION_MARK.exists():
        return
    name = conf.Layers().get("SCRIPT_SESSION")  # before the mark: not read, the next connection asks again
    user, computer = _said(USER, user), _said(COMPUTER, computer)
    files.write(paths.SCRIPT_SESSION_MARK, f"{user}\n{computer}\n", 0o600)
    if name:
        launch("session", name, user, computer)


def session_ended(code: str) -> None:
    if (held := files.read(paths.SCRIPT_SESSION_MARK)) is None:
        return
    paths.SCRIPT_SESSION_MARK.unlink(missing_ok=True)
    user, computer = held.split("\n")[:2]
    if name := conf.Layers().get("SCRIPT_END"):
        launch("end", name, user, computer, _said(CODE, code))


def start() -> None:
    """The script of a device that is ready, once a start: asked at each report until it could be given."""
    mark = paths.RUN / STARTED
    if mark.exists():
        return
    settings = conf.Layers()
    if name := settings.get("SCRIPT_START"):
        if not launch("start", name):
            return
    elif settings.get("MGMT_SHARE") and not central.managed():
        return  # a new device: the settings of the folder are still to come
    mark.touch()


def _environment(account: pwd.struct_passwd, asked: Asked) -> dict[str, str]:
    """All that a script is given: nothing of what our own program has."""
    given = {
        "PATH": os.environ.get("PATH", os.defpath),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "HOME": account.pw_dir,
        "USER": account.pw_name,
        "LOGNAME": account.pw_name,
        "OTR_EVENT": asked.event,
        "OTR_USER": asked.user,
        "OTR_COMPUTER": asked.computer,
    }
    if account.pw_uid:  # the sound and the session bus of the kiosk
        given["XDG_RUNTIME_DIR"] = f"/run/user/{account.pw_uid}"
    if asked.event == "end":
        given["OTR_CODE"] = asked.code
    return given


def _shell(source: IO[bytes], account: pwd.struct_passwd, environment: dict[str, str]) -> subprocess.Popen[bytes]:
    """/bin/sh on the file as it was checked and read: a new copy takes its name, not its content."""
    return subprocess.Popen(
        ["/bin/sh", f"/proc/self/fd/{source.fileno()}"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=environment,
        cwd="/",
        start_new_session=True,
        pass_fds=(source.fileno(),),
        user=account.pw_uid,
        group=account.pw_gid,
        extra_groups=os.getgrouplist(account.pw_name, account.pw_gid),
    )


def _wait(process: subprocess.Popen[bytes], seconds: int) -> tuple[int, bool, bytes]:
    """(its code, stopped at its time, the end of what it wrote)."""
    tail, late = b"", False
    with process:
        try:
            for chunk in script.chunks(process, seconds):
                tail = (tail + chunk)[-4 * OUTPUT :]
        except subprocess.TimeoutExpired:
            late = True
        finally:
            script.stop(process)
    code = script.TOO_LONG if late else process.returncode
    return code if code >= 0 else 128 - code, late, tail


def _shown(tail: bytes) -> list[str]:
    """The last lines, without the characters that are not text."""
    lines = tail.decode(files.ENCODING, "replace").replace("\t", " ").split("\n")
    clean = [files.printable(line) for line in lines]
    end = "\n".join([line for line in clean if line][-LINES:])
    return end.encode(files.ENCODING)[-OUTPUT:].decode(files.ENCODING, "ignore").split("\n") if end else []


def _remember(event: str, name: str, code: int) -> None:
    """scripts-last, for the report: the last run at each event."""
    record = paths.STATE / "scripts-last"
    try:
        with files.locked(paths.STATE / "scripts-last.lock", LOCK_WAIT) as mine:
            if not mine:  # written without it, the line of another script could be lost
                events.event(f"script {name} ({event}): its result not kept, another one is being written")
                return
            last = conf.parse(files.old(record))
            last[event] = f"{name}|{code}|{time.strftime(events.STAMP)}"
            files.update(record, "".join(f"{key}={value}\n" for key, value in last.items()))
    except OSError as why:
        events.event(f"script {name} ({event}): its result not kept ({why})")


def _execute(path: Path, asked: Asked) -> None:
    """The script of PATH run, its end said and kept."""
    with path.open("rb") as source:
        as_root, seconds = head(source.read().decode(files.ENCODING, "replace"))
        source.seek(0)
        account = pwd.getpwnam("root" if as_root else paths.KIOSK_USER)
        events.event(f"{asked.said}: started as {'root' if as_root else 'the kiosk account'}")
        began = time.monotonic()
        result, late, tail = _wait(_shell(source, account, _environment(account, asked)), seconds)
    if late:
        events.event(f"{asked.said}: stopped after {seconds} s, its time limit")
    else:
        events.event(f"{asked.said}: finished with code {result} in {time.monotonic() - began:.1f} s")
    for line in _shown(tail):
        events.event(f"{asked.said} | {line}")
    _remember(asked.event, asked.name, result)


def run(event: str, name: str, user: str, computer: str, code: str) -> None:
    """The program of the unit: the script looked at again, as it may be another by now."""
    if path := _located(event, name):
        _execute(path, Asked(event, name, user, computer, code))


def main(arguments: list[str]) -> int:
    match arguments:
        case ["run", event, name, user, computer, code]:
            run(event, name, user, computer, code)
        case ["session", user, computer]:
            session_opened(user, computer)
        case ["end", code]:
            session_ended(code)
        case _:
            print(f"usage: {__doc__}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
