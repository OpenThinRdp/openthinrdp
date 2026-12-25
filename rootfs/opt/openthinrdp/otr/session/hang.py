"""What a FreeRDP that is stuck was doing, before it is killed: kept over a restart in session-hang.log."""

import time
from pathlib import Path

from .. import device, events, files, paths, shell

REPORT = paths.LOG / "session-hang.log"  # of the kiosk account, whose watchdog writes it too
MOST, KEPT = 1_000_000, 500_000  # bytes


def _sockets(process: int) -> str:
    """A socket nobody reads has bytes unread."""
    ours = [line.split() for line in shell.output("ss", "-tunpH").splitlines() if f"pid={process}," in line]
    return "".join(f"  {kind} {state} unread {read} unsent {sent}\n" for kind, state, read, sent, *_ in ours)


def _threads(process: int) -> str:
    """The state of each, where in the kernel it sleeps and the system call it waits in."""
    said = ""
    for thread in sorted(Path(f"/proc/{process}/task").glob("*")):
        name, stat, where, call = (files.value(thread / file) for file in ("comm", "stat", "wchan", "syscall"))
        state = stat.rpartition(") ")[2][:1]
        said += f"  {name:<16} {state} wchan={where} syscall={call.partition(' ')[0]}\n"
    return said


def _stacks(process: int) -> str:
    """Only where an administrator installed eu-stack."""
    return "".join(shell.output("eu-stack", "-p", str(process), timeout=20).splitlines(keepends=True)[:400])


def report(process: int) -> None:
    log = "\n".join(device.kiosk_file(paths.SESSION_LOG, 200_000).splitlines()[-80:])
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    said = (
        f"=== {now} FreeRDP {process} ({device.freerdp()}), sockets:\n{_sockets(process)}{_threads(process)}"
        f"{_stacks(process)}--- end of the FreeRDP log\n{log}\n"
    )
    try:
        _keep(said)
    except OSError as why:  # a full disk: what comes after (FreeRDP killed, the logs kept) still happens
        events.event(f"FreeRDP {process} stuck: what it was doing not written down ({why})")


def _keep(said: str) -> None:
    with REPORT.open("a+b") as f:
        f.write(files.to_bytes(said))
        if f.tell() > MOST:
            f.seek(-KEPT, 2)
            kept = f.read()
            f.truncate(0)
            f.write(kept.partition(b"\n")[2])
